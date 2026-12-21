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
3. Compares each day with all-time, monthly and calendar-day records and the year/winter so far (`data/records.json`).
4. Returns templated sentences (`ruao/outlook.py`). No LLM is involved, so every number comes from the forecast or the record.

Levels: **likely** means the central forecast equals or beats the record. **Outside chance** means only the edge of the forecast range reaches it. **Near** means within 1 °C, or top 3 for the date. Rainfall is never called "likely".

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
