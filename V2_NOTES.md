# Ask the Observatory: v2

v2 lives on the `v2` branch. Vercel deploys it as a preview alongside the live `main` site.

## What changed

| Area | v1 | v2 |
|---|---|---|
| Station summary for the chat model | Built in the browser on every load (~4 s) | Precomputed by `scripts/build_stats.py` → `public/data/station_context.json` (identical output, checked against the JS) |
| Daily record | Parsed before anything shows | Parsed in the background, only needed by the chat tools |
| Invite token | Compared in the browser (`VITE_INVITE_TOKEN` was in the public bundle) | Checked server-side by `api/auth.js` |
| Front page | Examples only | **Records to watch** card: Met Office forecast vs the observatory record |

## Records to watch

`api/outlook.py` is a Vercel Python function using only the standard library. It:

1. Makes **one request** to the Met Office **Site-Specific Blended Probabilistic Forecast** (`uk-spot-percentiles`, `position` query).
   - The nearest site is `00371608`, about 30 m from the observatory at 62 m altitude.
   - It returns 15 percentiles (5th–95th) for about 15 days.
   - Responses are cached at the CDN for 3 hours (1 hour after errors), well inside the free plan's 55 calls/day.
2. Maps the forecast onto **observatory days** (`ruao/forecast.py`):
   - Tx = max of the 12 h maxima ending 21 UTC D and 09 UTC D+1.
   - Tn = min of the 12 h minima ending 21 UTC D−1 and 09 UTC D.
   - RR = 24 h total ending 09 UTC D+1.
   - Tbar = (Tx + Tn) / 2 and Tdiur = Tx − Tn, as in the CSV (same-row Tx and Tn; checked on 43,000 days). Their percentile ranges are approximate.
   - Pmsl = sea-level pressure at 09 UTC D.
   - Sunshine and max gust = 24 h ending 00 UTC D+1 (the only periods the forecast offers). Sunshine is compared with the **electronic sensor (`skz`, from 2009)**, which uses the same definition as the forecast. The Campbell–Stokes `sss` reads well below it in winter: the best December `sss` since 1991 is 6.5 h, against 7.4 h on `skz`. Gusts (`ggx_ms`, from 2007) may use a 09–09 day at the observatory, so they are approximate.
   - Sunshine, gust and pressure are optional: if the API drops them, the outlook still works with the rest.
   - Kelvin, metres, seconds and pascals are converted to °C, mm, hours and hPa.
   - The API's values array is time-major despite its `axisNames`. The parser picks the layout that gives increasing percentiles and rejects data that fits neither.
3. Compares the forecast with `data/records.json`. Daily items and the table cover the **next 7 days**; month totals use every forecast day in the month.
   - **Daily records:**
     - Each day is compared with the all-time and monthly records ("warmest December day on record"). Calendar-date records are deliberately not used.
     - Variables, in priority order: max, min, rain, daily mean temperature, max gust, 09 UTC pressure (high and low), sunshine, daily temperature range. Records for gusts and sunshine say "(records from 2007/2009)".
     - The chance of beating a record is interpolated from the percentiles and quoted rounded to 10% ("around a 30% chance"; "less than 5%" / "more than 95%" at the ends).
     - **Likely** means ≥ 50%, **outside chance** 10–50%, and **near** < 10% but within 1 °C of the monthly record or in that month's top 3.
   - **Year and season so far:** warmest/coldest day and night, and wettest day, of the calendar year (from February) and meteorological season (from 3 weeks in).
     - Shown when there's at least a 50% chance, and only if the day also beats earlier forecast days.
     - Only for max, min, rain, gusts and pressure. Mean temperature, temperature range and sunshine only appear for actual records.
     - Actual records always rank above these items.
   - **Month totals, observed plus forecast:**
     - **Wettest month:** observed rain plus the summed daily medians (likely), or plus the summed 90th percentiles (outside chance). The day the record would be passed is named.
     - **Warmest/coldest month by mean temperature:** observed plus forecast plus 1991–2020 averages for the remainder, once at least 60% of the month is known.
     - No chance is quoted for month totals, because summed percentiles aren't a percentile of the sum.
4. The day table shows forecast and average max, min and rain. Averages are 1991–2020 means for each date ±7 days. Under the table is a line of monthly records (highest/lowest max, highest/lowest min, wettest day) for whichever month covers most of the 7 days.
5. Returns templated sentences (`ruao/outlook.py`). No LLM is involved, so every number comes from the forecast or the record.

### Met Office terms (Weather DataHub T&Cs, 15 Aug 2024)

- The forecast is fetched live and cached at the CDN only. It is **never committed**, because this repo is public and cl. 3.2 forbids redistributing the data outside the app.
- `metoffice_raw/` (local debugging) is git-ignored.
- The card shows "Forecast data supplied by the Met Office" (cl. 2.6) and says the outlook is not a Met Office product (cl. 3.6–3.7, 2.9.11).
- The API key is server-side only (cl. 1.9).

## Setup

Vercel env vars (Preview, and later Production):

- `INVITE_TOKEN`: already exists. `VITE_INVITE_TOKEN` is no longer used and can be deleted.
- `METOFFICE_BLENDED_API_KEY`: Weather DataHub **Blended Probabilistic** key (`METOFFICE_API_KEY` is accepted as a fallback). Without it the card says "not yet configured".

GitHub: `.github/workflows/v2-data-sync.yml` must be copied to **`main`**, because scheduled workflows only run from the default branch. It keeps `v2`'s CSV and stats current. Delete it after v2 is merged.

## Local development

```bash
npm run test:py          # Python tests
npm run stats            # rebuild precomputed stats after CSV changes
python3 scripts/preview_outlook.py               # live outlook (key from .env.local; 1 API call)
python3 scripts/preview_outlook.py --save-raw    # …and keep the raw response in metoffice_raw/
python3 scripts/preview_outlook.py --saved metoffice_raw/blended_….json   # replay, no API call
python3 scripts/preview_outlook.py --sample      # synthetic forecast
npm run outlook:sample && npm run dev            # then open /?token=x&outlook=sample
vercel dev                                       # full stack incl. /api (needs `vercel link`)
```

## Still to verify

- **Tn convention:** is Tn[D] the 09→09 UTC minimum *ending* on D? Tx and RR are confirmed from the record. Compare forecasts with observations over a few weeks.
- **Approximation:** taking the max (min) of two 12 h block percentiles approximates the percentile of the day's maximum (minimum).
- **Gust day:** does the observatory's `ggx_ms` cover 00–24 or 09–09? The forecast gust is 00–24.
- **Coordinates:** the observatory coordinates (`OBSERVATORY_LAT` / `OBSERVATORY_LON`). The API snaps to site 00371608 either way.
