"""Load the observatory daily CSV into a chronological list of rows."""

import csv
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = REPO_ROOT / "public" / "ruao_data.csv"

# Numeric fields, in the same order as src/dataParser.js FIELDS. `higher` is the
# direction that counts as "more extreme" for the all-time ranking lists
# (None = not ranked), mirroring the v1 front end exactly.
FIELDS = [
    ("Tx", True), ("Tn", False), ("Tdry", None), ("Twet", None), ("Pmsl", True),
    ("RH", None), ("RR", True), ("rd", None), ("sss", True), ("sd_cm", True),
    ("af", None), ("gf", None), ("ff_ms", True), ("dd", None), ("ww", None),
    ("Pstn", None), ("VP", None), ("Ptemp", None), ("Tdew", True), ("Tg", False),
    ("Ts", False), ("Tc", False), ("Tbar", True), ("Tdiur", True),
    ("E5", None), ("E10", None), ("E20", None), ("E30", None), ("E50", None), ("E1m", None),
    ("ggx_ms", True), ("ggx_ms1", None), ("cc2", None), ("Rdur", None),
    ("RR_gl", None), ("RR_int", None), ("skz", True), ("tev", True), ("srad", True),
    ("N8", None),
]
FIELD_KEYS = [k for k, _ in FIELDS]

# Same semantics as JavaScript parseFloat: take the leading numeric prefix.
_NUM_RE = re.compile(r"^\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?")


def num(value):
    if value is None:
        return None
    m = _NUM_RE.match(value)
    return float(m.group(0)) if m else None


def load_rows(path=CSV_PATH):
    """Return rows sorted by date: {"date": "YYYY-MM-DD", field: float|None, ...}.

    Trace rainfall ("tr") is stored as 0.0 mm by WMO convention, matching the
    front end. Rows with an unparseable date are skipped.
    """
    rows = []
    with open(path, newline="") as f:
        reader = csv.reader(f)
        header = [h.strip() for h in next(reader)]
        idx = {h: i for i, h in enumerate(header)}
        for raw in reader:
            try:
                y, m, d = (int(raw[idx[k]]) for k in ("year", "month", "day"))
            except (ValueError, IndexError):
                continue
            row = {"date": f"{y:04d}-{m:02d}-{d:02d}"}
            for key in FIELD_KEYS:
                i = idx.get(key)
                v = raw[i].strip() if i is not None and i < len(raw) else ""
                row[key] = 0.0 if key == "RR" and v.lower() == "tr" else num(v)
            rows.append(row)
    rows.sort(key=lambda r: r["date"])
    return rows
