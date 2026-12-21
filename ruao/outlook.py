"""Compare a forecast with the observatory record and write a templated narrative.

Every sentence is built from numbers computed here, never free text, so the
front page can't state a figure that isn't in the record or the forecast.

Three families of finding:

  daily records      a single forecast day against the all-time and monthly
                     records ("warmest December day on record"), the year so
                     far ("coldest night of 2026 so far") and the meteorological
                     season so far ("wettest day of the winter so far")
  month rainfall     rain observed so far this month + forecast rain, against
                     the wettest month on record
  month mean temp    observed days + forecast days + 1991-2020 averages for the
                     remaining days, against the warmest / coldest month

Daily findings use the chance of beating the record, read off the forecast
percentiles (ruao.forecast.chance) and quoted rounded to the nearest 10%:
  likely    chance ≥ 50%
  possible  chance 10–50%
  near      chance < 10%, but the median is within NEAR_MARGIN of a monthly
            record or would rank in that month's top 3
Year / season "so far" items need a chance of at least 50%.
Month totals compare the median and the 90th (or 10th) percentile of the
forecast with the record; summed percentiles are not a percentile of the sum,
so no chance is quoted for them.

Daily items and the day table cover the next DISPLAY_DAYS days; month totals
use every forecast day available in the month.
"""

import calendar
from datetime import date, datetime, timedelta, timezone

from .forecast import WINDOWS, chance
from .stats import MONTH_NAMES, season_of

DISPLAY_DAYS = 7
LIKELY_CHANCE = 0.5
POSSIBLE_CHANCE = 0.1
NEAR_MARGIN = {"Tx": 1.0, "Tn": 1.0, "Tbar": 1.0, "Tdiur": 1.0, "skz": 0.3, "ggx_ms": 2.0, "Pmsl": 3.0}
NEAR_MONTH_TEMP = 0.3            # °C from a monthly mean-temperature record
NEAR_MONTH_RAIN_FRACTION = 0.9   # projected month total as a fraction of the record
MIN_KNOWN_FRACTION = 0.6         # share of the month observed or forecast before projecting a mean
MIN_YEAR_DAY = 32                # "of the year so far" only from February
MIN_SEASON_DAYS = 21             # "of the winter so far" only 3 weeks into the season
MAX_ITEMS = 6

ATTRIBUTION = "Forecast data supplied by the Met Office."
DISCLAIMER = ("Outlook produced by the University of Reading from Met Office forecast data and the "
              "observatory record. It is not a Met Office product, and forecasts are not certain.")

LEVEL_RANK = {"likely": 3, "possible": 2, "near": 1, "exceptional": 3, "unusual": 2}
SCOPE_RANK = {"all_time": 4, "month_total": 3, "monthly": 3, "named_day": 2.5, "year": 2, "season": 1,
              "frost": 0, "unusual": 0}
RECORD_SCOPES = ("all_time", "month_total", "monthly", "named_day")
SO_FAR_SCOPES = ("year", "season")

# Daily record kinds, in priority order: quantity, superlative, noun, all-time
# phrase, verb ("Friday could be the warmest day" / "could see the lowest pressure").
KIND_TEXT = {
    "Tx_hi": ("maximum", "warmest", "day", "the highest temperature ever recorded at the observatory", "be"),
    "Tn_lo": ("minimum", "coldest", "night", "the lowest temperature ever recorded at the observatory", "be"),
    "RR_hi": ("rainfall", "wettest", "day", "the wettest day ever recorded at the observatory", "be"),
    "Tx_lo": ("maximum", "coldest", "day", "the lowest daily maximum ever recorded at the observatory", "be"),
    "Tn_hi": ("minimum", "warmest", "night", "the highest overnight minimum ever recorded at the observatory", "be"),
    "Tbar_hi": ("daily mean temperature", "highest", "daily mean temperature",
                "the highest daily mean temperature ever recorded at the observatory", "see"),
    "Tbar_lo": ("daily mean temperature", "lowest", "daily mean temperature",
                "the lowest daily mean temperature ever recorded at the observatory", "see"),
    "ggx_ms_hi": ("maximum gust", "strongest", "gust", "the strongest gust ever recorded at the observatory", "see"),
    "Pmsl_hi": ("09 UTC sea-level pressure", "highest", "sea-level pressure",
                "the highest sea-level pressure ever recorded at the observatory", "see"),
    "Pmsl_lo": ("09 UTC sea-level pressure", "lowest", "sea-level pressure",
                "the lowest sea-level pressure ever recorded at the observatory", "see"),
    "skz_hi": ("sunshine", "sunniest", "day", "the sunniest day ever recorded at the observatory", "be"),
    "Tdiur_hi": ("temperature range", "largest", "daily temperature range",
                 "the largest daily temperature range ever recorded at the observatory", "see"),
    "Tdiur_lo": ("temperature range", "smallest", "daily temperature range",
                 "the smallest daily temperature range ever recorded at the observatory", "see"),
    "RR2_hi": ("rainfall", "wettest", "two days", "the wettest two days ever recorded at the observatory", "be"),
}

# Named-day records: superlative and suffix ("the highest Christmas Day minimum").
NAMED_KINDS = {"Tx_hi": ("warmest", ""), "Tx_lo": ("coldest", ""), "Tn_hi": ("highest", " minimum"),
               "Tn_lo": ("lowest", " minimum"), "RR_hi": ("wettest", "")}
ORDINALS = {2: "second", 3: "third"}
KIND_RANK = {k: i for i, k in enumerate(KIND_TEXT)}
# "Of the year / season so far" items; the derived and minor variables only
# count when they reach an actual record, to keep the list from filling up.
SO_FAR_KINDS = {"Tx_hi", "Tx_lo", "Tn_hi", "Tn_lo", "RR_hi", "ggx_ms_hi", "Pmsl_hi", "Pmsl_lo"}

# The line under the day table: monthly records for max, min and rain.
MONTH_RECORD_LINE = [("Tx_hi", "Highest max"), ("Tx_lo", "Lowest max"), ("Tn_hi", "Highest min"),
                     ("Tn_lo", "Lowest min"), ("RR_hi", "Wettest day")]


def split_kind(kind):
    """'ggx_ms_hi' → ('ggx_ms', 'hi')."""
    field, direction = kind.rsplit("_", 1)
    return field, direction


# ── Formatting helpers ────────────────────────────────────────────────────────

def _d(iso):
    return date.fromisoformat(iso)


def day_label(iso):
    d = _d(iso)
    return f"{d.strftime('%A')} {d.day} {MONTH_NAMES[d.month - 1]}"


def two_day_label(iso):
    """'Wednesday 23 and Thursday 24 December' / 'Thursday 31 December and Friday 1 January'."""
    a, b = _d(iso), _d(iso) + timedelta(days=1)
    if a.month == b.month:
        return f"{a.strftime('%A')} {a.day} and {b.strftime('%A')} {b.day} {MONTH_NAMES[b.month - 1]}"
    return f"{day_label(iso)} and {day_label(b.isoformat())}"


def when_label(iso, field):
    """How a forecast day is named: Tn is the minimum of the night ending 09 UTC on the day."""
    if field == "Tn":
        return f"the night into {day_label(iso)}"
    if field == "RR2":
        return two_day_label(iso)
    return day_label(iso)


def _cap(text):
    return text[:1].upper() + text[1:]


def short_date(iso):
    d = _d(iso)
    return f"{d.day} {MONTH_NAMES[d.month - 1]}"


def month_label(ym):
    return f"{MONTH_NAMES[int(ym[5:7]) - 1]} {ym[:4]}"


def fmt(value, field):
    if field == "RR":
        text = f"{value:.1f} mm"
    elif field == "skz":
        text = f"{value:.1f} hours"
    elif field == "ggx_ms":
        text = f"{value:.1f} m/s ({value * 2.237:.0f} mph)"
    elif field == "Pmsl":
        text = f"{value:.1f} hPa"
    else:
        text = f"{value:.1f}°C"
    return text.replace("-", "−")  # typographic minus sign


def fmt_range(low, high, field):
    """'14.2°C to 18.2°C', '6.8 to 7.2 hours', '13.2 to 17.8 m/s (30 to 40 mph)'."""
    if field == "ggx_ms":
        return f"{low:.1f} to {high:.1f} m/s ({low * 2.237:.0f} to {high * 2.237:.0f} mph)"
    if field in ("skz", "Pmsl", "RR"):
        unit = fmt(high, field).split(" ", 1)[1]
        return f"{low:.1f} to {high:.1f} {unit}".replace("-", "−")
    return f"{fmt(low, field)} to {fmt(high, field)}"


def _when(entry):
    """'2 December 1985' for a day, 'December 1934' for a month."""
    if len(entry["date"]) == 7:
        return month_label(entry["date"])
    d = _d(entry["date"])
    return f"{d.day} {MONTH_NAMES[d.month - 1]} {d.year}"


def record_text(entries, field):
    """'15.8°C (2 December 1985)', noting ties."""
    top = entries[0]
    ties = [e for e in entries if e["value"] == top["value"]]
    when = _when(ties[0])
    if len(ties) > 1:
        when += ", equalled " + ", ".join(_when(e) for e in ties[1:])
    return f"{fmt(top['value'], field)} ({when})"


def _join(labels):
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]


def _window_end(day_iso, field):
    d = _d(day_iso)
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc) + timedelta(hours=WINDOWS[field] + 24)


# ── Daily records ─────────────────────────────────────────────────────────────

def chance_text(p, below=None):
    """'around a 30% chance', 'less than a 5% chance', 'around an 80% chance'.
    below: for items defined by a chance under this threshold, never round up to it."""
    if p < 0.05:
        return "less than a 5% chance"
    if below is not None and p < below and round(p * 10) / 10 >= below:
        return f"less than a {round(below * 100)}% chance"
    if p > 0.95:
        return "more than a 95% chance"
    pct = int(round(p * 10)) * 10
    return f"around {'an' if pct == 80 else 'a'} {pct}% chance"


def _beats(kind, value, threshold):
    return value >= threshold if kind.endswith("hi") else value <= threshold


def _daily_level(kind, fc, entries, scope):
    """(level, chance) against a record table, or (None, chance)."""
    field, direction = split_kind(kind)
    c = fc.get("central")
    if c is None:
        return None, None
    record = entries[0]["value"]
    p = chance(fc, record, direction)
    if p is None:  # no percentiles: fall back to the central value
        p = 0.6 if _beats(kind, c, record) else 0.0
    if p >= LIKELY_CHANCE:
        return "likely", p
    if p >= POSSIBLE_CHANCE:
        return "possible", p
    if scope == "monthly":
        third = entries[2]["value"] if len(entries) >= 3 else None
        in_top3 = third is not None and _beats(kind, c, third)
        gap = (record - c) if direction == "hi" else (c - record)
        if in_top3 or (field in NEAR_MARGIN and gap <= NEAR_MARGIN[field]):
            return "near", p
    return None, p


def _so_far_level(kind, fc, entry):
    """'likely' if there's at least a 50% chance of beating the year / season extreme so far."""
    c = fc.get("central")
    if c is None:
        return None, None
    p = chance(fc, entry["value"], split_kind(kind)[1])
    if p is None:
        p = 0.6 if _beats(kind, c, entry["value"]) and c != entry["value"] else 0.0
    return ("likely" if p >= LIKELY_CHANCE else None), p


def _within_display(iso, now):
    return _d(iso) < now.date() + timedelta(days=DISPLAY_DAYS)


def _daily_candidates(forecast, records, now):
    last_obs = records.get("last_obs", {})
    ysf = records.get("year_so_far") or {}
    ssf = records.get("season_so_far") or {}
    first_year = (records.get("first_date") or "0000")[:4]
    # Fields whose record starts later than the rest get "(records from 2007)".
    starts_late = {f: d[:4] for f, d in (records.get("field_start") or {}).items() if d and d[:4] > first_year}
    out = []
    # Most extreme median on earlier forecast days, per kind: a later day is
    # only "the coldest so far" if it also beats the forecast days before it.
    earlier = {}
    for day in sorted(forecast["days"], key=lambda x: x["date"]):
        iso = day["date"]
        if not _within_display(iso, now):
            continue
        d = _d(iso)
        for kind in KIND_TEXT:
            field = split_kind(kind)[0]
            fc = day.get(field)
            # Skip windows that have already closed or are already in the record.
            if not fc or _window_end(iso, field) <= now or (last_obs.get(field) and iso <= last_obs[field]):
                continue
            prior = earlier.get(kind)
            c = fc.get("central")
            if c is not None:
                earlier[kind] = c if prior is None else (max(prior, c) if kind.endswith("hi") else min(prior, c))
            beats_prior = c is not None and (prior is None or ((c > prior) if kind.endswith("hi") else (c < prior)))

            def add(scope, entries, level, p, **extra):
                out.append({"type": "daily", "date": iso, "kind": kind, "field": field, "scope": scope,
                            "level": level, "chance": p, "forecast": fc, "entries": entries,
                            "since": starts_late.get(field), **extra})

            for scope, table in (("all_time", records["all_time"]), ("monthly", records["monthly"].get(iso[5:7]))):
                if table and table.get(kind):
                    level, p = _daily_level(kind, fc, table[kind], scope)
                    if level:
                        add(scope, table[kind], level, p)
            if not beats_prior or kind not in SO_FAR_KINDS:
                continue
            entry = ysf.get(kind)
            if entry and d.year == ysf.get("year") and d.timetuple().tm_yday >= MIN_YEAR_DAY:
                level, p = _so_far_level(kind, fc, entry)
                if level:
                    add("year", [entry], level, p)
            entry = ssf.get(kind)
            _, season_start, season_label = season_of(iso)
            if entry and season_start == ssf.get("start") and (d - _d(season_start)).days >= MIN_SEASON_DAYS:
                level, p = _so_far_level(kind, fc, entry)
                if level:
                    add("season", [entry], level, p, season_label=season_label)
    return out


def _named_day_candidates(forecast, records, now):
    """Named days (Christmas Day, …) against that date's own history."""
    named = records.get("named_days") or {}
    names = named.get("names") or {}
    last_obs = records.get("last_obs", {})
    out = []
    for day in forecast["days"]:
        iso = day["date"]
        md = iso[5:]
        if md not in names or not _within_display(iso, now):
            continue
        for kind in NAMED_KINDS:
            field, direction = split_kind(kind)
            fc = day.get(field)
            history = (named.get(md) or {}).get(field) or []
            if (not fc or fc.get("central") is None or not history or _window_end(iso, field) <= now
                    or (last_obs.get(field) and iso <= last_obs[field])):
                continue
            entries = history if direction == "hi" else list(reversed(history))
            entries = sorted(entries, key=lambda e: ((-e["value"]) if direction == "hi" else e["value"], e["date"]))
            c = fc["central"]
            p = chance(fc, entries[0]["value"], direction)
            if p is None:
                p = 0.6 if _beats(kind, c, entries[0]["value"]) else 0.0
            rank = 1 + sum(1 for e in entries if (e["value"] > c if direction == "hi" else e["value"] < c))
            if p >= LIKELY_CHANCE:
                level = "likely"
            elif p >= POSSIBLE_CHANCE:
                level = "possible"
            elif rank <= 3 and not (field == "RR" and c < 1.0):
                level = "near"
            else:
                continue
            out.append({"type": "daily", "date": iso, "kind": kind, "field": field, "scope": "named_day",
                        "level": level, "chance": p, "forecast": fc, "entries": entries[:3],
                        "rank": rank, "name": names[md], "since": None})
    return out


def named_day_sentence(f):
    kind, field = f["kind"], f["field"]
    quantity = KIND_TEXT[kind][0]
    sup, suffix = NAMED_KINDS[kind]
    fc = f["forecast"]
    when = f"{f['name']} ({day_label(f['date'])})"
    if field == "Tn":
        when = f"the night into {when}"
    c = fmt(fc["central"], field)
    rng = ""
    if fc.get("low") is not None and fc.get("high") is not None:
        rng = f" (likely range {fmt_range(fc['low'], fc['high'], field)})"
    rain_window = " in the 24 hours from 09 UTC" if field == "RR" else ""
    rec = record_text(f["entries"], field)
    odds = chance_text(f["chance"], below=POSSIBLE_CHANCE if f["level"] == "near" else None)
    record_name = f"the {sup} {f['name']}{suffix} on record"
    ranked = f"the {ORDINALS[f['rank']]}-{sup} {f['name']}{suffix} on record" if f["rank"] in ORDINALS else None
    if f["level"] in ("likely", "possible"):
        lead = (f"**{_cap(when)}** could be {record_name}" if f["level"] == "likely"
                else f"There is an outside chance **{when}** could be {record_name}")
        text = f"{lead}: forecast {quantity} **{c}**{rain_window}{rng}, with {odds} of reaching the record of **{rec}**."
        if ranked and f["level"] == "possible":
            text += f" At the forecast value it would be {ranked}."
        return text
    return (f"**{_cap(when)}**: the forecast {quantity} of **{c}**{rain_window}{rng} would make it {ranked} "
            f"(record **{rec}**; {odds} of reaching it).")


def _select_daily(candidates):
    """At most one statement per (day, kind) and one per record.

    Actual records are handled before year / season "so far" items; within
    each, strongest level first, then most important scope, so a "likely"
    monthly record wins over an "outside chance" of an all-time one.
    For each record, the day with the highest chance is kept and other days at
    the same level are listed in "also". Days not mentioned remain available to
    other records (e.g. the year or season so far).
    """
    covered, out = set(), []
    groups = {}
    for c in candidates:
        groups.setdefault((c["scope"], c["kind"]), []).append(c)

    # Actual records before year / season "so far" items, whatever their level.
    def order(key):
        return (key[0] in ("year", "season"), -max(LEVEL_RANK[c["level"]] for c in groups[key]),
                -SCOPE_RANK[key[0]], KIND_RANK[key[1]])

    for (scope, kind) in sorted(groups, key=order):
        group = [c for c in groups[(scope, kind)] if (c["date"], kind) not in covered]
        if not group:
            continue
        sign = 1 if kind.endswith("hi") else -1
        group.sort(key=lambda c: (-LEVEL_RANK[c["level"]], -(c["chance"] or 0), -sign * c["forecast"]["central"]))
        best = dict(group[0])
        best["also"] = sorted(c["date"] for c in group[1:] if c["level"] == best["level"])
        for iso in [best["date"], *best["also"]]:
            covered.add((iso, kind))
        out.append(best)
    return out


def daily_sentence(f):
    kind, field, scope = f["kind"], f["field"], f["scope"]
    if scope == "named_day":
        return named_day_sentence(f)
    quantity, sup, noun, all_time, verb = KIND_TEXT[kind]
    when = when_label(f["date"], field)
    fc = f["forecast"]
    c = fmt(fc["central"], field)
    rec = record_text(f["entries"], field)
    month = MONTH_NAMES[_d(f["date"]).month - 1]
    rng = ""
    if fc.get("low") is not None and fc.get("high") is not None:
        rng = f" (likely range {fmt_range(fc['low'], fc['high'], field)})"
    rain_window = {"RR": " in the 24 hours from 09 UTC", "RR2": " in the 48 hours from 09 UTC"}.get(field, "")
    odds = chance_text(f["chance"]) if f.get("chance") is not None else None
    since = f" (records from {f['since']})" if f.get("since") else ""

    if scope == "all_time":
        subject = all_time + since
    elif scope == "monthly":
        subject = f"the {sup} {month} {noun} on record{since}"
    elif scope == "season":
        subject = f"the {sup} {noun} of the {season_of(f['date'])[0]} so far"
    else:
        subject = f"the {sup} {noun} of {_d(f['date']).year} so far"

    if scope in ("year", "season"):
        text = (f"**{_cap(when)}** could {verb} {subject}: forecast {quantity} **{c}**{rain_window}{rng}, "
                f"compared with {rec}.")
    elif f["level"] in ("likely", "possible"):
        lead = f"**{_cap(when)}** could {verb} {subject}" if f["level"] == "likely" else \
               f"There is an outside chance **{when}** could {verb} {subject}"
        text = (f"{lead}: forecast {quantity} **{c}**{rain_window}{rng}, with {odds} of reaching "
                f"the record of **{rec}**.")
    else:  # near, monthly only
        odds = chance_text(f["chance"], below=POSSIBLE_CHANCE)
        gap = abs(f["entries"][0]["value"] - fc["central"])
        if field in NEAR_MARGIN and gap <= NEAR_MARGIN[field]:
            text = (f"**{_cap(when)}**: the forecast {quantity} of **{c}**{rng} is close to the {month} record "
                    f"of **{rec}** ({odds} of reaching it).")
        else:
            plural = noun if noun.endswith("days") else noun + "s"
            text = (f"**{_cap(when)}**: the forecast {quantity} of **{c}**{rain_window} would rank among the "
                    f"three {sup} {month} {plural} on record{since} (record **{rec}**).")

    if f.get("also"):
        verb = "also do so" if scope in ("year", "season") else "also reach it"
        text += f" {_cap(_join([when_label(d, field) for d in f['also']]))} could {verb}."
    return text


# ── Unusual for the time of year ─────────────────────────────────────────────

# kind: (temperature word or None, noun, quantity, comparative)
UNUSUAL_KINDS = {
    "Tx_hi": (None, "day", "maximum"),
    "Tx_lo": ("cold", "day", "maximum"),
    "Tn_hi": (None, "night", "minimum"),
    "Tn_lo": ("cold", "night", "minimum"),
    "RR_hi": ("wet", "day", "rainfall"),
    "RR2_hi": ("wet", "two days", "rainfall"),
}
UNUSUAL_PCT = 5          # beyond the 5th / 95th percentile: "unusually"
EXCEPTIONAL_PCT = 1      # beyond the 1st / 99th: "exceptionally"
MIN_UNUSUAL_RAIN = 1.0   # mm: don't call a dry-season drizzle unusually wet


def _warm_word(iso):
    return "mild" if _d(iso).month in (11, 12, 1, 2, 3) else "warm"


def share_beyond(value, table, levels, direction):
    """Fraction of the climatology at or beyond value (≥ for "hi", ≤ for "lo"),
    interpolated between the stored percentiles; 0 beyond the extreme value."""
    q = table["q"]
    if direction == "hi":
        if value > table["max"][0]:
            return 0.0
        points = list(zip(q, levels)) + [(table["max"][0], 100.0)]
        below = 0.0
        for (v0, l0), (v1, l1) in zip(points, points[1:]):
            if value >= v1:
                below = l1
            elif value >= v0:
                below = l0 if v1 == v0 else l0 + (l1 - l0) * (value - v0) / (v1 - v0)
                break
        return max(0.0, 1 - below / 100)
    if value < table["min"][0]:
        return 0.0
    points = [(table["min"][0], 0.0)] + list(zip(q, levels))
    at_or_below = 1.0
    for (v0, l0), (v1, l1) in zip(points, points[1:]):
        if value <= v0:
            at_or_below = l0
            break
        if value <= v1:
            at_or_below = l0 + (l1 - l0) * (value - v0) / (v1 - v0) if v1 != v0 else l1
            break
    else:
        at_or_below = 100.0
    return min(1.0, at_or_below / 100)


def _pct_level(value, table, levels, direction):
    q = dict(zip(levels, table["q"]))
    if direction == "hi":
        if value >= q[100 - EXCEPTIONAL_PCT]:
            return "exceptional"
        return "unusual" if value > q[100 - UNUSUAL_PCT] else None
    if value <= q[EXCEPTIONAL_PCT]:
        return "exceptional"
    return "unusual" if value < q[UNUSUAL_PCT] else None


def _unusual_candidates(forecast, records, now, covered):
    pct = records.get("percentiles")
    if not pct:
        return []
    levels = pct["levels"]
    last_obs = records.get("last_obs", {})
    out = []
    for day in forecast["days"]:
        iso = day["date"]
        if not _within_display(iso, now):
            continue
        for kind in UNUSUAL_KINDS:
            field, direction = split_kind(kind)
            fc = day.get(field)
            full = (pct["full"].get(field) or {}).get(iso[5:])
            if (not fc or fc.get("central") is None or not full or (iso, kind) in covered
                    or _window_end(iso, field) <= now or (last_obs.get(field) and iso <= last_obs[field])):
                continue
            c = fc["central"]
            if field in ("RR", "RR2") and c < MIN_UNUSUAL_RAIN:
                continue
            level = _pct_level(c, full, levels, direction)
            if not level:
                continue
            normal = (pct["normal"].get(field) or {}).get(iso[5:])
            out.append({"type": "unusual", "scope": "unusual", "date": iso, "kind": kind, "field": field,
                        "level": level, "forecast": fc, "chance": None,
                        "share_full": share_beyond(c, full, levels, direction),
                        "share_normal": share_beyond(c, normal, levels, direction) if normal else None,
                        "extreme": full["max"] if direction == "hi" else full["min"],
                        "full_label": pct["full"]["label"], "normal_label": pct["normal"]["label"],
                        "half_window": pct["half_window"]})
    # One item per kind: the rarest day, with the other flagged days in "also".
    best = {}
    for c in out:
        best.setdefault(c["kind"], []).append(c)
    items = []
    for kind, group in best.items():
        group.sort(key=lambda c: (c["share_full"], c["date"]))
        top = dict(group[0])
        top["also"] = sorted(c["date"] for c in group[1:])
        items.append(top)
    return items


def _window_text(iso, half, field):
    a, b = _d(iso) - timedelta(days=half), _d(iso) + timedelta(days=half)
    if field == "RR2":
        prefix = "two-day periods starting"
    else:
        prefix = "nights ending" if field == "Tn" else "days"
    if a.month == b.month:
        span = f"{a.day} and {b.day} {MONTH_NAMES[b.month - 1]}"
    else:
        span = f"{a.day} {MONTH_NAMES[a.month - 1]} and {b.day} {MONTH_NAMES[b.month - 1]}"
    return f"{prefix} between {span}"


def _share_text(f):
    if f < 0.01:
        return "fewer than 1 in 100"
    return f"about {round(f * 100)}%"


def unusual_sentence(f):
    kind, field, iso = f["kind"], f["field"], f["date"]
    word, noun, quantity = UNUSUAL_KINDS[kind]
    word = word or _warm_word(iso)
    adverb = "exceptionally" if f["level"] == "exceptional" else "unusually"
    fc = f["forecast"]
    rng = ""
    if fc.get("low") is not None and fc.get("high") is not None:
        rng = f" (likely range {fmt_range(fc['low'], fc['high'], field)})"
    rain_window = {"RR": " in the 24 hours from 09 UTC", "RR2": " in the 48 hours from 09 UTC"}.get(field, "")
    when = when_label(iso, field)
    article = "an" if adverb[0] in "aeiou" else "a"
    subject = f"{adverb} {word} {noun}" if noun == "two days" else f"{article} {adverb} {word} {noun}"
    text = (f"**{_cap(when)}** could be {subject} for the time of year: forecast {quantity} "
            f"**{fmt(fc['central'], field)}**{rain_window}{rng}. ")
    window = _window_text(iso, f["half_window"], field)
    direction = split_kind(kind)[1]
    this = f"this {word}"
    if f["share_full"] == 0:
        extreme_word = "highest" if direction == "hi" else "lowest"
        text += (f"None of the {window} {f['full_label']} has been {this}; the {extreme_word} was "
                 f"{fmt(f['extreme'][0], field)} ({_when({'date': f['extreme'][1]})}).")
    else:
        normal = f["share_normal"]
        if normal is None:
            tail = ""
        elif normal == 0:
            tail = f" (none {f['normal_label']})"
        else:
            tail = f" ({_share_text(normal)} {f['normal_label']})"
        share = f["share_full"]
        lead = "Fewer than 1 in 100" if share < 0.01 else f"Only {_share_text(share)} of"
        text += f"{lead} {window} {f['full_label']} have been {this}{tail}."
    if f.get("also"):
        text += f" {_cap(_join([when_label(d, field) for d in f['also']]))} could also be {adverb} {word}."
    return text


# ── Late spring / early autumn air frost ──────────────────────────────────────

FROST_RARITY = 0.25   # flag frosts later (earlier) than in 75% of springs (autumns)


def _frost_candidates(forecast, records, now):
    frost = records.get("frost")
    if not frost:
        return []
    last_obs = records.get("last_obs", {})
    out = []
    for day in forecast["days"]:
        iso = day["date"]
        fc = day.get("Tn")
        m = _d(iso).month
        if (not fc or not _within_display(iso, now) or _window_end(iso, "Tn") <= now
                or (last_obs.get("Tn") and iso <= last_obs["Tn"])):
            continue
        if 3 <= m <= 6:
            season, history = "spring", frost["last_spring"]
            this_side = [e for e in history if e["date"] and e["date"][5:] >= iso[5:]]
        elif 8 <= m <= 11:
            current = (frost.get("current") or {}).get("autumn")
            if current and current[:4] == iso[:4]:
                continue   # the autumn has already had its first frost
            season, history = "autumn", frost["first_autumn"]
            this_side = [e for e in history if e["date"] and e["date"][5:] <= iso[5:]]
        else:
            continue
        if not history:
            continue
        rarity = len(this_side) / len(history)
        if rarity > FROST_RARITY:
            continue
        p = chance(fc, -0.05, "lo")
        if p is None:
            p = 0.6 if fc.get("central") is not None and fc["central"] < 0 else 0.0
        if p < POSSIBLE_CHANCE:
            continue
        # Latest (earliest) date on record; the first year to reach it on a tie.
        dated = [e for e in history if e["date"]]
        extreme = (max(dated, key=lambda e: (e["date"][5:], -e["year"])) if season == "spring"
                   else min(dated, key=lambda e: (e["date"][5:], e["year"]))) if dated else None
        recent = max(this_side, key=lambda e: e["year"], default=None)
        out.append({"type": "frost", "scope": "frost", "kind": "frost_" + season, "field": "Tn", "date": iso,
                    "season": season, "level": "likely" if p >= LIKELY_CHANCE else "possible", "chance": p,
                    "forecast": fc, "rarity": rarity, "years": len(history),
                    "since": history[0]["year"], "recent": recent, "extreme": extreme})
    # One item per season: spring keeps the latest flagged night, autumn the earliest.
    items = []
    for season in ("spring", "autumn"):
        group = [c for c in out if c["season"] == season]
        if not group:
            continue
        group.sort(key=lambda c: (-LEVEL_RANK[c["level"]], c["rarity"]))
        top = dict(group[0])
        top["also"] = sorted(c["date"] for c in group[1:] if c["level"] == top["level"])
        items.append(top)
    return items


def frost_sentence(f):
    fc = f["forecast"]
    late = f["season"] == "spring"
    rng = ""
    if fc.get("low") is not None and fc.get("high") is not None:
        rng = f" (likely range {fmt_range(fc['low'], fc['high'], 'Tn')})"
    when = when_label(f["date"], "Tn")
    adj = "late" if late else "early"
    text = (f"**{_cap(when)}** could bring {'a' if late else 'an'} {adj} air frost: forecast minimum "
            f"**{fmt(fc['central'], 'Tn')}**{rng}, with {chance_text(f['chance'])} of falling below 0°C. ")
    which = "last air frost of spring" if late else "first air frost of autumn"
    how = "this late" if late else "this early"
    if f["rarity"] == 0:
        text += f"No year since {f['since']} has had its {which} {how}"
        if f["extreme"]:
            text += f"; the {'latest' if late else 'earliest'} was {_when({'date': f['extreme']['date']})}"
        text += "."
    else:
        share = "fewer than 1%" if f["rarity"] < 0.01 else f"{round(f['rarity'] * 100)}%"
        text += f"The {which} has come {how} in only {share} of years since {f['since']}"
        if f["recent"]:
            text += f", most recently {_when({'date': f['recent']['date']})}"
        if f["extreme"]:
            text += f"; the {'latest' if late else 'earliest'} on record was {_when({'date': f['extreme']['date']})}"
        text += "."
    if f.get("also"):
        text += f" {_cap(_join([when_label(d, 'Tn') for d in f['also']]))} could also bring a frost."
    return text


# ── Month totals: observed so far + forecast ──────────────────────────────────

def _forecast_months(forecast, now):
    """Months covered by forecast days whose windows haven't closed, in order."""
    months = []
    for day in forecast["days"]:
        if _window_end(day["date"], "Tx") > now and day["date"][:7] not in months:
            months.append(day["date"][:7])
    return months


def _month_rain(ym, forecast, records, now):
    table = (records.get("monthly_totals") or {}).get(ym[5:], {}).get("RR_total_hi")
    if not table:
        return None
    mtd = records.get("month_to_date") or {}
    observed = mtd["RR"]["sum"] if mtd.get("month") == ym else 0.0
    observed_to = mtd["RR"]["to"] if mtd.get("month") == ym else None
    last_rr = records.get("last_obs", {}).get("RR")

    total, by_day, passed_on, forecast_sum, wet_sum = observed, [], None, 0.0, 0.0
    record = table[0]["value"]
    for day in forecast["days"]:
        iso = day["date"]
        if iso[:7] != ym or not day.get("RR") or (last_rr and iso <= last_rr) or _window_end(iso, "RR") <= now:
            continue
        forecast_sum += day["RR"]["central"]
        wet_sum += day["RR"].get("high") if day["RR"].get("high") is not None else day["RR"]["central"]
        total += day["RR"]["central"]
        by_day.append(iso)
        if passed_on is None and total >= record:
            passed_on = iso
    if not by_day:
        return None

    # Median daily totals summed ("central"); 90th percentiles summed ("wet end"),
    # which overstates the wet end of the month total, so it only earns "possible".
    if observed >= record or total >= record:
        level = "likely"
    elif observed + wet_sum >= record:
        level = "possible"
    elif total >= NEAR_MONTH_RAIN_FRACTION * record:
        level = "near"
    else:
        return None

    first_fc = _d(by_day[0])
    gap_from = _d(last_rr) + timedelta(days=1) if last_rr else None
    gap_days = (first_fc - gap_from).days if gap_from and gap_from < first_fc else 0
    return {"type": "month_rain", "date": by_day[0], "month": ym, "scope": "month_total", "level": level,
            "observed": round(observed, 1), "observed_to": observed_to, "forecast_sum": round(forecast_sum, 1),
            "total": round(total, 1), "wet_total": round(observed + wet_sum, 1),
            "passed_on": passed_on, "forecast_to": by_day[-1],
            "gap_days": gap_days, "entries": table}


def _month_temperature(ym, forecast, records, now):
    totals = (records.get("monthly_totals") or {}).get(ym[5:], {})
    if not totals.get("Tmean_hi"):
        return None
    y, m = int(ym[:4]), int(ym[5:7])
    days_in_month = calendar.monthrange(y, m)[1]
    mtd = records.get("month_to_date") or {}
    obs = mtd.get("Tmean") if mtd.get("month") == ym else None
    obs_sum, obs_n = (obs["sum"], obs["days"]) if obs else (0.0, 0)
    obs_to = obs["to"] if obs else None

    fc_days = {}
    for day in forecast["days"]:
        iso = day["date"]
        tx, tn = day.get("Tx"), day.get("Tn")
        if iso[:7] != ym or not tx or not tn or (obs_to and iso <= obs_to) or _window_end(iso, "Tx") <= now:
            continue
        fc_days[iso] = day
    if not fc_days or (obs_n + len(fc_days)) / days_in_month < MIN_KNOWN_FRACTION:
        return None

    observed_dates = set()
    if obs_to:
        observed_dates = {f"{ym}-{i:02d}" for i in range(1, _d(obs_to).day + 1)}

    def projected(which):
        total = obs_sum
        for i in range(1, days_in_month + 1):
            iso = f"{ym}-{i:02d}"
            if iso in observed_dates:
                continue
            if iso in fc_days:
                tx, tn = fc_days[iso]["Tx"], fc_days[iso]["Tn"]
                vx = tx.get(which) if tx.get(which) is not None else tx["central"]
                vn = tn.get(which) if tn.get(which) is not None else tn["central"]
                total += (vx + vn) / 2
            else:
                clim = records["climatology"][iso[5:]]
                total += (clim["Tx"] + clim["Tn"]) / 2
        return total / days_in_month

    central, low, high = projected("central"), projected("low"), projected("high")
    for kind, beats, edge in (("Tmean_hi", lambda v, r: v >= r, high), ("Tmean_lo", lambda v, r: v <= r, low)):
        entries = totals[kind]
        record = entries[0]["value"]
        if beats(central, record):
            level = "likely"
        elif beats(edge, record):
            level = "possible"
        elif abs(central - record) <= NEAR_MONTH_TEMP:
            level = "near"
        else:
            continue
        return {"type": "month_temp", "date": min(fc_days), "month": ym, "scope": "month_total",
                "kind": kind, "level": level, "projected": round(central, 1), "edge": round(edge, 1),
                "observed_mean": round(obs_sum / obs_n, 1) if obs_n else None, "observed_to": obs_to,
                "forecast_to": max(fc_days), "known_days": obs_n + len(fc_days),
                "days_in_month": days_in_month, "entries": entries}
    return None


def month_rain_sentence(f):
    month = MONTH_NAMES[int(f["month"][5:7]) - 1]
    rec = record_text(f["entries"], "RR")
    this = f"**{month_label(f['month'])}**"
    if f["observed"] >= f["entries"][0]["value"]:
        return (f"{this} is already the wettest {month} on record: **{fmt(f['observed'], 'RR')}** has fallen "
                f"up to {short_date(f['observed_to'])}, beating **{rec}**.")
    observed = (f"**{fmt(f['observed'], 'RR')}** has fallen up to {short_date(f['observed_to'])}"
                if f["observed_to"] else "No rain has been recorded yet this month")
    gap = (f" Rain since {short_date(f['observed_to'])} isn't in the record yet, so the total may be higher."
           if f["observed_to"] and f["gap_days"] > 0 else "")
    forecast = (f"and about **{fmt(f['forecast_sum'], 'RR')}** more is forecast to {short_date(f['forecast_to'])}, "
                f"giving **{fmt(f['total'], 'RR')}**")
    if f["level"] == "near":
        pct = round(100 * f["total"] / f["entries"][0]["value"])
        return (f"{this} is heading towards the wettest {month} on record: {observed}, {forecast}, "
                f"{pct}% of the record **{rec}**.{gap}")
    if f["level"] == "possible":
        return (f"There is an outside chance {this} becomes the wettest {month} on record: {observed}, "
                f"{forecast}, short of the record of **{rec}**. If rain is at the wetter end of the forecast, "
                f"the total would reach {fmt(f['wet_total'], 'RR')}.{gap}")
    by = f" by **{day_label(f['passed_on'])}**" if f["passed_on"] else ""
    return (f"{this} could become the wettest {month} on record{by}: {observed}, {forecast}, "
            f"against the record of **{rec}**.{gap}")


def month_temp_sentence(f):
    month = MONTH_NAMES[int(f["month"][5:7]) - 1]
    sup = "warmest" if f["kind"] == "Tmean_hi" else "coldest"
    rec = record_text(f["entries"], "T")
    this = f"**{month_label(f['month'])}**"
    so_far = (f"The mean temperature so far is {fmt(f['observed_mean'], 'T')} (to {short_date(f['observed_to'])}). "
              if f["observed_mean"] is not None else "")
    basis = (f"Combining the observations with the forecast to {short_date(f['forecast_to'])}, and assuming "
             f"average conditions for the rest of the month, gives a mean of **{fmt(f['projected'], 'T')}**")
    if f["level"] == "likely":
        return f"{this} could end as the {sup} {month} on record. {so_far}{basis}, against the record of **{rec}**."
    if f["level"] == "possible":
        side = "warmer" if f["kind"] == "Tmean_hi" else "colder"
        return (f"There is an outside chance {this} ends as the {sup} {month} on record. {so_far}{basis}; "
                f"the {side} end of the forecast range would give {fmt(f['edge'], 'T')}, against the "
                f"record of **{rec}**.")
    return f"{this} is on course to be close to the {sup} {month} on record. {so_far}{basis}, against **{rec}**."


# ── Assemble ──────────────────────────────────────────────────────────────────

def sentence(f):
    if f["type"] == "unusual":
        return unusual_sentence(f)
    if f["type"] == "frost":
        return frost_sentence(f)
    if f["type"] == "month_rain":
        return month_rain_sentence(f)
    if f["type"] == "month_temp":
        return month_temp_sentence(f)
    return daily_sentence(f)


def evaluate(forecast, records, now=None):
    """All findings, best first."""
    now = now or datetime.now(timezone.utc)
    findings = _select_daily(_daily_candidates(forecast, records, now)
                             + _named_day_candidates(forecast, records, now))
    # A two-day rain item only if neither day has its own rain item.
    rain_days = {d for f in findings if f.get("kind") == "RR_hi" for d in [f["date"], *f.get("also", [])]}
    findings = [f for f in findings if f.get("kind") != "RR2_hi"
                or not ({f["date"], (_d(f["date"]) + timedelta(days=1)).isoformat()} & rain_days)]
    for ym in _forecast_months(forecast, now):
        for f in (_month_rain(ym, forecast, records, now), _month_temperature(ym, forecast, records, now)):
            if f:
                findings.append(f)
    # "Unusual for the time of year" only where no record item already covers the day.
    covered = {(d, f.get("kind")) for f in findings if f["scope"] in RECORD_SCOPES
               for d in [f["date"], *f.get("also", [])]}
    unusual = _unusual_candidates(forecast, records, now, covered)
    wet = {d for f in unusual if f["kind"] == "RR_hi" for d in [f["date"], *f["also"]]}
    unusual = [f for f in unusual if f["kind"] != "RR2_hi"
               or not ({f["date"], (_d(f["date"]) + timedelta(days=1)).isoformat()} & (wet | rain_days))]
    findings += unusual + _frost_candidates(forecast, records, now)
    findings.sort(key=_order)
    return findings


def _group(f):
    """0 records, 1 unusual for the time of year and frosts, 2 year / season so far."""
    if f["scope"] in SO_FAR_SCOPES:
        return 2
    return 1 if f["scope"] in ("unusual", "frost") else 0


def _order(f):
    return (_group(f), -LEVEL_RANK[f["level"]], -SCOPE_RANK[f["scope"]], KIND_RANK.get(f.get("kind"), 0), f["date"])


def badge(f):
    """(label, tone) for the card."""
    if f["scope"] == "unusual":
        return ("Exceptional for the time of year" if f["level"] == "exceptional"
                else "Unusual for the time of year"), "unusual"
    if f["scope"] == "frost":
        return ("Late frost" if f["season"] == "spring" else "Early frost"), "frost"
    if f["scope"] in SO_FAR_SCOPES:
        return ("Year so far" if f["scope"] == "year" else "Season so far"), "notable"
    if f["scope"] == "named_day" and f["level"] == "near":
        return f"{f['name']} top 3", "near"
    return {"likely": "Record likely", "possible": "Outside chance", "near": "Near record"}[f["level"]], f["level"]


def anomaly_summary(forecast, records, now=None):
    now = now or datetime.now(timezone.utc)
    parts = []
    for field, word in (("Tx", "daytime maxima"), ("Tn", "overnight minima")):
        anomalies = []
        for day in forecast["days"]:
            fc = day.get(field)
            clim = records["climatology"].get(day["date"][5:], {}).get(field)
            if fc and clim is not None and _window_end(day["date"], field) > now and _within_display(day["date"], now):
                anomalies.append(fc["central"] - clim)
        if anomalies:
            parts.append((word, sum(anomalies) / len(anomalies), len(anomalies)))
    if not parts:
        return None

    def describe(a):
        size = abs(a)
        if size < 1:
            return "close to"
        side = "above" if a > 0 else "below"
        return f"around {size:.0f}°C {side}" if size >= 1.5 else f"a little {side}"

    period = records.get("normals_period", "1991–2020")
    days = max(n for _, _, n in parts)
    descs = [describe(a) for _, a, _ in parts]
    if len(parts) == 1:
        body = f"forecast {parts[0][0]} are {descs[0]}"
    elif descs[0] == descs[1]:
        body = f"forecast daytime maxima and overnight minima are both {descs[0]}"
    else:
        body = f"forecast {parts[0][0]} are {descs[0]}, and {parts[1][0]} {descs[1]},"
    return f"Over the next {days} days, {body} the {period} average for the time of year."


def month_records(days, records):
    """Monthly records for the month covering most of the table's days (the
    later month on a tie), e.g. {"month": "January", "items": [{"label": "Highest max",
    "text": "15.3°C (24 January 2024)"}, …]}."""
    counts = {}
    for d in days:
        counts[d["date"][5:7]] = counts.get(d["date"][5:7], 0) + 1
    if not counts:
        return None
    mm = max(counts, key=lambda m: (counts[m], [d["date"][5:7] for d in days].index(m)))
    table = (records.get("monthly") or {}).get(mm) or {}
    items = [{"label": label, "text": record_text(table[kind], split_kind(kind)[0])}
             for kind, label in MONTH_RECORD_LINE if table.get(kind)]
    return {"month": MONTH_NAMES[int(mm) - 1], "items": items} if items else None


def build_outlook(forecast, records, now=None):
    now = now or datetime.now(timezone.utc)
    findings = evaluate(forecast, records, now)
    items = [{"date": f["date"], "level": f["level"], "scope": f["scope"], "type": f["type"],
              "badge": badge(f)[0], "tone": badge(f)[1], "text": sentence(f)} for f in findings[:MAX_ITEMS]]

    future_days = [d for d in forecast["days"]
                   if _window_end(d["date"], "Tx") > now and _within_display(d["date"], now)]
    records_only = [f for f in findings if f["scope"] in RECORD_SCOPES]
    if any(f["level"] == "likely" for f in records_only):
        headline = "Records could fall in the days ahead"
    elif any(f["level"] == "possible" for f in records_only):
        headline = "An outside chance of a record in the days ahead"
    elif any(f["level"] == "near" for f in records_only):
        headline = "Close to records in the days ahead"
    elif any(f["scope"] == "frost" for f in findings):
        headline = ("A late frost is possible in the days ahead" if any(
            f["scope"] == "frost" and f["season"] == "spring" for f in findings)
            else "An early frost is possible in the days ahead")
    elif any(f["scope"] == "unusual" for f in findings):
        headline = "Unusual weather for the time of year in the days ahead"
    else:
        headline = f"No records in sight for the next {len(future_days)} days"

    def brief(x):
        return None if not x else {k: x.get(k) for k in ("central", "low", "high")}

    table = [{
        "date": d["date"], "Tx": brief(d.get("Tx")), "Tn": brief(d.get("Tn")), "RR": brief(d.get("RR")),
        "clim": records["climatology"].get(d["date"][5:]),
    } for d in future_days]

    return {
        "status": "ok",
        "generated_at": now.strftime("%Y-%m-%dT%H:%MZ"),
        "forecast_issued": forecast.get("issued"),
        "observations_to": records.get("last_obs", {}).get("Tx"),
        "normals_period": records.get("normals_period"),
        "headline": headline,
        "summary": anomaly_summary(forecast, records, now),
        "items": items,
        "days": table,
        "month_records": month_records(table, records),
        "attribution": ATTRIBUTION,
        "disclaimer": DISCLAIMER,
    }
