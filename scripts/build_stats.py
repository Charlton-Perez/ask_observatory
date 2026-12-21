#!/usr/bin/env python3
"""Precompute statistics from public/ruao_data.csv.

Writes:
  public/data/station_context.json  slim context for the chat model (loaded by the browser)
  data/records.json                 records + climatology for the forecast outlook (api/outlook.py)

Run after every data update:  python scripts/build_stats.py
"""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ruao.data import REPO_ROOT, load_rows  # noqa: E402
from ruao.stats import build_records, build_station_context  # noqa: E402

CONTEXT_PATH = REPO_ROOT / "public" / "data" / "station_context.json"
RECORDS_PATH = REPO_ROOT / "data" / "records.json"


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    # Only rewrite on change so unchanged data doesn't create noisy commits.
    if path.exists() and path.read_text() == text:
        print(f"  unchanged {path.relative_to(REPO_ROOT)}")
        return
    path.write_text(text)
    print(f"  wrote     {path.relative_to(REPO_ROOT)} ({len(text) / 1024:.0f} KB)")


def main():
    t0 = time.time()
    rows = load_rows()
    print(f"Loaded {len(rows)} rows ({rows[0]['date']} to {rows[-1]['date']}) in {time.time() - t0:.1f}s")
    write_json(CONTEXT_PATH, build_station_context(rows))
    write_json(RECORDS_PATH, build_records(rows))
    print(f"Done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
