"""Precomputed statistics built from the daily record.

build_station_context() reproduces the slim context the v1 front end built in
the browser with buildContext() (overview + WMO normals + all-time extremes),
so the chat model sees the same inputs without the ~4 s client-side cost.

build_records() produces the tables the forecast outlook compares against:
calendar-day, monthly and all-time records, a 1991-2020 calendar-day
climatology, and "so far this year / season" state.
"""

from datetime import date, timedelta

from .data import FIELDS

MONTH_NAMES = ["January", "February", "March", "April", "May", "June",
               "July", "August", "September", "October", "November", "December"]

# Record categories used by the outlook: (key, field, "hi"|"lo").
RECORD_KINDS = [
    ("Tx_hi", "Tx", "hi"),   # highest maximum (warmest day)
    ("Tx_lo", "Tx", "lo"),   # lowest maximum (coldest day)
    ("Tn_hi", "Tn", "hi"),   # highest minimum (warmest night)
    ("Tn_lo", "Tn", "lo"),   # lowest minimum (coldest night)
    ("RR_hi", "RR", "hi"),   # wettest day
]
TOP_N = 3
CLIM_HALF_WINDOW = 7  # days either side of a calendar date for the climatology


def wmo_period(today):
    if today.year < 2031:
        return 1991, 2020, "1991–2020"
    return 2001, 2030, "2001–2030"


def _mean(values, dp=2):
    return round(sum(values) / len(values), dp) if values else None


# ── Station context (chat model) ──────────────────────────────────────────────

def build_station_context(rows, today=None):
    today = today or date.today()
    start, end, label = wmo_period(today)
    years = end - start + 1

    normals_raw = [{k: [] for k in ("Tx", "Tn", "Tdry", "Twet", "Pmsl", "RH", "RR", "sss", "ff_ms")}
                   | {"af": 0, "gf": 0, "rd": 0} for _ in range(12)]
    rankable = [(k, hi) for k, hi in FIELDS if hi is not None]
    all_days = {k: [] for k, _ in rankable}
    all_days["Tmean"] = []

    for r in rows:
        y, m = int(r["date"][:4]), int(r["date"][5:7])
        for k, _ in rankable:
            if r[k] is not None:
                all_days[k].append({"date": r["date"], "value": r[k]})
        if r["Tx"] is not None and r["Tn"] is not None:
            all_days["Tmean"].append({"date": r["date"], "value": round((r["Tx"] + r["Tn"]) / 2, 2)})
        if start <= y <= end:
            nb = normals_raw[m - 1]
            for k in ("Tx", "Tn", "Tdry", "Twet", "Pmsl", "RH", "RR", "sss", "ff_ms"):
                if r[k] is not None:
                    nb[k].append(r[k])
            for k in ("af", "gf", "rd"):
                if r[k] == 1:
                    nb[k] += 1

    def top(lst, n=20):
        return sorted(lst, key=lambda e: -e["value"])[:n]

    def bottom(lst, n=20):
        return sorted(lst, key=lambda e: e["value"])[:n]

    extremes = {}
    for k, hi in rankable:
        if k in ("Pmsl", "Tn", "Tx"):
            extremes[k] = {"top20": top(all_days[k]), "bottom20": bottom(all_days[k])}
        else:
            extremes[k] = {"top20": top(all_days[k])} if hi else {"bottom20": bottom(all_days[k])}
    extremes["Tmean"] = {"top20": top(all_days["Tmean"]), "bottom20": bottom(all_days["Tmean"])}

    normals = []
    for i, nb in enumerate(normals_raw):
        normals.append({
            "month": i + 1,
            "name": MONTH_NAMES[i],
            "meanDailyMax_Tx": _mean(nb["Tx"]),
            "meanDailyMin_Tn": _mean(nb["Tn"]),
            "meanTemp_Tdry": _mean(nb["Tdry"]),
            "meanWetBulb_Twet": _mean(nb["Twet"]),
            "meanPressure_Pmsl": _mean(nb["Pmsl"]),
            "meanRH": _mean(nb["RH"]),
            "meanMonthlyRainfall_mm": round(sum(nb["RR"]) / years, 1) if nb["RR"] else None,
            "meanMonthlySunshine_hrs": round(sum(nb["sss"]) / years, 1) if nb["sss"] else None,
            "meanWindSpeed_ms": _mean(nb["ff_ms"]),
            "meanAirFrostDays": round(nb["af"] / years, 1),
            "meanGroundFrostDays": round(nb["gf"] / years, 1),
            "meanRainDays": round(nb["rd"] / years, 1),
        })

    return {
        "overview": {"startDate": rows[0]["date"], "endDate": rows[-1]["date"], "totalDays": len(rows)},
        "wmoNormals": {"period": label, "byMonth": normals},
        "allTimeExtremes": extremes,
    }


# ── Records for the forecast outlook ──────────────────────────────────────────

def _ranked(entries, direction, n=TOP_N):
    """Top-n entries; ties broken by earliest date so the first setter leads."""
    sign = -1 if direction == "hi" else 1
    return sorted(entries, key=lambda e: (sign * e["value"], e["date"]))[:n]


def _record_tables(rows, key_fn):
    buckets = {}
    for r in rows:
        k = key_fn(r["date"])
        b = buckets.setdefault(k, {f: [] for f in ("Tx", "Tn", "RR")})
        for f in ("Tx", "Tn", "RR"):
            if r[f] is not None:
                b[f].append({"date": r["date"], "value": r[f]})
    out = {}
    for k, b in sorted(buckets.items()):
        out[k] = {kind: _ranked(b[f], d) for kind, f, d in RECORD_KINDS}
        out[k]["n"] = {f: len(b[f]) for f in ("Tx", "Tn", "RR")}
    return out


def _calendar_climatology(rows, start_year, end_year):
    """Mean Tx and Tn for each MM-DD over the normal period, ±CLIM_HALF_WINDOW days."""
    keys = [(date(2000, 1, 1) + timedelta(days=i)).strftime("%m-%d") for i in range(366)]
    pos = {k: i for i, k in enumerate(keys)}
    sums = {f: [[0.0, 0] for _ in keys] for f in ("Tx", "Tn")}
    for r in rows:
        y = int(r["date"][:4])
        if not start_year <= y <= end_year:
            continue
        i = pos[r["date"][5:]]
        for f in ("Tx", "Tn"):
            if r[f] is not None:
                sums[f][i][0] += r[f]
                sums[f][i][1] += 1
    clim = {}
    for i, k in enumerate(keys):
        entry = {}
        for f in ("Tx", "Tn"):
            s = n = 0
            for off in range(-CLIM_HALF_WINDOW, CLIM_HALF_WINDOW + 1):
                tot, cnt = sums[f][(i + off) % 366]
                s += tot
                n += cnt
            entry[f] = round(s / n, 2) if n else None
        clim[k] = entry
    return clim


def _last_date(rows, field):
    for r in reversed(rows):
        if r[field] is not None:
            return r["date"]
    return None


def _so_far_state(rows, as_of):
    """Year-to-date and cold-season (from 1 July) context as of the last Tx date."""
    year = as_of[:4]
    y, m = int(as_of[:4]), int(as_of[5:7])
    season_start = f"{y if m >= 7 else y - 1}-07-01"

    year_rows = [r for r in rows if r["date"][:4] == year and r["date"] <= as_of]
    season_rows = [r for r in rows if season_start <= r["date"] <= as_of]

    def extreme(rs, f, d):
        vals = [{"date": r["date"], "value": r[f]} for r in rs if r[f] is not None]
        return _ranked(vals, d, 1)[0] if vals else None

    def first(rs, test):
        for r in rs:
            if test(r):
                return r["date"]
        return None

    return {
        "as_of": as_of,
        "year": int(year),
        "year_max_Tx": extreme(year_rows, "Tx", "hi"),
        "year_max_Tn": extreme(year_rows, "Tn", "hi"),
        "first_Tx_25": first(year_rows, lambda r: r["Tx"] is not None and r["Tx"] >= 25),
        "first_Tx_30": first(year_rows, lambda r: r["Tx"] is not None and r["Tx"] >= 30),
        "season_start": season_start,
        "season_min_Tn": extreme(season_rows, "Tn", "lo"),
        "season_min_Tx": extreme(season_rows, "Tx", "lo"),
        "first_air_frost": first(season_rows, lambda r: r["Tn"] is not None and r["Tn"] < 0),
    }


def build_records(rows, today=None):
    today = today or date.today()
    start, end, label = wmo_period(today)
    last = {f: _last_date(rows, f) for f in ("Tx", "Tn", "RR")}
    return {
        "first_date": rows[0]["date"],
        "last_obs": last,
        "normals_period": label,
        "all_time": _record_tables(rows, lambda d: "all")["all"],
        "monthly": _record_tables(rows, lambda d: d[5:7]),
        "calendar": _record_tables(rows, lambda d: d[5:]),
        "climatology": _calendar_climatology(rows, start, end),
        "so_far": _so_far_state(rows, last["Tx"]),
    }
