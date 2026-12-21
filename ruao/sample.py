"""Synthetic Blended Probabilistic responses for tests and local development.

The structure follows the Weather DataHub uk-spot-percentiles /position
response: a CoverageJSON CoverageCollection with one PointSeries coverage per
parameter, a "percentiles" axis, temperatures in K and precipitation in m, and
values flattened time-major (as observed from the live API). The numbers are
invented. Never show them to users as a real forecast.
"""

import math
from datetime import datetime, timedelta, timezone

from .forecast import P_GUST, P_PMSL, P_RAIN, P_RAIN48, P_SUN, P_TMAX, P_TMIN, PERCENTILES

# Standard-normal quantiles for the percentile levels.
Z = {5: -1.645, 10: -1.282, 15: -1.036, 20: -0.842, 25: -0.674, 30: -0.524, 40: -0.253, 50: 0.0,
     60: 0.253, 70: 0.524, 75: 0.674, 80: 0.842, 85: 1.036, 90: 1.282, 95: 1.645}


def _t(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _coverage(name, times, rows, period_hours, unit):
    return {
        "type": "Coverage",
        "domain": {"type": "Domain", "axes": {
            "t": {"values": [_t(t) for t in times],
                  "bounds": [_t(x) for t in times for x in (t - timedelta(hours=period_hours), t)]},
            "percentiles": {"values": [str(p) for p in PERCENTILES]},
            "locationId": {"values": ["00371608"]},
            "x": {"values": [-0.9381]}, "y": {"values": [51.4413]}, "z": {"values": [62.0]},
        }},
        "parameters": {name: {"type": "Parameter", "unit": {"symbol": unit}}},
        "ranges": {name: {"type": "NdArray", "dataType": "float", "axisNames": ["percentiles", "t"],
                          "shape": [len(PERCENTILES), len(times)],
                          "values": [v for row in rows for v in row]}},  # time-major
    }


def synthetic_blended(run=None, temp_fn=None, rain_fn=None, days=7, spread=1.5, layout="time-major",
                      sun_fn=None, gust_fn=None, pmsl_fn=None, extras=True):
    """temp_fn(dt) → °C at instant dt; rain_fn(dt) → mm/h at dt (the median).
    sun_fn(day) → hours and gust_fn(day) → m/s for the 00–24 UTC day; pmsl_fn(dt) → hPa.

    Temperature percentiles are median ± spread × normal quantile; rain
    percentiles scale the median from 0 (5th) to 2.5× (95th). Set extras=False
    to omit sunshine, gust and pressure (they are optional in the parser).
    """
    run = run or datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    temp_fn = temp_fn or (lambda dt: 7.0 + 3.0 * math.sin((dt.hour - 9) / 24 * 2 * math.pi))
    rain_fn = rain_fn or (lambda dt: 0.0)
    end = run + timedelta(days=days + 1)

    def block(t_end, hours, reducer):
        return reducer(temp_fn(t_end - timedelta(minutes=m)) for m in range(0, hours * 60, 15))

    t3 = [run.replace(hour=(run.hour // 3) * 3) + timedelta(hours=3 * i) for i in range(1, (days + 1) * 8)]
    t3 = [t for t in t3 if t <= end]
    tmax = [[block(t, 12, max) + spread * Z[p] + 273.15 for p in PERCENTILES] for t in t3]
    tmin = [[block(t, 12, min) + spread * Z[p] + 273.15 for p in PERCENTILES] for t in t3]

    t1 = [run + timedelta(hours=i) for i in range(1, (days + 1) * 24) if run + timedelta(hours=i) <= end]

    def rain_pcts(hours, t):
        median_mm = sum(rain_fn(t - timedelta(minutes=m + 7.5)) for m in range(0, hours * 60, 15)) / 4
        return [median_mm * (0 if p <= 10 else (p - 10) / 40 if p <= 50 else 1 + 1.5 * (p - 50) / 45) / 1000
                for p in PERCENTILES]

    rain_rows = [rain_pcts(24, t) for t in t1]

    coverages = [_coverage(P_TMAX, t3, tmax, 12, "K"), _coverage(P_TMIN, t3, tmin, 12, "K"),
                 _coverage(P_RAIN, t1, rain_rows, 24, "m")]
    if extras:
        sun_fn = sun_fn or (lambda d: 2.0)
        gust_fn = gust_fn or (lambda d: 10.0)
        pmsl_fn = pmsl_fn or (lambda dt: 1015.0)
        t24 = [t for t in t1 if t.hour == 0]
        sun = [[max(0.0, sun_fn(t - timedelta(days=1)) + 0.5 * Z[p]) * 3600 for p in PERCENTILES] for t in t24]
        gust = [[gust_fn(t - timedelta(days=1)) + 2.0 * Z[p] for p in PERCENTILES] for t in t24]
        pmsl = [[(pmsl_fn(t) + 3.0 * Z[p]) * 100 for p in PERCENTILES] for t in t1]
        coverages += [_coverage(P_SUN, t24, sun, 24, "s"), _coverage(P_GUST, t24, gust, 24, "m s-1"),
                      _coverage(P_PMSL, t1, pmsl, 0, "Pa"),
                      _coverage(P_RAIN48, t1, [rain_pcts(48, t) for t in t1], 48, "m")]
    if layout == "percentile-major":
        for c in coverages:
            r = next(iter(c["ranges"].values()))
            n, p = len(c["domain"]["axes"]["t"]["values"]), len(PERCENTILES)
            v = r["values"]
            r["values"] = [v[j * p + i] for i in range(p) for j in range(n)]
    return {"type": "CoverageCollection", "domainType": "PointSeries", "coverages": coverages}
