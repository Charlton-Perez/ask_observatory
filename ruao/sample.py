"""Synthetic Global Spot-shaped forecasts for tests and local development.

The structure follows the Met Office Global Spot GeoJSON responses (a
FeatureCollection whose single feature has properties.timeSeries). The values
are invented. Never show them to users as a real forecast.
"""

import math
from datetime import datetime, timedelta, timezone


def _t(dt):
    return dt.strftime("%Y-%m-%dT%H:%MZ")


def _wrap(series, run):
    return {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [-0.9378, 51.4414, 66.0]},
            "properties": {
                "location": {"name": "SAMPLE DATA – Reading"},
                "requestPointDistance": 0.0,
                "modelRunDate": _t(run),
                "timeSeries": series,
            },
        }],
    }


def synthetic_products(run=None, temp_fn=None, rain_fn=None, days=7, spread=2.0):
    """Build hourly (48 h), three-hourly and daily products from temperature/rain functions.

    temp_fn(dt) → °C at instant dt; rain_fn(dt) → mm/h at dt.
    Defaults: a mild December-like diurnal cycle with no rain.
    """
    run = run or datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    temp_fn = temp_fn or (lambda dt: 7.0 + 3.0 * math.sin((dt.hour - 9) / 24 * 2 * math.pi))
    rain_fn = rain_fn or (lambda dt: 0.0)

    def interval(end, hours):
        # Temperatures sampled over (end - hours, end]; rain at 15-min midpoints.
        temps = [temp_fn(end - timedelta(minutes=m)) for m in range(0, hours * 60, 15)]
        rain = [rain_fn(end - timedelta(minutes=m + 7.5)) for m in range(0, hours * 60, 15)]
        return {
            "time": _t(end),
            "screenTemperature": round(temp_fn(end), 2),
            "maxScreenAirTemp": round(max(temps), 2),
            "minScreenAirTemp": round(min(temps), 2),
            "totalPrecipAmount": round(sum(rain) / 4, 2),
        }

    hourly = [interval(run + timedelta(hours=h), 1) for h in range(0, 49)]
    first3 = run.replace(hour=(run.hour // 3) * 3)
    three = [interval(first3 + timedelta(hours=3 * i), 3) for i in range(0, days * 8 + 1)]

    daily = []
    start = run.replace(hour=0)
    for i in range(-1, days + 1):  # include the day before the run, as the live product may
        d0 = start + timedelta(days=i)
        day_pts = [d0 + timedelta(hours=h) for h in range(6, 19)]
        night_pts = [d0 + timedelta(hours=h) for h in range(18, 31)]
        dmax = max(temp_fn(p) for p in day_pts)
        nmin = min(temp_fn(p) for p in night_pts)
        daily.append({
            "time": _t(d0),
            "dayMaxScreenTemperature": round(dmax, 2),
            "dayUpperBoundMaxTemp": round(dmax + spread, 2),
            "dayLowerBoundMaxTemp": round(dmax - spread, 2),
            "nightMinScreenTemperature": round(nmin, 2),
            "nightUpperBoundMinTemp": round(nmin + spread, 2),
            "nightLowerBoundMinTemp": round(nmin - spread, 2),
            "dayProbabilityOfPrecipitation": 10,
        })

    return {"hourly": _wrap(hourly, run), "three-hourly": _wrap(three, run), "daily": _wrap(daily, run)}
