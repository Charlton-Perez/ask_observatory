"""Compare a forecast with the observatory record and write a templated narrative.

Every sentence is built from numbers computed here, never free text, so the
front page can't state a figure that isn't in the record or the forecast.

Levels (for a "beat the record" direction; mirrored for "lo" records):
  likely    central forecast equals or beats the record
  possible  only the edge of the forecast range reaches the record
  near      central forecast within NEAR_MARGIN of the record, or would rank
            in the top 3 for that calendar date
Rainfall is capped at "possible": single-point rainfall forecasts are too
uncertain to call a record likely.
"""

from datetime import date, datetime, timedelta, timezone

from .forecast import WINDOWS
from .stats import MONTH_NAMES

NEAR_MARGIN = {"Tx": 1.0, "Tn": 1.0}
MIN_CALENDAR_YEARS = 30          # skip calendar-day records with a short history (e.g. 29 Feb)
MIN_RAIN_NEAR = 5.0              # don't call trivial rain totals "near record"
MAX_ITEMS = 6

ATTRIBUTION = "Forecast data supplied by the Met Office."
DISCLAIMER = ("Outlook produced by the University of Reading from Met Office forecast data and the "
              "observatory record. It is not a Met Office product, and forecasts are not certain.")

LEVEL_RANK = {"likely": 3, "possible": 2, "near": 1}
SCOPE_RANK = {"all_time": 4, "monthly": 3, "calendar": 2, "so_far": 1}

# Wording per record kind: (quantity, superlative, all-time noun phrase)
KIND_TEXT = {
    "Tx_hi": ("maximum", "warmest", "the highest temperature ever recorded at the observatory"),
    "Tx_lo": ("maximum", "coldest", "the lowest daily maximum ever recorded at the observatory"),
    "Tn_hi": ("minimum", "warmest", "the highest overnight minimum ever recorded at the observatory"),
    "Tn_lo": ("minimum", "coldest", "the lowest temperature ever recorded at the observatory"),
    "RR_hi": ("rainfall", "wettest", "the wettest day ever recorded at the observatory"),
}


# ── Formatting helpers ────────────────────────────────────────────────────────

def _d(iso):
    return date.fromisoformat(iso)


def day_label(iso):
    d = _d(iso)
    return f"{d.strftime('%A')} {d.day} {MONTH_NAMES[d.month - 1]}"


def cal_label(iso):
    d = _d(iso)
    return f"{d.day} {MONTH_NAMES[d.month - 1]}"


def fmt(value, field):
    unit = " mm" if field == "RR" else "°C"
    return f"{value:.1f}{unit}"


def record_when(entries, scope):
    """'1977' for calendar-day records, '23 December 1977' otherwise; notes ties."""
    top = entries[0]
    ties = [e for e in entries if e["value"] == top["value"]]

    def one(e):
        d = _d(e["date"])
        return str(d.year) if scope == "calendar" else f"{d.day} {MONTH_NAMES[d.month - 1]} {d.year}"

    if len(ties) == 1:
        return one(top)
    return f"{one(ties[0])}, equalled in {', '.join(one(e) for e in ties[1:])}"


def subject_phrase(kind, scope, day_iso, so_far_label=None):
    _, sup, all_time = KIND_TEXT[kind]
    noun = {"Tx": "day", "Tn": "night", "RR": "day"}[kind[:2]]
    if scope == "all_time":
        return all_time
    if scope == "monthly":
        return f"the {sup} {MONTH_NAMES[_d(day_iso).month - 1]} {noun} on record"
    if scope == "calendar":
        return f"the {sup} {cal_label(day_iso)} {noun} on record"
    return f"the {sup} {noun} {so_far_label}"


# ── Evaluation ────────────────────────────────────────────────────────────────

def _level(kind, fc, record_value, third_value, scope):
    field, direction = kind[:2], kind[3:]
    c = fc.get("central")
    if c is None:
        return None
    edge = fc.get("high") if direction == "hi" else fc.get("low")
    beats = (lambda v: v >= record_value) if direction == "hi" else (lambda v: v <= record_value)

    if beats(c):
        return "possible" if field == "RR" else "likely"
    if edge is not None and beats(edge):
        return "possible"
    if scope == "calendar":
        if field == "RR":
            if c >= MIN_RAIN_NEAR and third_value is not None and c >= third_value:
                return "near"
        else:
            gap = (record_value - c) if direction == "hi" else (c - record_value)
            in_top3 = third_value is not None and (c >= third_value if direction == "hi" else c <= third_value)
            if gap <= NEAR_MARGIN[field] or in_top3:
                return "near"
    return None


def _window_end(day_iso, field):
    d = _d(day_iso)
    start = datetime(d.year, d.month, d.day, tzinfo=timezone.utc) + timedelta(hours=WINDOWS[field])
    return start + timedelta(hours=24)


def _so_far_checks(day_iso, so_far):
    """(kind, record entry, label) for year/season-to-date comparisons that make sense today."""
    d = _d(day_iso)
    checks = []
    if not so_far:
        return checks
    if d.year == so_far["year"] and d.timetuple().tm_yday >= 60:
        if so_far.get("year_max_Tx"):
            checks.append(("Tx_hi", so_far["year_max_Tx"], f"of {d.year} so far"))
        if so_far.get("year_max_Tn"):
            checks.append(("Tn_hi", so_far["year_max_Tn"], f"of {d.year} so far"))
    if d.month in (11, 12, 1, 2, 3) and day_iso >= so_far["season_start"]:
        if so_far.get("season_min_Tn"):
            checks.append(("Tn_lo", so_far["season_min_Tn"], "so far this winter"))
        if so_far.get("season_min_Tx"):
            checks.append(("Tx_lo", so_far["season_min_Tx"], "so far this winter"))
    return checks


def evaluate(forecast, records, now=None):
    """Return a list of findings, best first, at most one per (day, record kind)."""
    now = now or datetime.now(timezone.utc)
    last_obs = records.get("last_obs", {})
    findings = []

    for day in forecast["days"]:
        iso = day["date"]
        month_key, cal_key = iso[5:7], iso[5:]
        cal = records["calendar"].get(cal_key)
        per_kind = {}

        for kind in KIND_TEXT:
            field = kind[:2]
            fc = day.get(field)
            # Skip windows that have already closed or are already in the record.
            if not fc or _window_end(iso, field) <= now or (last_obs.get(field) and iso <= last_obs[field]):
                continue

            scopes = [("all_time", records["all_time"]), ("monthly", records["monthly"].get(month_key))]
            if cal and cal["n"][field] >= MIN_CALENDAR_YEARS:
                scopes.append(("calendar", cal))
            for scope, table in scopes:
                if not table or not table.get(kind):
                    continue
                entries = table[kind]
                third = entries[2]["value"] if len(entries) >= 3 else None
                level = _level(kind, fc, entries[0]["value"], third, scope)
                if level:
                    _keep(per_kind, kind, {
                        "date": iso, "kind": kind, "field": field, "scope": scope, "level": level,
                        "forecast": fc, "record": entries[0], "record_when": record_when(entries, scope),
                        "rank_3_value": third,
                    })

        for kind, entry, label in _so_far_checks(iso, records.get("so_far")):
            field = kind[:2]
            fc = day.get(field)
            if not fc or kind in per_kind or _window_end(iso, field) <= now:
                continue
            c, rv = fc.get("central"), entry["value"]
            if c is not None and ((c > rv) if kind.endswith("hi") else (c < rv)):
                _keep(per_kind, kind, {
                    "date": iso, "kind": kind, "field": field, "scope": "so_far", "level": "likely",
                    "forecast": fc, "record": entry, "record_when": record_when([entry], "monthly"),
                    "so_far_label": label,
                })

        findings.extend(per_kind.values())

    findings = _merge_shared_records(findings)
    findings.sort(key=lambda f: (-LEVEL_RANK[f["level"]], -SCOPE_RANK[f["scope"]], f["date"]))
    return findings


def _merge_shared_records(findings):
    """One finding per monthly / all-time / so-far record, even if several days threaten it.

    The most extreme day at the strongest level is kept; other days at the
    same level are listed in "also". A weaker finding for that record is
    dropped, falling back to that day's calendar-day finding if it has one.
    Calendar-day records differ per date, so they are never merged.
    """
    groups, out = {}, []
    for f in findings:
        if f["scope"] == "calendar":
            out.append(f)
        else:
            groups.setdefault((f["kind"], f["scope"]), []).append(f)
    for (kind, _), group in groups.items():
        sign = 1 if kind.endswith("hi") else -1
        group.sort(key=lambda f: (-LEVEL_RANK[f["level"]], -sign * f["forecast"]["central"]))
        best = dict(group[0])
        same = [f for f in group[1:] if f["level"] == best["level"]]
        best["also"] = sorted(f["date"] for f in same)
        out.append(best)
        out.extend(f["calendar_fallback"] for f in group[1:]
                   if f["level"] != best["level"] and f.get("calendar_fallback"))
    return out


def _score(f):
    return LEVEL_RANK[f["level"]], SCOPE_RANK[f["scope"]]


def _keep(per_kind, kind, finding):
    """Keep the best finding per kind; remember the calendar-day one as a fallback."""
    current = per_kind.get(kind)
    calendar = [f for f in (current, current and current.get("calendar_fallback"), finding)
                if f and f["scope"] == "calendar"]
    best = finding if not current or _score(finding) > _score(current) else current
    best = dict(best)
    best["calendar_fallback"] = calendar[0] if calendar and best["scope"] != "calendar" else None
    per_kind[kind] = best


# ── Narrative ─────────────────────────────────────────────────────────────────

def _join(labels):
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]


def sentence(f):
    text = _core_sentence(f)
    if f.get("also"):
        others = _join([day_label(d) for d in f["also"]])
        verb = "also do so" if f["scope"] == "so_far" else ("also beat it" if f["level"] == "likely" else "also reach it")
        text += f" {others} could {verb}."
    return text


def _core_sentence(f):
    field, kind, scope = f["field"], f["kind"], f["scope"]
    quantity = KIND_TEXT[kind][0]
    when = day_label(f["date"])
    fc = f["forecast"]
    c = fmt(fc["central"], field)
    rec = f"{fmt(f['record']['value'], field)} ({f['record_when']})"
    subject = subject_phrase(kind, scope, f["date"], f.get("so_far_label"))
    edge_key = "high" if kind.endswith("hi") else "low"
    rng = ""
    if fc.get("low") is not None and fc.get("high") is not None:
        rng = f" (range {fmt(fc['low'], field)} to {fmt(fc['high'], field)})"
    rain_note = " Rainfall forecasts for a single point are uncertain." if field == "RR" else ""
    rain_window = " in the 24 hours from 09 UTC" if field == "RR" else ""

    if scope == "so_far":
        return (f"**{when}** could be {subject}, with a forecast {quantity} of **{c}**, "
                f"compared with {rec}.")

    if f["level"] == "likely":
        verb = "equal" if fc["central"] == f["record"]["value"] else "beat"
        return (f"**{when}** could be {subject}: the forecast {quantity} of **{c}**{rng} "
                f"would {verb} the record of **{rec}**.")
    if f["level"] == "possible":
        if field == "RR":
            return (f"**{when}** could be {subject}: about **{c}** is forecast{rain_window}, "
                    f"against the record of **{rec}**.{rain_note}")
        return (f"There is an outside chance **{when}** could be {subject}. The forecast {quantity} is "
                f"**{c}**, but the {'upper' if edge_key == 'high' else 'lower'} end of the forecast range "
                f"({fmt(fc[edge_key], field)}) would reach the record of **{rec}**.")
    # near (calendar-day only)
    gap_close = abs(f["record"]["value"] - fc["central"]) <= NEAR_MARGIN.get(field, 0)
    if gap_close:
        return (f"**{when}**: the forecast {quantity} of **{c}**{rain_window} is close to the "
                f"{cal_label(f['date'])} record of **{rec}**.{rain_note}")
    sup = KIND_TEXT[kind][1]
    noun = "night" if field == "Tn" else "day"
    return (f"**{when}**: the forecast {quantity} of **{c}**{rain_window} would rank among the three "
            f"{sup} {cal_label(f['date'])} {noun}s on record (record **{rec}**).{rain_note}")


def anomaly_summary(forecast, records, now=None):
    now = now or datetime.now(timezone.utc)
    parts = []
    for field, word in (("Tx", "daytime maxima"), ("Tn", "overnight minima")):
        anomalies = []
        for day in forecast["days"]:
            fc = day.get(field)
            clim = records["climatology"].get(day["date"][5:], {}).get(field)
            if fc and clim is not None and _window_end(day["date"], field) > now:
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
        return (f"around {size:.0f}°C {side}" if size >= 1.5 else f"a little {side}")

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


def build_outlook(forecast, records, now=None):
    now = now or datetime.now(timezone.utc)
    findings = evaluate(forecast, records, now)
    items = [{
        "date": f["date"], "level": f["level"], "scope": f["scope"], "kind": f["kind"],
        "text": sentence(f),
        "forecast": f["forecast"], "record": f["record"],
    } for f in findings[:MAX_ITEMS]]

    future_days = [d for d in forecast["days"] if _window_end(d["date"], "Tx") > now]
    n_days = len(future_days)
    likely = sum(1 for f in findings if f["level"] == "likely" and f["scope"] != "so_far")
    possible = sum(1 for f in findings if f["level"] == "possible")
    if likely:
        headline = f"Records could fall in the next {n_days} days"
    elif possible:
        headline = f"An outside chance of a record in the next {n_days} days"
    elif findings:
        headline = f"Close to records in the next {n_days} days"
    else:
        headline = f"No records in sight for the next {n_days} days"

    table = []
    for d in future_days:
        cal = records["calendar"].get(d["date"][5:], {})
        table.append({
            "date": d["date"],
            "Tx": d.get("Tx"), "Tn": d.get("Tn"), "RR": d.get("RR"), "pop": d.get("pop"),
            "record_Tx_hi": (cal.get("Tx_hi") or [None])[0],
            "record_Tn_lo": (cal.get("Tn_lo") or [None])[0],
            "clim": records["climatology"].get(d["date"][5:]),
        })

    return {
        "status": "ok",
        "generated_at": now.strftime("%Y-%m-%dT%H:%MZ"),
        "forecast_issued": forecast.get("issued"),
        "observations_to": records.get("last_obs", {}).get("Tx"),
        "headline": headline,
        "summary": anomaly_summary(forecast, records, now),
        "items": items,
        "days": table,
        "attribution": ATTRIBUTION,
        "disclaimer": DISCLAIMER,
    }
