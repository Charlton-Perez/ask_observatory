"""Run with:  python -m unittest discover tests"""

import unittest
from datetime import date as _date, datetime, timedelta, timezone

from ruao import forecast as fcmod
from ruao.forecast import PERCENTILES, chance
from ruao.outlook import build_outlook, evaluate, sentence
from ruao.sample import Z, synthetic_blended

RUN = datetime(2026, 12, 21, 6, tzinfo=timezone.utc)
NOW = RUN


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


def rec(value, date):
    return {"value": value, "date": date}


def clim_all(tx=8.0, tn=2.0, rr=2.0):
    return {(_date(2000, 1, 1) + timedelta(days=i)).strftime("%m-%d"): {"Tx": tx, "Tn": tn, "RR": rr}
            for i in range(366)}


def make_records(**overrides):
    """Minimal records: December monthly and all-time daily records, December totals."""
    records = {
        "last_obs": {"Tx": "2026-12-17", "Tn": "2026-12-18", "RR": "2026-12-17"},
        "normals_period": "1991–2020",
        "all_time": {
            "Tx_hi": [rec(37.6, "2022-07-19")], "Tx_lo": [rec(-6.8, "1987-01-12")],
            "Tn_hi": [rec(21.3, "2026-06-26")], "Tn_lo": [rec(-14.5, "1982-01-14")],
            "RR_hi": [rec(76.3, "1992-09-22")],
        },
        "monthly": {"12": {
            "Tx_hi": [rec(15.8, "1985-12-02"), rec(15.5, "2015-12-17"), rec(15.5, "2015-12-19")],
            "Tx_lo": [rec(-5.0, "1908-12-29"), rec(-3.1, "1908-12-28"), rec(-2.8, "1938-12-20")],
            "Tn_hi": [rec(12.8, "2015-12-27"), rec(12.4, "1985-12-03"), rec(12.0, "1986-12-05")],
            "Tn_lo": [rec(-13.4, "1981-12-13"), rec(-12.8, "1908-12-30"), rec(-11.9, "1908-12-31")],
            "RR_hi": [rec(43.2, "1954-12-08"), rec(35.8, "1989-12-20"), rec(33.5, "1919-12-01")],
            "Tbar_hi": [rec(13.6, "2015-12-17"), rec(13.0, "2015-12-19"), rec(12.9, "1985-12-02")],
            "Tbar_lo": [rec(-5.3, "1908-12-29"), rec(-4.0, "1981-12-12"), rec(-3.9, "2010-12-20")],
            "Tdiur_hi": [rec(18.2, "1981-12-13"), rec(15.0, "1908-12-30"), rec(14.5, "1938-12-20")],
            "Tdiur_lo": [rec(0.0, "1995-12-23"), rec(0.1, "1920-12-01"), rec(0.2, "1960-12-01")],
            "skz_hi": [rec(7.4, "2019-12-02"), rec(7.3, "2022-12-08"), rec(7.2, "2017-12-28")],
            "ggx_ms_hi": [rec(29.9, "2013-12-24"), rec(25.0, "2015-12-26"), rec(24.0, "2011-12-08")],
            "Pmsl_hi": [rec(1045.2, "2006-12-22"), rec(1044.0, "1926-12-10"), rec(1043.5, "1991-12-28")],
            "Pmsl_lo": [rec(966.0, "1954-12-09"), rec(968.0, "1929-12-22"), rec(969.0, "1912-12-05")],
        },
            "01": {"Tx_hi": [rec(15.3, "2024-01-24")], "Tx_lo": [rec(-6.8, "1987-01-12")],
                   "Tn_hi": [rec(12.0, "2003-01-01")], "Tn_lo": [rec(-14.5, "1982-01-14")],
                   "RR_hi": [rec(40.0, "1925-01-03")]},
        },
        "first_date": "1908-01-01",
        "field_start": {"Tx": "1908-01-01", "Tn": "1908-01-01", "RR": "1908-01-01", "Tbar": "1908-01-01",
                        "Tdiur": "1908-01-01", "skz": "2009-01-01", "ggx_ms": "2007-01-01", "Pmsl": "1908-01-01"},
        "monthly_totals": {"12": {
            "RR_total_hi": [rec(165.4, "1934-12"), rec(151.2, "1914-12"), rec(150.7, "1989-12")],
            "Tmean_hi": [rec(10.83, "2015-12"), rec(8.51, "1934-12"), rec(8.03, "1974-12")],
            "Tmean_lo": [rec(0.7, "2010-12"), rec(0.8, "1981-12"), rec(1.55, "1933-12")],
        }},
        "month_to_date": {"month": "2026-12",
                          "RR": {"sum": 38.0, "days": 17, "to": "2026-12-17"},
                          "Tmean": {"sum": 85.0, "days": 17, "to": "2026-12-17"}},  # mean 5.0
        "climatology": clim_all(),
        "year_so_far": {"year": 2026,
                        "Tx_hi": rec(36.7, "2026-08-13"), "Tx_lo": rec(2.5, "2026-01-05"),
                        "Tn_hi": rec(21.3, "2026-06-26"), "Tn_lo": rec(-5.5, "2026-01-06"),
                        "RR_hi": rec(22.2, "2026-01-08")},
    }
    records.update(overrides)
    return records


def temp_summary(v, spread):
    """Percentiles with the 10th–90th range = v ± spread (normal distribution)."""
    sigma = spread / 1.282
    pcts = [v + sigma * Z[p] for p in PERCENTILES]
    return {"central": v, "low": v - spread, "high": v + spread, "pcts": pcts}


def rain_summary(v):
    pcts = [v * (0 if p <= 10 else (p - 10) / 40 if p <= 50 else 1 + 1.5 * (p - 50) / 45) for p in PERCENTILES]
    return {"central": v, "low": pcts[1], "high": pcts[-2], "pcts": pcts}


def day(date, tx=None, tn=None, rr=None, spread=2.0, **others):
    """others: Tbar, Tdiur, skz, ggx_ms, Pmsl as (median, spread) or a median."""
    out = {"date": date,
           "Tx": None if tx is None else temp_summary(tx, spread),
           "Tn": None if tn is None else temp_summary(tn, spread),
           "RR": None if rr is None else rain_summary(rr)}
    for field, v in others.items():
        median, sp = v if isinstance(v, tuple) else (v, spread)
        out[field] = temp_summary(median, sp)
    return out


class BlendedParsingTests(unittest.TestCase):
    def days(self, **kw):
        return {d["date"]: d for d in fcmod.observatory_days(synthetic_blended(RUN, days=5, **kw))["days"]}

    def test_units_converted(self):
        d = self.days(temp_fn=lambda dt: 10.0, spread=1.0)["2026-12-22"]
        self.assertAlmostEqual(d["Tx"]["central"], 10.0, places=1)
        self.assertAlmostEqual(d["Tx"]["high"] - d["Tx"]["central"], 1.282, places=1)

    def test_tx_window_is_0900_to_0900(self):
        # Spike at 09 UTC on the 23rd ends the 21→09 block: belongs to Tx[22], not Tx[23].
        days = self.days(temp_fn=lambda dt: 20.0 if dt == utc(2026, 12, 23, 9) else 5.0)
        self.assertAlmostEqual(days["2026-12-22"]["Tx"]["central"], 20.0, places=1)
        self.assertAlmostEqual(days["2026-12-23"]["Tx"]["central"], 5.0, places=1)

    def test_tn_window_is_previous_0900_to_0900(self):
        days = self.days(temp_fn=lambda dt: -5.0 if dt == utc(2026, 12, 23, 3) else 5.0)
        self.assertAlmostEqual(days["2026-12-23"]["Tn"]["central"], -5.0, places=1)
        self.assertAlmostEqual(days["2026-12-22"]["Tn"]["central"], 5.0, places=1)

    def test_rain_is_24h_ending_0900_next_day(self):
        days = self.days(rain_fn=lambda dt: 1.0 if utc(2026, 12, 25, 9) <= dt < utc(2026, 12, 26, 9) else 0.0)
        self.assertAlmostEqual(days["2026-12-25"]["RR"]["central"], 24.0, places=1)
        self.assertAlmostEqual(days["2026-12-24"]["RR"]["central"], 0.0, places=1)

    def test_either_array_layout_gives_the_same_result(self):
        a = fcmod.observatory_days(synthetic_blended(RUN, days=3))
        b = fcmod.observatory_days(synthetic_blended(RUN, days=3, layout="percentile-major"))
        self.assertEqual(a["days"], b["days"])

    def test_non_monotonic_percentiles_rejected(self):
        resp = synthetic_blended(RUN, days=2)
        values = next(iter(resp["coverages"][0]["ranges"].values()))["values"]
        values[3], values[4] = values[4] + 5, values[3]
        values[len(values) // 2] += 50
        with self.assertRaises(ValueError):
            fcmod.observatory_days(resp)

    def test_extra_variables(self):
        days = self.days(temp_fn=lambda dt: 10.0 if dt.hour >= 12 else 4.0, spread=0.5,
                         sun_fn=lambda d: 5.0 if d.day == 23 else 1.0,
                         gust_fn=lambda d: 20.0 if d.day == 23 else 8.0,
                         pmsl_fn=lambda dt: 980.0 if dt == utc(2026, 12, 23, 9) else 1010.0)
        d = days["2026-12-23"]
        self.assertAlmostEqual(d["skz"]["central"], 5.0, places=1)      # 00–24 UTC on the 23rd
        self.assertAlmostEqual(d["ggx_ms"]["central"], 20.0, places=1)
        self.assertAlmostEqual(d["Pmsl"]["central"], 980.0, places=1)   # 09 UTC reading
        self.assertAlmostEqual(days["2026-12-22"]["Pmsl"]["central"], 1010.0, places=1)
        self.assertAlmostEqual(d["Tbar"]["central"], (d["Tx"]["central"] + d["Tn"]["central"]) / 2, places=1)
        self.assertAlmostEqual(d["Tdiur"]["central"], d["Tx"]["central"] - d["Tn"]["central"], places=1)
        for f in ("Tbar", "Tdiur", "skz", "ggx_ms", "Pmsl"):
            self.assertEqual(d[f]["pcts"], sorted(d[f]["pcts"]), f)

    def test_extra_variables_optional(self):
        d = self.days(extras=False)["2026-12-23"]
        self.assertIsNotNone(d["Tx"])
        self.assertIsNone(d["skz"])
        self.assertIsNone(d["Pmsl"])

    def test_location_reported(self):
        out = fcmod.observatory_days(synthetic_blended(RUN, days=2))
        self.assertEqual(out["location"]["id"], "00371608")


class ChanceTests(unittest.TestCase):
    def test_median_is_even_chance(self):
        self.assertAlmostEqual(chance(temp_summary(10.0, 2.0), 10.0, "hi"), 0.5, places=2)

    def test_tails_are_capped(self):
        s = temp_summary(10.0, 1.0)
        self.assertEqual(chance(s, 20.0, "hi"), 0.04)
        self.assertEqual(chance(s, 0.0, "hi"), 0.96)
        self.assertEqual(chance(s, 0.0, "lo"), 0.04)


class EvaluateTests(unittest.TestCase):
    def find(self, findings, kind=None):
        return next((f for f in findings if kind is None or f.get("kind") == kind), None)

    def test_monthly_record_likely_with_chance(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tx=16.2)]}, make_records(), NOW), "Tx_hi")
        self.assertEqual((f["level"], f["scope"]), ("likely", "monthly"))
        text = sentence(f)
        self.assertIn("warmest December day on record", text)
        self.assertIn("around a 60% chance of reaching the record of **15.8°C (2 December 1985)**", text)
        self.assertIn("likely range 14.2°C to 18.2°C", text)
        self.assertNotIn("23 December day", text)

    def test_even_chance_at_the_record(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tx=15.8)]}, make_records(), NOW), "Tx_hi")
        self.assertIn("around a 50% chance", sentence(f))

    def test_possible(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tx=14.0)]}, make_records(), NOW), "Tx_hi")
        self.assertEqual(f["level"], "possible")
        self.assertIn("There is an outside chance", sentence(f))
        self.assertIn("around a 10% chance", sentence(f))

    def test_near_monthly_record(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tx=15.0, spread=0.5)]}, make_records(), NOW), "Tx_hi")
        self.assertEqual(f["level"], "near")
        self.assertIn("close to the December record", sentence(f))
        self.assertIn("less than a 5% chance of reaching it", sentence(f))

    def test_ties_are_reported(self):
        recs = make_records()
        recs["monthly"]["12"]["Tx_hi"][1] = rec(15.8, "2015-12-17")
        f = self.find(evaluate({"days": [day("2026-12-23", tx=16.0)]}, recs, NOW), "Tx_hi")
        self.assertIn("2 December 1985, equalled 17 December 2015", sentence(f))

    def test_all_time_beats_monthly(self):
        recs = make_records()
        recs["all_time"]["Tx_hi"] = [rec(15.9, "2022-07-19")]
        f = self.find(evaluate({"days": [day("2026-12-23", tx=16.5)]}, recs, NOW), "Tx_hi")
        self.assertEqual(f["scope"], "all_time")

    def test_shared_monthly_record_merged_with_also(self):
        findings = evaluate({"days": [day("2026-12-23", tx=16.5), day("2026-12-24", tx=16.2)]}, make_records(), NOW)
        monthly = [f for f in findings if f["scope"] == "monthly" and f["kind"] == "Tx_hi"]
        self.assertEqual(len(monthly), 1)
        self.assertEqual((monthly[0]["date"], monthly[0]["also"]), ("2026-12-23", ["2026-12-24"]))
        self.assertIn("Thursday 24 December could also reach it", sentence(monthly[0]))

    def test_likely_monthly_preferred_to_outside_chance_all_time(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tn=-13.6)]}, make_records(), NOW), "Tn_lo")
        self.assertEqual((f["level"], f["scope"]), ("likely", "monthly"))
        self.assertIn("coldest December night on record", sentence(f))

    def test_single_day_rain_uses_chance(self):
        recs = make_records()
        recs["all_time"]["RR_hi"] = [rec(120.0, "1992-09-22")]
        f = self.find(evaluate({"days": [day("2026-12-23", rr=40.0)]}, recs, NOW), "RR_hi")
        self.assertEqual(f["level"], "possible")
        self.assertIn("wettest December day on record", sentence(f))
        self.assertIn("in the 24 hours from 09 UTC", sentence(f))

    def test_record_outranks_so_far(self):
        # Wettest day of 2026 so far is likely, but an outside chance of a December record wins.
        f = self.find(evaluate({"days": [day("2026-12-23", rr=30.0)]}, make_records(), NOW), "RR_hi")
        self.assertEqual((f["scope"], f["level"]), ("monthly", "possible"))

    def test_gust_record_notes_short_record(self):
        f = self.find(evaluate({"days": [day("2026-12-23", ggx_ms=(31.0, 2.0))]}, make_records(), NOW), "ggx_ms_hi")
        self.assertEqual(f["level"], "likely")
        text = sentence(f)
        self.assertIn("could see the strongest December gust on record (records from 2007)", text)
        self.assertIn("**31.0 m/s (69 mph)**", text)

    def test_low_pressure_record(self):
        f = self.find(evaluate({"days": [day("2026-12-23", Pmsl=(964.0, 3.0))]}, make_records(), NOW), "Pmsl_lo")
        self.assertIn("could see the lowest December sea-level pressure on record", sentence(f))
        self.assertIn("forecast 09 UTC sea-level pressure **964.0 hPa**", sentence(f))

    def test_sunniest_and_mean_temperature(self):
        findings = evaluate({"days": [day("2026-12-23", skz=(7.6, 0.3), Tbar=(14.5, 1.0))]}, make_records(), NOW)
        self.assertIn("could be the sunniest December day on record (records from 2009)",
                      sentence(self.find(findings, "skz_hi")))
        self.assertIn("could see the highest December daily mean temperature on record",
                      sentence(self.find(findings, "Tbar_hi")))

    def test_minor_variables_have_no_so_far_items(self):
        recs = make_records(season_so_far={"season": "winter", "start": "2026-12-01", "label": "winter 2026/27",
                                           "skz_hi": rec(2.5, "2026-12-11"), "ggx_ms_hi": rec(12.8, "2026-12-16")})
        findings = evaluate({"days": [day("2026-12-23", skz=(5.0, 0.3), ggx_ms=(16.0, 1.0))]}, recs, NOW)
        self.assertEqual([(f["kind"], f["scope"]) for f in findings], [("ggx_ms_hi", "season")])

    def test_primary_variables_listed_first(self):
        findings = evaluate({"days": [day("2026-12-23", tx=16.5, Tbar=(14.5, 1.0))]}, make_records(), NOW)
        self.assertEqual([f["kind"] for f in findings], ["Tx_hi", "Tbar_hi"])

    def test_only_next_seven_days(self):
        self.assertEqual(evaluate({"days": [day("2026-12-28", tx=17.0)]}, make_records(), NOW), [])

    def test_year_so_far_coldest_night_and_wettest_day(self):
        recs = make_records()
        recs["year_so_far"]["Tn_lo"] = rec(-4.0, "2026-02-01")
        recs["monthly"]["12"]["RR_hi"] = [rec(90.0, "1954-12-08"), rec(85.0, "1989-12-20"), rec(80.0, "1919-12-01")]
        findings = evaluate({"days": [day("2026-12-23", tn=-5.0, rr=30.0, spread=0.5)]}, recs, NOW)
        cold = self.find(findings, "Tn_lo")
        self.assertEqual(cold["scope"], "year")
        self.assertIn("coldest night of 2026 so far", sentence(cold))
        wet = self.find(findings, "RR_hi")
        self.assertEqual(wet["scope"], "year")
        self.assertIn("wettest day of 2026 so far", sentence(wet))

    def season(self, **kinds):
        return {"season": "winter", "start": "2026-12-01", "label": "winter 2026/27", **kinds}

    def test_season_so_far(self):
        recs = make_records(season_so_far=self.season(Tx_lo=rec(4.0, "2026-12-05"),
                                                      RR_hi=rec(9.0, "2026-12-02")))
        findings = evaluate({"days": [day("2026-12-23", tx=3.5, rr=12.0, spread=0.5)]}, recs, NOW)
        cold = self.find(findings, "Tx_lo")
        self.assertEqual(cold["scope"], "season")
        self.assertIn("coldest day of the winter so far", sentence(cold))
        self.assertIn("4.0°C (5 December 2026)", sentence(cold))
        self.assertIn("wettest day of the winter so far", sentence(self.find(findings, "RR_hi")))

    def test_so_far_must_beat_earlier_forecast_days(self):
        recs = make_records(season_so_far=self.season(Tx_hi=rec(14.4, "2026-12-15")))
        findings = evaluate({"days": [day("2026-12-23", tx=16.5), day("2026-12-24", tx=15.0)]}, recs, NOW)
        self.assertEqual([(f["date"], f["scope"]) for f in findings if f.get("kind") == "Tx_hi"],
                         [("2026-12-23", "monthly")])

    def test_minus_sign(self):
        recs = make_records(season_so_far=self.season(Tn_lo=rec(-2.5, "2026-12-12")))
        f = self.find(evaluate({"days": [day("2026-12-23", tn=-3.7, spread=0.5)]}, recs, NOW), "Tn_lo")
        self.assertIn("**−3.7°C**", sentence(f))

    def test_season_needs_three_weeks(self):
        recs = make_records(season_so_far=self.season(Tx_lo=rec(4.0, "2026-12-05")))
        findings = evaluate({"days": [day("2026-12-20", tx=3.5, spread=0.5)]}, recs, utc(2026, 12, 19))
        self.assertIsNone(self.find(findings, "Tx_lo"))

    def test_season_ignored_once_a_new_season_starts(self):
        recs = make_records(season_so_far={"season": "autumn", "start": "2026-09-01", "label": "autumn 2026",
                                           "Tx_lo": rec(6.0, "2026-11-20")})
        findings = evaluate({"days": [day("2026-12-23", tx=5.0, spread=0.5)]}, recs, NOW)
        self.assertIsNone(self.find(findings, "Tx_lo"))

    def test_year_takes_precedence_over_season(self):
        recs = make_records(season_so_far=self.season(Tn_lo=rec(-3.0, "2026-12-05")))
        recs["year_so_far"]["Tn_lo"] = rec(-4.0, "2026-02-01")
        f = self.find(evaluate({"days": [day("2026-12-23", tn=-5.0, spread=0.5)]}, recs, NOW), "Tn_lo")
        self.assertEqual(f["scope"], "year")

    def test_year_so_far_not_used_in_january(self):
        recs = make_records(last_obs={"Tx": "2027-01-02", "Tn": "2027-01-02", "RR": "2027-01-02"})
        recs["year_so_far"] = {"year": 2027, "Tx_hi": rec(9.0, "2027-01-01")}
        findings = evaluate({"days": [day("2027-01-05", tx=10.0, spread=0.5)]}, recs, utc(2027, 1, 4))
        self.assertIsNone(self.find(findings, "Tx_hi"))

    def test_nothing_for_ordinary_day(self):
        self.assertEqual(evaluate({"days": [day("2026-12-23", tx=8.0, tn=2.0, rr=1.0, spread=1)]},
                                  make_records(), NOW), [])

    def test_skips_days_already_observed(self):
        recs = make_records(last_obs={"Tx": "2026-12-23", "Tn": "2026-12-23", "RR": "2026-12-23"})
        self.assertEqual(evaluate({"days": [day("2026-12-23", tx=16.0)]}, recs, NOW), [])

    def test_skips_closed_windows(self):
        self.assertEqual(evaluate({"days": [day("2026-12-23", tx=16.0)]}, make_records(), utc(2026, 12, 24, 10)), [])


class MonthTotalTests(unittest.TestCase):
    def rain_days(self, amounts, start=22):
        return {"days": [day(f"2026-12-{start + i:02d}", tx=8.0, tn=2.0, rr=a, spread=1)
                         for i, a in enumerate(amounts)]}

    def month(self, findings, type_):
        return next((f for f in findings if f["type"] == type_), None)

    def with_rain(self, observed):
        recs = make_records()
        recs["month_to_date"]["RR"]["sum"] = observed
        return recs

    def test_wettest_month_likely_with_day_it_passes(self):
        f = self.month(evaluate(self.rain_days([5, 20, 30]), self.with_rain(140.0), NOW), "month_rain")
        self.assertEqual((f["level"], f["passed_on"]), ("likely", "2026-12-24"))
        text = sentence(f)
        self.assertIn("could become the wettest December on record by **Thursday 24 December**", text)
        self.assertIn("140.0 mm** has fallen up to 17 December", text)
        self.assertIn("195.0 mm", text)
        self.assertIn("165.4 mm (December 1934)", text)
        self.assertIn("isn't in the record yet", text)

    def test_wettest_month_possible_at_wet_end(self):
        f = self.month(evaluate(self.rain_days([20, 30]), self.with_rain(100.0), NOW), "month_rain")
        self.assertEqual(f["level"], "possible")
        self.assertIn("outside chance", sentence(f))
        self.assertIn("wetter end of the forecast", sentence(f))

    def test_wettest_month_near(self):
        f = self.month(evaluate(self.rain_days([1, 1, 1]), self.with_rain(150.0), NOW), "month_rain")
        self.assertEqual(f["level"], "near")
        self.assertIn("93% of the record", sentence(f))

    def test_already_wettest(self):
        f = self.month(evaluate(self.rain_days([1]), self.with_rain(170.0), NOW), "month_rain")
        self.assertIn("is already the wettest December on record", sentence(f))

    def test_month_totals_use_days_beyond_the_card(self):
        days = self.rain_days([0, 0, 0, 0, 0, 0, 0, 0, 30], start=22)   # rain on the 30th
        f = self.month(evaluate(days, self.with_rain(140.0), NOW), "month_rain")
        self.assertEqual(f["passed_on"], "2026-12-30")

    def test_no_month_rain_finding_for_ordinary_month(self):
        self.assertIsNone(self.month(evaluate(self.rain_days([2, 2]), make_records(), NOW), "month_rain"))

    def test_warmest_month_projection(self):
        # 17 observed days averaging 11.0; forecast 22-28 Dec mean 12.0; climatology (8+2)/2 = 5.0
        # for the 18-21 gap and 29-31: (187 + 84 + 7*5) / 31 = 9.87 → not a record (10.83)…
        recs = make_records()
        recs["month_to_date"]["Tmean"] = {"sum": 187.0, "days": 17, "to": "2026-12-17"}
        days = {"days": [day(f"2026-12-{d:02d}", tx=16.0, tn=8.0, spread=1) for d in range(22, 29)]}
        self.assertIsNone(self.month(evaluate(days, recs, NOW), "month_temp"))
        # …but with a mild climatology for the unknown days it would be.
        recs["climatology"] = clim_all(tx=14.0, tn=8.0)   # mean 11.0
        f = self.month(evaluate(days, recs, NOW), "month_temp")
        self.assertEqual((f["kind"], f["level"]), ("Tmean_hi", "likely"))
        self.assertAlmostEqual(f["projected"], (187 + 84 + 7 * 11) / 31, places=1)
        self.assertIn("could end as the warmest December on record", sentence(f))
        self.assertIn("assuming average conditions for the rest of the month", sentence(f))

    def test_month_mean_needs_enough_known_days(self):
        recs = make_records()
        recs["month_to_date"] = {"month": "2026-11", "RR": {"sum": 0, "days": 30, "to": "2026-11-30"},
                                 "Tmean": {"sum": 0, "days": 30, "to": "2026-11-30"}}
        days = {"days": [day(f"2026-12-{d:02d}", tx=20.0, tn=15.0) for d in range(22, 29)]}
        self.assertIsNone(self.month(evaluate(days, recs, NOW), "month_temp"))


class BuildOutlookTests(unittest.TestCase):
    def test_headline_and_attribution(self):
        out = build_outlook({"issued": "2026-12-21T06:00:00Z",
                             "days": [day("2026-12-22", tx=8.0, tn=2.0, spread=1),
                                      day("2026-12-23", tx=16.6, tn=2.0, spread=1)]},
                            make_records(), NOW)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["headline"], "Records could fall in the days ahead")
        self.assertIn("Met Office", out["attribution"])
        self.assertIn("not a Met Office product", out["disclaimer"])
        self.assertEqual(len(out["items"]), 1)
        self.assertNotIn("pcts", out["days"][0]["Tx"])

    def test_quiet_week_and_table_limited_to_seven_days(self):
        days = [day(f"2026-12-{d:02d}", tx=8.0, tn=2.0, spread=1) for d in range(21, 31)]
        out = build_outlook({"days": days}, make_records(), NOW)
        self.assertEqual(out["headline"], "No records in sight for the next 7 days")
        self.assertEqual(len(out["days"]), 7)
        self.assertIn("close to the 1991–2020 average", out["summary"])

    def test_month_records_line_and_average_rain(self):
        days = [day(f"2026-12-{d:02d}", tx=8.0, tn=2.0, rr=1.0, spread=1) for d in range(22, 29)]
        out = build_outlook({"days": days}, make_records(), NOW)
        self.assertEqual(out["days"][0]["clim"]["RR"], 2.0)
        mr = out["month_records"]
        self.assertEqual(mr["month"], "December")
        self.assertEqual([i["label"] for i in mr["items"]],
                         ["Highest max", "Lowest max", "Highest min", "Lowest min", "Wettest day"])
        self.assertEqual(mr["items"][3]["text"], "−13.4°C (13 December 1981)")

    def test_month_records_switch_to_the_predominant_month(self):
        now = utc(2026, 12, 28, 6)
        days = [day((_date(2026, 12, 28) + timedelta(days=i)).isoformat(), tx=8.0, tn=2.0, spread=1)
                for i in range(7)]   # 28–31 Dec, 1–3 Jan: December has 4 of 7
        self.assertEqual(build_outlook({"days": days}, make_records(), now)["month_records"]["month"], "December")
        now = utc(2026, 12, 29, 6)
        days = [day((_date(2026, 12, 29) + timedelta(days=i)).isoformat(), tx=8.0, tn=2.0, spread=1)
                for i in range(7)]   # 29–31 Dec, 1–4 Jan: January has 4 of 7
        out = build_outlook({"days": days}, make_records(), now)
        self.assertEqual(out["month_records"]["month"], "January")
        self.assertIn("15.3°C (24 January 2024)", out["month_records"]["items"][0]["text"])

    def test_end_to_end_from_synthetic_blended(self):
        forecast = fcmod.observatory_days(synthetic_blended(RUN, temp_fn=lambda dt: 17.0, days=7))
        out = build_outlook(forecast, make_records(), NOW)
        self.assertEqual(out["headline"], "Records could fall in the days ahead")
        self.assertIn("warmest December day on record", out["items"][0]["text"])


if __name__ == "__main__":
    unittest.main()
