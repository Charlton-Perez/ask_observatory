"""Precomputed statistics built from the daily record.

build_station_context() reproduces the slim context the v1 front end built in
the browser with buildContext() (overview + WMO normals + all-time extremes),
so the chat model sees the same inputs without the ~4 s client-side cost.

build_records() produces the tables the forecast outlook compares against:
monthly and all-time daily records, monthly rainfall-total and mean-temperature
records, the current month's observed totals, a 1991-2020 calendar-day
climatology, and the year-so-far extremes.
"""

import calendar
from datetime import date, timedelta

from .data import FIELDS

MONTH_NAMES = ["January", "February", "March", "April", "May", "June",
               "July", "August", "September", "October", "November", "December"]

# Record categories used by the outlook: (key, field, "hi"|"lo").
RECORD_KINDS = [
    ("Tx_hi", "Tx", "hi"),          # highest maximum (warmest day)
    ("Tx_lo", "Tx", "lo"),          # lowest maximum (coldest day)
    ("Tn_hi", "Tn", "hi"),          # highest minimum (warmest night)
    ("Tn_lo", "Tn", "lo"),          # lowest minimum (coldest night)
    ("RR_hi", "RR", "hi"),          # wettest day
    ("Tbar_hi", "Tbar", "hi"),      # highest daily mean temperature, (Tx + Tn) / 2
    ("Tbar_lo", "Tbar", "lo"),
    ("Tdiur_hi", "Tdiur", "hi"),    # largest daily temperature range, Tx - Tn
    ("Tdiur_lo", "Tdiur", "lo"),
    ("skz_hi", "skz", "hi"),        # sunniest day (hours, electronic Kipp & Zonen sensor, from 2009;
                                    # the forecast uses the same WMO definition, whereas the Campbell-Stokes
                                    # sss reads well below it in winter)
    ("ggx_ms_hi", "ggx_ms", "hi"),  # strongest 3-s gust (m/s, from 2007)
    ("Pmsl_hi", "Pmsl", "hi"),      # highest 09 UTC sea-level pressure
    ("Pmsl_lo", "Pmsl", "lo"),
    ("RR2_hi", "RR2", "hi"),        # wettest two days, RR[D] + RR[D+1] (09 UTC D → 09 UTC D+2)
]
RECORD_FIELDS = list(dict.fromkeys(f for _, f, _ in RECORD_KINDS))
TOP_N = 3
CLIM_HALF_WINDOW = 7  # days either side of a calendar date for the climatology
CLIM_FIELDS = ("Tx", "Tn", "RR")

# Percentiles of the climatology around each date, for "unusual for the time of year".
PCT_HALF_WINDOW = 2   # ±2 days: a 5-day window
PCT_FIELDS = ("Tx", "Tn", "RR", "RR2")
PCT_LEVELS = (0.5, 1, 2, 5, 10, 25, 50, 75, 90, 95, 98, 99, 99.5)

# Days that get their own date records ("the warmest Christmas Day on record").
NAMED_DAYS = {"12-25": "Christmas Day", "12-26": "Boxing Day", "01-01": "New Year's Day"}
NAMED_FIELDS = ("Tx", "Tn", "RR")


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


def _value(r, field):
    """A record field, deriving Tbar and Tdiur from Tx and Tn where the CSV lacks them."""
    v = r.get(field)
    if v is None and field in ("Tbar", "Tdiur") and r["Tx"] is not None and r["Tn"] is not None:
        v = round((r["Tx"] + r["Tn"]) / 2 if field == "Tbar" else r["Tx"] - r["Tn"], 2)
    return v


def _record_tables(rows, key_fn):
    buckets = {}
    for r in rows:
        k = key_fn(r["date"])
        b = buckets.setdefault(k, {f: [] for f in RECORD_FIELDS})
        for f in RECORD_FIELDS:
            v = _value(r, f)
            if v is not None:
                b[f].append({"date": r["date"], "value": v})
    out = {}
    for k, b in sorted(buckets.items()):
        out[k] = {kind: _ranked(b[f], d) for kind, f, d in RECORD_KINDS}
        out[k]["n"] = {f: len(b[f]) for f in RECORD_FIELDS}
    return out


def _calendar_climatology(rows, start_year, end_year):
    """Mean Tx, Tn and daily rainfall for each MM-DD over the normal period, ±CLIM_HALF_WINDOW days."""
    keys = [(date(2000, 1, 1) + timedelta(days=i)).strftime("%m-%d") for i in range(366)]
    pos = {k: i for i, k in enumerate(keys)}
    sums = {f: [[0.0, 0] for _ in keys] for f in CLIM_FIELDS}
    for r in rows:
        y = int(r["date"][:4])
        if not start_year <= y <= end_year:
            continue
        i = pos[r["date"][5:]]
        for f in CLIM_FIELDS:
            if r[f] is not None:
                sums[f][i][0] += r[f]
                sums[f][i][1] += 1
    clim = {}
    for i, k in enumerate(keys):
        entry = {}
        for f in CLIM_FIELDS:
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


def _year_so_far(rows, as_of):
    """Extremes of each record kind in the calendar year of the latest observation."""
    year = as_of[:4]
    year_rows = [r for r in rows if r["date"][:4] == year]
    out = {"year": int(year)}
    for kind, field, direction in RECORD_KINDS:
        vals = [{"date": r["date"], "value": _value(r, field)} for r in year_rows
                if _value(r, field) is not None]
        out[kind] = _ranked(vals, direction, 1)[0] if vals else None
    return out


def season_of(iso):
    """Meteorological season containing a date: (name, start date, label), e.g.
    ("winter", "2026-12-01", "winter 2026/27")."""
    y, m = int(iso[:4]), int(iso[5:7])
    if m in (12, 1, 2):
        start_year = y if m == 12 else y - 1
        return "winter", f"{start_year}-12-01", f"winter {start_year}/{str(start_year + 1)[-2:]}"
    name, start_month = {3: ("spring", 3), 4: ("spring", 3), 5: ("spring", 3),
                         6: ("summer", 6), 7: ("summer", 6), 8: ("summer", 6),
                         9: ("autumn", 9), 10: ("autumn", 9), 11: ("autumn", 9)}[m]
    return name, f"{y}-{start_month:02d}-01", f"{name} {y}"


def _season_so_far(rows, as_of):
    name, start, label = season_of(as_of)
    season_rows = [r for r in rows if r["date"] >= start]
    out = {"season": name, "start": start, "label": label}
    for kind, field, direction in RECORD_KINDS:
        vals = [{"date": r["date"], "value": _value(r, field)} for r in season_rows
                if _value(r, field) is not None]
        out[kind] = _ranked(vals, direction, 1)[0] if vals else None
    return out


def _month_aggregates(rows):
    """{ "YYYY-MM": {"RR_sum", "RR_n", "Tm_sum", "Tm_n"} } — Tm is the daily mean (Tx+Tn)/2."""
    out = {}
    for r in rows:
        a = out.setdefault(r["date"][:7], {"RR_sum": 0.0, "RR_n": 0, "Tm_sum": 0.0, "Tm_n": 0,
                                           "RR_to": None, "Tm_to": None})
        if r["RR"] is not None:
            a["RR_sum"] += r["RR"]
            a["RR_n"] += 1
            a["RR_to"] = r["date"]
        if r["Tx"] is not None and r["Tn"] is not None:
            a["Tm_sum"] += (r["Tx"] + r["Tn"]) / 2
            a["Tm_n"] += 1
            a["Tm_to"] = r["date"]
    return out


def _monthly_total_records(aggregates):
    """Per calendar month: wettest months (complete rainfall) and warmest/coldest by mean temperature.

    A month counts for rainfall only if every day has a reading (a missing day
    could hide rain), and for mean temperature if at most 2 days are missing.
    """
    by_month = {f"{m:02d}": {"RR": [], "Tm": []} for m in range(1, 13)}
    for ym, a in aggregates.items():
        y, m = int(ym[:4]), int(ym[5:7])
        days = calendar.monthrange(y, m)[1]
        if a["RR_n"] == days:
            by_month[ym[5:]]["RR"].append({"date": ym, "value": round(a["RR_sum"], 1)})
        if a["Tm_n"] >= days - 2:
            by_month[ym[5:]]["Tm"].append({"date": ym, "value": round(a["Tm_sum"] / a["Tm_n"], 2)})
    return {m: {"RR_total_hi": _ranked(v["RR"], "hi"),
                "Tmean_hi": _ranked(v["Tm"], "hi"),
                "Tmean_lo": _ranked(v["Tm"], "lo"),
                "n_years": {"RR": len(v["RR"]), "Tm": len(v["Tm"])}}
            for m, v in by_month.items()}


def _month_to_date(aggregates, last_obs):
    ym = last_obs[:7]
    a = aggregates.get(ym)
    if not a:
        return None
    return {
        "month": ym,
        "RR": {"sum": round(a["RR_sum"], 1), "days": a["RR_n"], "to": a["RR_to"]},
        "Tmean": {"sum": round(a["Tm_sum"], 2), "days": a["Tm_n"], "to": a["Tm_to"]},
    }


def _with_two_day_rain(rows):
    """Copies of rows with RR2 = RR[D] + RR[D+1] where both days are present."""
    out = [dict(r) for r in rows]
    for r, nxt in zip(out, out[1:] + [None]):
        ok = (nxt is not None and r["RR"] is not None and nxt["RR"] is not None
              and date.fromisoformat(nxt["date"]) - date.fromisoformat(r["date"]) == timedelta(days=1))
        r["RR2"] = round(r["RR"] + nxt["RR"], 1) if ok else None
    if out:
        out[-1]["RR2"] = None
    return out


def _quantile(sorted_values, q):
    k = (len(sorted_values) - 1) * q / 100
    f = int(k)
    c = min(f + 1, len(sorted_values) - 1)
    return round(sorted_values[f] + (sorted_values[c] - sorted_values[f]) * (k - f), 1)


def _window_percentiles(rows, start_year, end_year):
    """{field: {MM-DD: {"n", "q": [values at PCT_LEVELS], "max": [value, date], "min": [value, date]}}}
    over start_year..end_year, ±PCT_HALF_WINDOW days around each date (latest
    date wins a tie for the maximum, earliest for the minimum)."""
    keys = [(date(2000, 1, 1) + timedelta(days=i)).strftime("%m-%d") for i in range(366)]
    pos = {k: i for i, k in enumerate(keys)}
    by_day = {f: [[] for _ in keys] for f in PCT_FIELDS}
    for r in rows:
        if not start_year <= int(r["date"][:4]) <= end_year:
            continue
        i = pos[r["date"][5:]]
        for f in PCT_FIELDS:
            if r[f] is not None:
                by_day[f][i].append((r[f], r["date"]))
    out = {}
    for f in PCT_FIELDS:
        table = {}
        for i, k in enumerate(keys):
            vals = []
            for off in range(-PCT_HALF_WINDOW, PCT_HALF_WINDOW + 1):
                vals.extend(by_day[f][(i + off) % 366])
            if not vals:
                continue
            vals.sort(key=lambda e: (e[0], e[1]))
            only = [v for v, _ in vals]
            hi = max(vals, key=lambda e: (e[0], e[1]))
            lo = min(vals, key=lambda e: (e[0], e[1]))
            table[k] = {"n": len(vals), "q": [_quantile(only, q) for q in PCT_LEVELS],
                        "max": list(hi), "min": list(lo)}
        out[f] = table
    return out


def _named_days(rows):
    """Every year's value on each named day, for ranking: {MM-DD: {field: [entries, highest first]}}."""
    out = {}
    for md in NAMED_DAYS:
        out[md] = {}
        for f in NAMED_FIELDS:
            vals = [{"date": r["date"], "value": r[f]} for r in rows if r["date"][5:] == md and r[f] is not None]
            out[md][f] = sorted(vals, key=lambda e: (-e["value"], e["date"]))
    return out


def _frost_dates(rows, current_year):
    """Last air frost (Tn < 0) of each spring (Jan–Jun) and first of each autumn (Jul–Dec).

    Only years with at most 10 missing Tn values in the half-year are used. A
    year without a frost in the half-year is listed with date None.
    """
    halves = {}
    for r in rows:
        y, m = int(r["date"][:4]), int(r["date"][5:7])
        h = halves.setdefault((y, "spring" if m <= 6 else "autumn"), {"n": 0, "frosts": []})
        if r["Tn"] is not None:
            h["n"] += 1
            if r["Tn"] < 0:
                h["frosts"].append(r["date"])
    out = {"last_spring": [], "first_autumn": [], "current": {}}
    for (y, half), h in sorted(halves.items()):
        frost = (max(h["frosts"]) if half == "spring" else min(h["frosts"])) if h["frosts"] else None
        if y == current_year:
            out["current"][half] = frost
            continue
        if h["n"] >= (181 if half == "spring" else 184) - 10:
            out["last_spring" if half == "spring" else "first_autumn"].append({"year": y, "date": frost})
    return out


def build_records(rows, today=None):
    today = today or date.today()
    rows = _with_two_day_rain(rows)
    start, end, label = wmo_period(today)
    last = {f: _last_date(rows, f) for f in RECORD_FIELDS}
    aggregates = _month_aggregates(rows)
    return {
        "first_date": rows[0]["date"],
        "field_start": {f: next((r["date"] for r in rows if r[f] is not None), None) for f in RECORD_FIELDS},
        "last_obs": last,
        "normals_period": label,
        "all_time": _record_tables(rows, lambda d: "all")["all"],
        "monthly": _record_tables(rows, lambda d: d[5:7]),
        "monthly_totals": _monthly_total_records(aggregates),
        "month_to_date": _month_to_date(aggregates, max(last[f] for f in ("Tx", "Tn", "RR") if last[f])),
        "climatology": _calendar_climatology(rows, start, end),
        "year_so_far": _year_so_far(rows, last["Tx"]),
        "season_so_far": _season_so_far(rows, last["Tx"]),
        "percentiles": {
            "half_window": PCT_HALF_WINDOW,
            "levels": list(PCT_LEVELS),
            "full": {"label": f"since {rows[0]['date'][:4]}",
                     **_window_percentiles(rows, int(rows[0]["date"][:4]), int(last["Tx"][:4]) - 1)},
            "normal": {"label": f"in {label}", **_window_percentiles(rows, start, end)},
        },
        "named_days": {"names": NAMED_DAYS, **_named_days(rows)},
        "frost": _frost_dates(rows, int(last["Tn"][:4])),
    }
