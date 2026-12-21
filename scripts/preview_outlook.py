#!/usr/bin/env python3
"""Preview the front-page outlook in the terminal.

  python scripts/preview_outlook.py --sample          synthetic forecast with a mild spell
  python scripts/preview_outlook.py                   live Met Office forecast (needs METOFFICE_API_KEY)
  python scripts/preview_outlook.py --save-raw DIR    also save the raw API responses locally
                                                      (for checking day mapping; don't commit them)
  add --json to print the full JSON the front end receives.
"""

import argparse
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ruao import forecast as fc  # noqa: E402
from ruao.outlook import build_outlook  # noqa: E402
from ruao.sample import synthetic_products  # noqa: E402

RECORDS_PATH = Path(__file__).resolve().parent.parent / "data" / "records.json"


def sample_products(now):
    """Mild spell peaking two days ahead, a wet day, then a sharp frost: exercises several templates."""
    peak = now + timedelta(days=2)
    wet = (now + timedelta(days=3)).replace(hour=12)

    def temp(dt):
        hours = (dt - peak).total_seconds() / 3600
        base = 8 + 8 * math.exp(-(hours / 30) ** 2) - 10 * math.exp(-((hours - 96) / 20) ** 2)
        return base + 3 * math.sin((dt.hour - 9) / 24 * 2 * math.pi)

    def rain(dt):
        return 2.5 if abs((dt - wet).total_seconds()) < 4 * 3600 else 0.0  # ~20 mm in 8 h

    return synthetic_products(now, temp_fn=temp, rain_fn=rain)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--save-raw")
    args = ap.parse_args()

    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    if args.sample:
        products = sample_products(now)
    else:
        key = os.environ.get("METOFFICE_API_KEY")
        if not key:
            sys.exit("Set METOFFICE_API_KEY, or use --sample.")
        products = fc.fetch_all(key)
        if args.save_raw:
            out = Path(args.save_raw)
            out.mkdir(parents=True, exist_ok=True)
            for name, data in products.items():
                (out / f"{now:%Y%m%dT%H%M}_{name}.json").write_text(json.dumps(data, indent=1))
            print(f"Raw responses saved to {out}/")

    forecast = fc.observatory_days(products)
    outlook = build_outlook(forecast, json.loads(RECORDS_PATH.read_text()), now)
    if args.sample:
        outlook["sample"] = True

    if args.json:
        print(json.dumps(outlook, indent=1, ensure_ascii=False))
        return

    print(f"{'SAMPLE DATA — ' if args.sample else ''}{outlook['headline']}")
    print(f"Forecast issued {outlook['forecast_issued']}, observations to {outlook['observations_to']}\n")
    for item in outlook["items"]:
        print(f"  [{item['level']:>8} · {item['scope']:<8}] {item['text']}")
    print(f"\n  {outlook['summary']}\n")
    print("  date        Tx (range)            Tn (range)            RR")
    for d in outlook["days"]:
        def t(x):
            if not x:
                return "—".ljust(21)
            rng = f" ({x['low']}–{x['high']})" if x.get("low") is not None else ""
            return f"{x['central']}{rng} [{x['source'][0]}]".ljust(21)
        rr = d["RR"]["central"] if d.get("RR") else "—"
        print(f"  {d['date']}  {t(d['Tx'])} {t(d['Tn'])} {rr}")
    print(f"\n  {outlook['attribution']} {outlook['disclaimer']}")


if __name__ == "__main__":
    main()
