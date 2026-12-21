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

1. Fetches the Met Office Global Spot forecast (hourly, three-hourly and daily) for the observatory.
2. Maps it onto **observatory days**. Tx and RR run 09→09 UTC from the date; Tn runs 09 UTC the previous day → 09 UTC (`ruao/forecast.py`, `WINDOWS`).
3. Compares the forecast with the records in `data/records.json`:
   - **Daily records:** each day against the all-time and monthly records ("warmest December day on record", "coldest December night", "wettest December day"). Calendar-date records ("warmest 23 December") are deliberately not used.
   - **Year and season so far:** warmest/coldest day and night, and wettest day, of the calendar year (from February) and of the meteorological season (from 3 weeks in). A "so far" claim must also beat any earlier forecast day.
   - **Month totals, observed plus forecast:**
     - Wettest month: rain observed this month plus forecast rain, giving the day the record would be passed. The 2–3 day observation lag means this is a conservative figure.
     - Warmest/coldest month by mean temperature: observed days plus forecast days, with 1991–2020 averages for the rest. Only used once at least 60% of the month is known.
4. Returns templated sentences (`ruao/outlook.py`). No LLM is involved, so every number comes from the forecast or the record.

Levels:

- **Likely:** the central forecast equals or beats the record.
- **Outside chance:** only the edge of the forecast range reaches it.
- **Near:** within 1 °C of a monthly daily record or in that month's top 3; within 0.3 °C of a monthly mean record; or a month's rain projected to reach at least 90% of its record.
- Single-day rainfall is never "likely". A wettest-month projection is "likely" only if half the forecast rain would still be enough.
- Records are listed first, then year/season-so-far items.

### Met Office terms (Weather DataHub T&Cs, 15 Aug 2024)

- The forecast is fetched live and cached at the CDN for 1 hour. It is **never committed**, because this repo is public and clause 3.2 forbids redistributing the data outside the app.
- The card shows "Forecast data supplied by the Met Office" (cl. 2.6) and says the outlook is not a Met Office product (cl. 3.6–3.7, 2.9.11).
- The API key is server-side only (cl. 1.9).

## Setup

Vercel env vars (Preview, and later Production):

- `INVITE_TOKEN`: already exists. `VITE_INVITE_TOKEN` is no longer used and can be deleted.
- `METOFFICE_API_KEY`: Weather DataHub site-specific (Global Spot) key. Without it the card says "not yet configured".

GitHub: `.github/workflows/v2-data-sync.yml` must be copied to **`main`**, because scheduled workflows only run from the default branch. It keeps `v2`'s CSV and stats current. Delete it after v2 is merged.

## Local development

```bash
npm run test:py          # Python tests
npm run stats            # rebuild precomputed stats after CSV changes
python3 scripts/preview_outlook.py --sample      # outlook from a synthetic forecast
METOFFICE_API_KEY=… python3 scripts/preview_outlook.py   # live forecast in the terminal
npm run outlook:sample && npm run dev            # then open /?token=x&outlook=sample
vercel dev                                       # full stack incl. /api (needs `vercel link`)
```

## To verify once the API key is available

- Global Spot field names (`maxScreenAirTemp`, `totalPrecipAmount`, `dayUpperBoundMaxTemp`, …) against real responses.
- Whether the daily product's "night" is the night *after* its date (`TN_DAILY_ENTRY_OFFSET_DAYS`).
- The Tn convention: is Tn[D] the 09→09 UTC minimum *ending* on D? (Tx/RR are confirmed from the record.)
- The observatory coordinates (`OBSERVATORY_LAT` / `OBSERVATORY_LON`).
