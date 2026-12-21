"""Met Office Weather DataHub Global Spot forecasts, mapped onto observatory days.

Observatory day conventions (checked against the record, e.g. the 37.6 °C of
19 July 2022 is credited to the 19th):
  Tx[D] = maximum over 09 UTC D  → 09 UTC D+1
  RR[D] = rainfall over 09 UTC D  → 09 UTC D+1   ("24h from 09GMT")
  Tn[D] = minimum over 09 UTC D-1 → 09 UTC D      (standard UK convention, assumed)
These live in WINDOWS below so they can be changed in one place.

Global Spot products (https://data.hub.api.metoffice.gov.uk/sitespecific/v0/point/...):
  hourly        ~48 h of hourly values (maxScreenAirTemp / minScreenAirTemp /
                totalPrecipAmount refer to the hour ending at "time")
  three-hourly  ~7 days, values for the 3 h ending at "time"
  daily         ~7 days of day maxima / night minima with upper/lower bounds
Hourly data is preferred where available, filled out with three-hourly data.

Licence: Met Office Weather DataHub terms prohibit redistributing the data
outside our application, so nothing here is written to the (public) repo.
"""

import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

BASE_URL = "https://data.hub.api.metoffice.gov.uk/sitespecific/v0/point/"

# Reading University Atmospheric Observatory (Whiteknights campus).
OBSERVATORY_LAT = float(os.environ.get("OBSERVATORY_LAT", "51.4414"))
OBSERVATORY_LON = float(os.environ.get("OBSERVATORY_LON", "-0.9378"))

# (offset of window start from 00 UTC on day D, in hours) → window is 24 h long.
WINDOWS = {"Tx": 9, "RR": 9, "Tn": 9 - 24}

# Which daily-product entry carries the night minimum for observatory Tn[D].
# Global Spot "night" is assumed to be the night FOLLOWING the entry's date, so
# Tn[D] (night D-1 → D) comes from the entry dated D-1. Verify against live data.
TN_DAILY_ENTRY_OFFSET_DAYS = -1


# ── Fetch ─────────────────────────────────────────────────────────────────────

def fetch(timesteps, api_key, lat=OBSERVATORY_LAT, lon=OBSERVATORY_LON, timeout=20):
    """Fetch one Global Spot product ("hourly" | "three-hourly" | "daily")."""
    query = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon,
        "excludeParameterMetadata": "true", "includeLocationName": "true",
    })
    req = urllib.request.Request(
        f"{BASE_URL}{timesteps}?{query}",
        headers={"apikey": api_key, "accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def fetch_all(api_key):
    return {ts: fetch(ts, api_key) for ts in ("hourly", "three-hourly", "daily")}


# ── Parse ─────────────────────────────────────────────────────────────────────

def _parse_time(s):
    # Met Office times look like "2026-12-21T10:00Z".
    return datetime.strptime(s.replace("Z", ""), "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)


def _properties(product):
    return product["features"][0]["properties"]


def _intervals(product, hours):
    """[(start, end, Tmax, Tmin, precip)] for each time step of an hourly/3-hourly product."""
    out = []
    for step in _properties(product).get("timeSeries", []):
        end = _parse_time(step["time"])
        tmax = step.get("maxScreenAirTemp", step.get("screenTemperature"))
        tmin = step.get("minScreenAirTemp", step.get("screenTemperature"))
        out.append((end - timedelta(hours=hours), end, tmax, tmin, step.get("totalPrecipAmount")))
    return out


def _merge(hourly, three_hourly):
    """Hourly intervals, plus three-hourly ones that don't overlap any hourly interval."""
    merged = list(hourly)
    if hourly:
        h_start, h_end = min(i[0] for i in hourly), max(i[1] for i in hourly)
        merged += [i for i in three_hourly if i[1] <= h_start or i[0] >= h_end]
    else:
        merged += three_hourly
    return sorted(merged, key=lambda i: i[0])


def _window_value(intervals, start, end, index, reducer):
    """Reduce one field over intervals lying inside [start, end]; None unless fully covered."""
    inside = [i for i in intervals if i[0] >= start and i[1] <= end]
    covered = sum((i[1] - i[0]).total_seconds() for i in inside)
    values = [i[index] for i in inside]
    if covered < (end - start).total_seconds() or any(v is None for v in values):
        return None
    return reducer(values)


def _daily_by_date(product):
    out = {}
    for step in _properties(product).get("timeSeries", []):
        out[_parse_time(step["time"]).date().isoformat()] = step
    return out


def _round(v, dp=1):
    return None if v is None else round(v, dp)


def observatory_days(products):
    """Map raw Global Spot products to observatory days.

    Returns {"issued": iso str|None, "location": str|None, "days": [
        {"date": "YYYY-MM-DD",
         "Tx": {"central", "low", "high", "source"} | None,
         "Tn": {...} | None,
         "RR": {"central", "source"} | None,
         "pop": % chance of precipitation (daytime) | None}
    ]}
    Only days whose 09-09 windows are fully covered get hourly/3-hourly values;
    otherwise the daily product's day max / night min are used (source "daily").
    """
    hourly = _intervals(products["hourly"], 1) if products.get("hourly") else []
    three = _intervals(products["three-hourly"], 3) if products.get("three-hourly") else []
    intervals = _merge(hourly, three)
    daily = _daily_by_date(products["daily"]) if products.get("daily") else {}

    candidate_dates = sorted({i[1].date() for i in intervals} | {datetime.fromisoformat(d).date() for d in daily})
    days = []
    for d in candidate_dates:
        midnight = datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
        win = {k: (midnight + timedelta(hours=h), midnight + timedelta(hours=h + 24)) for k, h in WINDOWS.items()}

        tx = _window_value(intervals, *win["Tx"], 2, max)
        tn = _window_value(intervals, *win["Tn"], 3, min)
        rr = _window_value(intervals, *win["RR"], 4, sum)

        day_entry = daily.get(d.isoformat(), {})
        night_entry = daily.get((d + timedelta(days=TN_DAILY_ENTRY_OFFSET_DAYS)).isoformat(), {})

        tx_out = _with_bounds(tx, day_entry.get("dayMaxScreenTemperature"),
                              day_entry.get("dayLowerBoundMaxTemp"), day_entry.get("dayUpperBoundMaxTemp"))
        tn_out = _with_bounds(tn, night_entry.get("nightMinScreenTemperature"),
                              night_entry.get("nightLowerBoundMinTemp"), night_entry.get("nightUpperBoundMinTemp"))
        rr_out = {"central": _round(rr), "source": "timeseries"} if rr is not None else None

        if tx_out or tn_out or rr_out:
            days.append({
                "date": d.isoformat(),
                "Tx": tx_out, "Tn": tn_out, "RR": rr_out,
                "pop": day_entry.get("dayProbabilityOfPrecipitation"),
            })

    props = _properties(products["daily"] if products.get("daily") else products["hourly"])
    return {
        "issued": props.get("modelRunDate"),
        "location": (props.get("location") or {}).get("name"),
        "days": days,
    }


def _with_bounds(series_value, daily_central, daily_low, daily_high):
    """Central value from the time series when available, else the daily product.

    The daily product's spread (bound minus its own central value) is carried
    over onto the time-series central value, so the range stays centred on the
    09-09 window value.
    """
    if series_value is not None:
        central, source = series_value, "timeseries"
    elif daily_central is not None:
        central, source = daily_central, "daily"
    else:
        return None
    low = high = None
    if daily_central is not None:
        if daily_low is not None:
            low = central - (daily_central - daily_low)
        if daily_high is not None:
            high = central + (daily_high - daily_central)
    return {"central": _round(central), "low": _round(low), "high": _round(high), "source": source}
