"""Met Office Site-Specific Blended Probabilistic Forecast, mapped onto observatory days.

API (Weather DataHub, EDR / CoverageJSON):
  {BASE}/collections/uk-spot-percentiles/instances/blended/position?coords=POINT(lon lat)
The nearest forecast site to the observatory is 00371608 (≈30 m away, 62 m altitude).
One request returns every parameter we need, as 15 percentiles (5th–95th) for
up to ~15 days. Temperatures are in K, precipitation in m.

Observatory day conventions (Tx and RR checked against the record, e.g. the
37.6 °C of 19 July 2022 is credited to the 19th):
  Tx[D] = maximum over 09 UTC D   → 09 UTC D+1
  RR[D] = rainfall over 09 UTC D  → 09 UTC D+1   ("24h from 09GMT")
  Tn[D] = minimum over 09 UTC D-1 → 09 UTC D     (standard UK convention, assumed)
Mapping from the forecast's 12-hour blocks and 24-hour totals:
  Tx[D] = max of the 12 h maxima ending 21 UTC D and 09 UTC D+1
  Tn[D] = min of the 12 h minima ending 21 UTC D-1 and 09 UTC D
  RR[D] = 24 h total ending 09 UTC D+1
Taking the max (min) of two blocks' percentiles slightly approximates the
percentile of the whole day's maximum (minimum); usually one block dominates.

Licence: Met Office Weather DataHub terms prohibit redistributing the data
outside our application, so nothing here is written to the (public) repo.
"""

import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

BASE_URL = "https://data.hub.api.metoffice.gov.uk/mo-blended-prob-forecast-feature-svc/2.0.0"
COLLECTION = "uk-spot-percentiles"
INSTANCE = "blended"

# Reading University Atmospheric Observatory (Whiteknights campus).
OBSERVATORY_LAT = float(os.environ.get("OBSERVATORY_LAT", "51.4414"))
OBSERVATORY_LON = float(os.environ.get("OBSERVATORY_LON", "-0.9378"))

P_TMAX = "airTemperature1p5mMaximumPt12h"
P_TMIN = "airTemperature1p5mMinimumPt12h"
P_RAIN = "lweThicknessOfPrecipitationAmountSumPt24h"
PARAMETERS = (P_TMAX, P_TMIN, P_RAIN)

# Start of each observatory-day window relative to 00 UTC on day D, in hours
# (each window is 24 h). Used to decide when a day's value is no longer a forecast.
WINDOWS = {"Tx": 9, "RR": 9, "Tn": 9 - 24}

KELVIN = 273.15
PERCENTILES = [5, 10, 15, 20, 25, 30, 40, 50, 60, 70, 75, 80, 85, 90, 95]


# ── Fetch ─────────────────────────────────────────────────────────────────────

def fetch(api_key, lat=OBSERVATORY_LAT, lon=OBSERVATORY_LON, timeout=30):
    query = urllib.parse.urlencode({
        "coords": f"POINT({lon} {lat})",
        "parameter-name": ",".join(PARAMETERS),
    })
    req = urllib.request.Request(
        f"{BASE_URL}/collections/{COLLECTION}/instances/{INSTANCE}/position?{query}",
        headers={"apikey": api_key, "accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


# ── Parse ─────────────────────────────────────────────────────────────────────

def _monotonic(rows):
    return all(all(a <= b + 1e-9 for a, b in zip(r, r[1:])) for r in rows)


def _unpack(coverage, name):
    """{time: [value per percentile]} for one parameter.

    The flattened values array has been observed in time-major order (all
    percentiles for the first time, then the next), despite axisNames listing
    percentiles first. Percentiles must increase, so pick whichever layout
    gives monotonic rows, and refuse data that fits neither.
    """
    axes = coverage["domain"]["axes"]
    times = axes["t"]["values"]
    pcts = [float(p) for p in axes["percentiles"]["values"]]
    values = coverage["ranges"][name]["values"]
    n, p = len(times), len(pcts)
    if len(values) != n * p:
        raise ValueError(f"{name}: expected {n * p} values, got {len(values)}")
    time_major = [[values[j * p + i] for i in range(p)] for j in range(n)]
    if _monotonic(time_major):
        rows = time_major
    else:
        pct_major = [[values[i * n + j] for i in range(p)] for j in range(n)]
        if not _monotonic(pct_major):
            raise ValueError(f"{name}: percentile values are not monotonic in either layout")
        rows = pct_major
    return pcts, dict(zip(times, rows))


def _t(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _summary(pcts, values, dp=1):
    def at(p):
        return round(values[pcts.index(p)], dp) if p in pcts else None
    return {"central": at(50.0), "low": at(10.0), "high": at(90.0),
            "pcts": [round(v, 2) for v in values]}


def observatory_days(response):
    """Map a Blended percentile response onto observatory days.

    Returns {"issued", "location", "percentiles": [5, 10, …, 95], "days": [
        {"date": "YYYY-MM-DD",
         "Tx" / "Tn" / "RR": {"central": p50, "low": p10, "high": p90, "pcts": [...]} | None}
    ]}  — °C and mm. A day is included if any of its values is available.
    """
    coverages = {next(iter(c["ranges"])): c for c in response["coverages"]}
    missing = [p for p in PARAMETERS if p not in coverages]
    if missing:
        raise ValueError(f"Blended response is missing {missing}")

    pcts, tmax = _unpack(coverages[P_TMAX], P_TMAX)
    _, tmin = _unpack(coverages[P_TMIN], P_TMIN)
    _, rain = _unpack(coverages[P_RAIN], P_RAIN)
    if pcts != [float(p) for p in PERCENTILES]:
        raise ValueError(f"Unexpected percentile levels {pcts}")

    times = [datetime.strptime(t, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
             for t in coverages[P_TMAX]["domain"]["axes"]["t"]["values"]]
    first, last = min(times).date(), max(times).date()

    days = []
    d = first - timedelta(days=1)
    while d <= last:
        midnight = datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
        tx_keys = (_t(midnight + timedelta(hours=21)), _t(midnight + timedelta(hours=33)))
        tn_keys = (_t(midnight - timedelta(hours=3)), _t(midnight + timedelta(hours=9)))
        rr_key = _t(midnight + timedelta(hours=33))

        tx = tn = rr = None
        if all(k in tmax for k in tx_keys):
            tx = _summary(pcts, [max(a, b) - KELVIN for a, b in zip(tmax[tx_keys[0]], tmax[tx_keys[1]])])
        if all(k in tmin for k in tn_keys):
            tn = _summary(pcts, [min(a, b) - KELVIN for a, b in zip(tmin[tn_keys[0]], tmin[tn_keys[1]])])
        if rr_key in rain:
            rr = _summary(pcts, [max(0.0, v) * 1000 for v in rain[rr_key]])
        if tx or tn or rr:
            days.append({"date": d.isoformat(), "Tx": tx, "Tn": tn, "RR": rr})
        d += timedelta(days=1)

    axes = coverages[P_TMAX]["domain"]["axes"]
    return {
        "issued": _t(min(times)),
        "location": {"id": axes.get("locationId", {}).get("values", [None])[0],
                     "lon": axes["x"]["values"][0], "lat": axes["y"]["values"][0],
                     "altitude": (axes.get("z") or {}).get("values", [None])[0]},
        "percentiles": pcts,
        "days": days,
    }


# ── Probabilities from percentiles ────────────────────────────────────────────

def chance(summary, threshold, direction):
    """Probability (0–1) that the value is ≥ threshold ("hi") or ≤ threshold ("lo").

    Linear interpolation of the percentile curve. Outside the 5th–95th
    percentiles the answer is reported as 0.04 / 0.96 ("less than 5%",
    "more than 95%") rather than extrapolated.
    """
    values = summary.get("pcts")
    if not values:
        return None
    pcts = PERCENTILES
    if threshold <= values[0]:
        below = 0.04
    elif threshold >= values[-1]:
        below = 0.96
    else:
        below = None
        for (p0, v0), (p1, v1) in zip(zip(pcts, values), zip(pcts[1:], values[1:])):
            if v0 <= threshold <= v1:
                below = (p0 if v1 == v0 else p0 + (p1 - p0) * (threshold - v0) / (v1 - v0)) / 100
                break
    return round(1 - below, 3) if direction == "hi" else round(below, 3)
