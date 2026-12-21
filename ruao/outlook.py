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

Levels (mirrored for "lo" records):
  likely    the central forecast equals or beats the record
  possible  only the edge of the forecast range reaches it
  near      within NEAR_MARGIN of a monthly record, or in that month's top 3
Single-day rainfall is never "likely": point rainfall forecasts are too uncertain.
"""

import calendar
from datetime import date, datetime, timedelta, timezone

from .forecast import WINDOWS
from .stats import MONTH_NAMES, season_of

NEAR_MARGIN = {"Tx": 1.0, "Tn": 1.0}
NEAR_MONTH_TEMP = 0.3            # °C from a monthly mean-temperature record
NEAR_MONTH_RAIN_FRACTION = 0.9   # projected month total as a fraction of the record
MIN_KNOWN_FRACTION = 0.6         # share of the month observed or forecast before projecting a mean
MIN_YEAR_DAY = 32                # "of the year so far" only from February
MIN_SEASON_DAYS = 21             # "of the winter so far" only 3 weeks into the season
MAX_ITEMS = 6

ATTRIBUTION = "Forecast data supplied by the Met Office."
DISCLAIMER = ("Outlook produced by the University of Reading from Met Office forecast data and the "
              "observatory record. It is not a Met Office product, and forecasts are not certain.")

LEVEL_RANK = {"likely": 3, "possible": 2, "near": 1}
SCOPE_RANK = {"all_time": 4, "month_total": 3, "monthly": 3, "year": 2, "season": 1}

# Daily record kinds: quantity, superlative, noun, all-time phrase.
KIND_TEXT = {
    "Tx_hi": ("maximum", "warmest", "day", "the highest temperature ever recorded at the observatory"),
    "Tx_lo": ("maximum", "coldest", "day", "the lowest daily maximum ever recorded at the observatory"),
    "Tn_hi": ("minimum", "warmest", "night", "the highest overnight minimum ever recorded at the observatory"),
    "Tn_lo": ("minimum", "coldest", "night", "the lowest temperature ever recorded at the observatory"),
    "RR_hi": ("rainfall", "wettest", "day", "the wettest day ever recorded at the observatory"),
}


# ── Formatting helpers ────────────────────────────────────────────────────────

def _d(iso):
    return date.fromisoformat(iso)


def day_label(iso):
    d = _d(iso)
    return f"{d.strftime('%A')} {d.day} {MONTH_NAMES[d.month - 1]}"


def short_date(iso):
    d = _d(iso)
    return f"{d.day} {MONTH_NAMES[d.month - 1]}"


def month_label(ym):
    return f"{MONTH_NAMES[int(ym[5:7]) - 1]} {ym[:4]}"


def fmt(value, field):
    text = f"{value:.1f} mm" if field == "RR" else f"{value:.1f}°C"
    return text.replace("-", "−")  # typographic minus sign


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

def _daily_level(kind, fc, entries, scope):
    field, direction = kind[:2], kind[3:]
    c = fc.get("central")
    if c is None:
        return None
    record = entries[0]["value"]
    beats = (lambda v: v >= record) if direction == "hi" else (lambda v: v <= record)
    edge = fc.get("high") if direction == "hi" else fc.get("low")

    if beats(c):
        return "possible" if field == "RR" else "likely"
    if edge is not None and beats(edge):
        return "possible"
    if scope == "monthly":
        third = entries[2]["value"] if len(entries) >= 3 else None
        in_top3 = third is not None and (c >= third if direction == "hi" else c <= third)
        if field == "RR":
            return "near" if in_top3 else None
        gap = (record - c) if direction == "hi" else (c - record)
        if gap <= NEAR_MARGIN[field] or in_top3:
            return "near"
    return None


def _year_level(kind, fc, entry):
    c = fc.get("central")
    if c is None:
        return None
    if (c > entry["value"]) if kind.endswith("hi") else (c < entry["value"]):
        return "possible" if kind.startswith("RR") else "likely"
    return None


def _daily_candidates(forecast, records, now):
    last_obs = records.get("last_obs", {})
    ysf = records.get("year_so_far") or {}
    ssf = records.get("season_so_far") or {}
    out = []
    # Most extreme central value on earlier forecast days, per kind: a later day is
    # only "the coldest so far" if it also beats the forecast days before it.
    earlier = {}
    for day in sorted(forecast["days"], key=lambda x: x["date"]):
        iso = day["date"]
        d = _d(iso)
        for kind in KIND_TEXT:
            field = kind[:2]
            fc = day.get(field)
            # Skip windows that have already closed or are already in the record.
            if not fc or _window_end(iso, field) <= now or (last_obs.get(field) and iso <= last_obs[field]):
                continue
            prior = earlier.get(kind)
            c = fc.get("central")
            if c is not None:
                earlier[kind] = c if prior is None else (max(prior, c) if kind.endswith("hi") else min(prior, c))
            beats_prior = c is not None and (prior is None or ((c > prior) if kind.endswith("hi") else (c < prior)))
            for scope, table in (("all_time", records["all_time"]), ("monthly", records["monthly"].get(iso[5:7]))):
                if table and table.get(kind):
                    level = _daily_level(kind, fc, table[kind], scope)
                    if level:
                        out.append({"type": "daily", "date": iso, "kind": kind, "field": field, "scope": scope,
                                    "level": level, "forecast": fc, "entries": table[kind]})
            if not beats_prior:
                continue
            entry = ysf.get(kind)
            if entry and d.year == ysf.get("year") and d.timetuple().tm_yday >= MIN_YEAR_DAY:
                level = _year_level(kind, fc, entry)
                if level:
                    out.append({"type": "daily", "date": iso, "kind": kind, "field": field, "scope": "year",
                                "level": level, "forecast": fc, "entries": [entry]})
            entry = ssf.get(kind)
            _, season_start, season_label = season_of(iso)
            if (entry and season_start == ssf.get("start")
                    and (d - _d(season_start)).days >= MIN_SEASON_DAYS):
                level = _year_level(kind, fc, entry)
                if level:
                    out.append({"type": "daily", "date": iso, "kind": kind, "field": field, "scope": "season",
                                "level": level, "forecast": fc, "entries": [entry],
                                "season_label": season_label})
    return out


def _select_daily(candidates):
    """At most one statement per (day, kind) and one per record.

    Records are handled strongest level first, then most important scope, so a
    "likely" monthly record wins over an "outside chance" of an all-time one.
    For each record, the most extreme day at the strongest level is kept and
    other days at that level are listed in "also". Days not mentioned remain
    available to other records (e.g. the year or season so far).
    """
    covered, out = set(), []
    groups = {}
    for c in candidates:
        groups.setdefault((c["scope"], c["kind"]), []).append(c)

    def order(key):
        return (-max(LEVEL_RANK[c["level"]] for c in groups[key]), -SCOPE_RANK[key[0]])

    for (scope, kind) in sorted(groups, key=order):
        group = [c for c in groups[(scope, kind)] if (c["date"], kind) not in covered]
        if not group:
            continue
        sign = 1 if kind.endswith("hi") else -1
        group.sort(key=lambda c: (-LEVEL_RANK[c["level"]], -sign * c["forecast"]["central"]))
        best = dict(group[0])
        best["also"] = sorted(c["date"] for c in group[1:] if c["level"] == best["level"])
        for iso in [best["date"], *best["also"]]:
            covered.add((iso, kind))
        out.append(best)
    return out


def daily_sentence(f):
    kind, field, scope = f["kind"], f["field"], f["scope"]
    quantity, sup, noun, all_time = KIND_TEXT[kind]
    when = day_label(f["date"])
    fc = f["forecast"]
    c = fmt(fc["central"], field)
    rec = record_text(f["entries"], field)
    month = MONTH_NAMES[_d(f["date"]).month - 1]
    rng = ""
    if fc.get("low") is not None and fc.get("high") is not None:
        rng = f" (range {fmt(fc['low'], field)} to {fmt(fc['high'], field)})"
    rain = field == "RR"
    rain_window = " in the 24 hours from 09 UTC" if rain else ""
    rain_note = " Rainfall forecasts for a single point are uncertain." if rain else ""

    if scope == "all_time":
        subject = all_time
    elif scope == "monthly":
        subject = f"the {sup} {month} {noun} on record"
    elif scope == "season":
        subject = f"the {sup} {noun} of the {season_of(f['date'])[0]} so far"
    else:
        subject = f"the {sup} {noun} of {_d(f['date']).year} so far"

    if scope in ("year", "season"):
        text = (f"**{when}** could be {subject}: a forecast {quantity} of **{c}**{rain_window}, "
                f"compared with {rec}.{rain_note}")
    elif f["level"] == "likely":
        verb = "equal" if fc["central"] == f["entries"][0]["value"] else "beat"
        text = (f"**{when}** could be {subject}: the forecast {quantity} of **{c}**{rng} "
                f"would {verb} the record of **{rec}**.")
    elif f["level"] == "possible" and rain:
        text = (f"**{when}** could be {subject}: about **{c}** is forecast{rain_window}, "
                f"against the record of **{rec}**.{rain_note}")
    elif f["level"] == "possible":
        edge = "high" if kind.endswith("hi") else "low"
        text = (f"There is an outside chance **{when}** could be {subject}. The forecast {quantity} is "
                f"**{c}**, but the {'upper' if edge == 'high' else 'lower'} end of the forecast range "
                f"({fmt(fc[edge], field)}) would reach the record of **{rec}**.")
    else:  # near, monthly only
        gap = abs(f["entries"][0]["value"] - fc["central"])
        if not rain and gap <= NEAR_MARGIN[field]:
            text = (f"**{when}**: the forecast {quantity} of **{c}** is close to the {month} record "
                    f"of **{rec}**.")
        else:
            text = (f"**{when}**: the forecast {quantity} of **{c}**{rain_window} would rank among the "
                    f"three {sup} {month} {noun}s on record (record **{rec}**).{rain_note}")

    if f.get("also"):
        verb = ("also do so" if scope in ("year", "season")
                else "also beat it" if f["level"] == "likely" else "also reach it")
        text += f" {_join([day_label(d) for d in f['also']])} could {verb}."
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

    total, by_day, passed_on, forecast_sum = observed, [], None, 0.0
    record = table[0]["value"]
    for day in forecast["days"]:
        iso = day["date"]
        if iso[:7] != ym or not day.get("RR") or (last_rr and iso <= last_rr) or _window_end(iso, "RR") <= now:
            continue
        forecast_sum += day["RR"]["central"]
        total += day["RR"]["central"]
        by_day.append(iso)
        if passed_on is None and total >= record:
            passed_on = iso
    if not by_day:
        return None

    if observed >= record:
        level = "likely"
    elif total >= record:
        # Count it likely only if half the forecast rain would still be enough.
        level = "likely" if observed + 0.5 * forecast_sum >= record else "possible"
    elif total >= NEAR_MONTH_RAIN_FRACTION * record:
        level = "near"
    else:
        return None

    first_fc = _d(by_day[0])
    gap_from = _d(last_rr) + timedelta(days=1) if last_rr else None
    gap_days = (first_fc - gap_from).days if gap_from and gap_from < first_fc else 0
    return {"type": "month_rain", "date": by_day[0], "month": ym, "scope": "month_total", "level": level,
            "observed": round(observed, 1), "observed_to": observed_to, "forecast_sum": round(forecast_sum, 1),
            "total": round(total, 1), "passed_on": passed_on, "forecast_to": by_day[-1],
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
    by = f" by **{day_label(f['passed_on'])}**" if f["passed_on"] else ""
    caveat = " This depends on the forecast rain, which is uncertain." if f["level"] == "possible" else ""
    return (f"{this} could become the wettest {month} on record{by}: {observed}, {forecast}, "
            f"against the record of **{rec}**.{caveat}{gap}")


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
    if f["type"] == "month_rain":
        return month_rain_sentence(f)
    if f["type"] == "month_temp":
        return month_temp_sentence(f)
    return daily_sentence(f)


def evaluate(forecast, records, now=None):
    """All findings, best first."""
    now = now or datetime.now(timezone.utc)
    findings = _select_daily(_daily_candidates(forecast, records, now))
    for ym in _forecast_months(forecast, now):
        for f in (_month_rain(ym, forecast, records, now), _month_temperature(ym, forecast, records, now)):
            if f:
                findings.append(f)
    # Records first (by level, then scope), then year / season so far.
    findings.sort(key=lambda f: (f["scope"] in ("year", "season"), -LEVEL_RANK[f["level"]],
                                 -SCOPE_RANK[f["scope"]], f["date"]))
    return findings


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


def build_outlook(forecast, records, now=None):
    now = now or datetime.now(timezone.utc)
    findings = evaluate(forecast, records, now)
    items = [{"date": f["date"], "level": f["level"], "scope": f["scope"], "type": f["type"],
              "text": sentence(f)} for f in findings[:MAX_ITEMS]]

    future_days = [d for d in forecast["days"] if _window_end(d["date"], "Tx") > now]
    n_days = len(future_days)
    records_only = [f for f in findings if f["scope"] not in ("year", "season")]
    likely = sum(1 for f in records_only if f["level"] == "likely")
    possible = sum(1 for f in records_only if f["level"] == "possible")
    near = sum(1 for f in findings if f["level"] == "near")
    if likely:
        headline = f"Records could fall in the next {n_days} days"
    elif possible:
        headline = f"An outside chance of a record in the next {n_days} days"
    elif near:
        headline = f"Close to records in the next {n_days} days"
    else:
        headline = f"No records in sight for the next {n_days} days"

    table = [{
        "date": d["date"], "Tx": d.get("Tx"), "Tn": d.get("Tn"), "RR": d.get("RR"), "pop": d.get("pop"),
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
        "attribution": ATTRIBUTION,
        "disclaimer": DISCLAIMER,
    }
