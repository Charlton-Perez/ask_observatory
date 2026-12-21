#!/usr/bin/env python3
"""Preview the front-page outlook in the terminal.

  python scripts/preview_outlook.py                 live Met Office Blended forecast
                                                    (METOFFICE_BLENDED_API_KEY from env or .env.local; 1 API call)
  python scripts/preview_outlook.py --save-raw      …and keep the raw response in metoffice_raw/
  python scripts/preview_outlook.py --saved FILE    reuse a saved raw response (no API call)
  python scripts/preview_outlook.py --sample        synthetic forecast (mild spell, wet day, frost)
  add --json to print the JSON the front end receives.

Raw Met Office responses must not be committed (this repo is public); metoffice_raw/ is git-ignored.
"""

import argparse
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ruao import forecast as fc  # noqa: E402
from ruao.outlook import build_outlook  # noqa: E402
from ruao.sample import synthetic_blended  # noqa: E402

RECORDS_PATH = ROOT / "data" / "records.json"
RAW_DIR = ROOT / "metoffice_raw"


def load_env_local():
    path = ROOT / ".env.local"
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def sample_response(now):
    """Mild spell peaking two days ahead, a wet day, then a sharp frost."""
    peak = now + timedelta(days=2)
    wet = (now + timedelta(days=3)).replace(hour=12)

    def temp(dt):
        hours = (dt - peak).total_seconds() / 3600
        base = 8 + 8 * math.exp(-(hours / 30) ** 2) - 10 * math.exp(-((hours - 96) / 20) ** 2)
        return base + 3 * math.sin((dt.hour - 9) / 24 * 2 * math.pi)

    def rain(dt):
        return 2.5 if abs((dt - wet).total_seconds()) < 4 * 3600 else 0.0  # ~20 mm in 8 h

    return synthetic_blended(now, temp_fn=temp, rain_fn=rain, days=10)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--saved")
    ap.add_argument("--save-raw", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    if args.sample:
        response = sample_response(now.replace(minute=0))
    elif args.saved:
        response = json.loads(Path(args.saved).read_text())
    else:
        load_env_local()
        key = os.environ.get("METOFFICE_BLENDED_API_KEY") or os.environ.get("METOFFICE_API_KEY")
        if not key:
            sys.exit("Set METOFFICE_BLENDED_API_KEY (or add it to .env.local), or use --sample / --saved.")
        response = fc.fetch(key)
        if args.save_raw:
            RAW_DIR.mkdir(exist_ok=True)
            path = RAW_DIR / f"blended_{now:%Y%m%dT%H%M}.json"
            path.write_text(json.dumps(response))
            print(f"Raw response saved to {path.relative_to(ROOT)}", file=sys.stderr)

    forecast = fc.observatory_days(response)
    outlook = build_outlook(forecast, json.loads(RECORDS_PATH.read_text()), now)
    if args.sample:
        outlook["sample"] = True

    if args.json:
        print(json.dumps(outlook, indent=1, ensure_ascii=False))
        return

    print(f"{'SAMPLE DATA — ' if args.sample else ''}{outlook['headline']}")
    loc = forecast.get("location") or {}
    print(f"Forecast from {outlook['forecast_issued']} · site {loc.get('id')} "
          f"({loc.get('lat')}, {loc.get('lon')}, {loc.get('altitude')} m) · observations to {outlook['observations_to']}\n")
    for item in outlook["items"]:
        print(f"  [{item['level']:>8} · {item['scope']:<11}] {item['text']}\n")
    print(f"  {outlook['summary']}\n")
    print("  date        Tx p50 (p10–p90)       Tn p50 (p10–p90)       RR p50 (p10–p90)       avg Tx/Tn/RR")
    for d in outlook["days"]:
        def t(x):
            return ("—" if not x else f"{x['central']} ({x['low']}–{x['high']})").ljust(22)
        clim = d.get("clim") or {}
        print(f"  {d['date']}  {t(d['Tx'])} {t(d['Tn'])} {t(d['RR'])} {clim.get('Tx')}/{clim.get('Tn')}/{clim.get('RR')}")
    mr = outlook.get("month_records")
    if mr:
        print(f"\n  {mr['month']} records: " + " · ".join(f"{i['label']} {i['text']}" for i in mr["items"]))
    print(f"\n  {outlook['attribution']} {outlook['disclaimer']}")


if __name__ == "__main__":
    main()
