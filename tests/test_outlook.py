"""Run with:  python -m unittest discover tests"""

import unittest
from datetime import datetime, timezone

from ruao import forecast as fcmod
from ruao.outlook import build_outlook, evaluate, sentence
from ruao.sample import synthetic_products

RUN = datetime(2026, 12, 21, 6, tzinfo=timezone.utc)
NOW = RUN


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


def rec(value, date):
    return {"value": value, "date": date}


def clim_all(tx=8.0, tn=2.0):
    from datetime import date as _date, timedelta as _td
    return {(_date(2000, 1, 1) + _td(days=i)).strftime("%m-%d"): {"Tx": tx, "Tn": tn} for i in range(366)}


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
        }},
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


def day(date, tx=None, tn=None, rr=None, spread=2.0):
    def t(v):
        return None if v is None else {"central": v, "low": v - spread, "high": v + spread, "source": "timeseries"}
    return {"date": date, "Tx": t(tx), "Tn": t(tn),
            "RR": None if rr is None else {"central": rr, "source": "timeseries"}, "pop": None}


class WindowMappingTests(unittest.TestCase):
    def test_tx_window_excludes_hour_ending_0900(self):
        # Spike only in the hour ending 09 UTC on the 23rd: belongs to Tx[22], not Tx[23].
        def temp(dt):
            return 20.0 if dt == utc(2026, 12, 23, 9) else 5.0
        products = synthetic_products(RUN, temp_fn=temp, days=4)
        days = {d["date"]: d for d in fcmod.observatory_days(products)["days"]}
        self.assertEqual(days["2026-12-22"]["Tx"]["central"], 20.0)
        self.assertEqual(days["2026-12-22"]["Tx"]["source"], "timeseries")
        self.assertLess(days["2026-12-23"]["Tx"]["central"], 20.0)

    def test_tn_window_is_previous_0900_to_0900(self):
        # Cold instant at 03 UTC on the 23rd belongs to Tn[23].
        def temp(dt):
            return -5.0 if dt == utc(2026, 12, 23, 3) else 5.0
        products = synthetic_products(RUN, temp_fn=temp, days=4)
        days = {d["date"]: d for d in fcmod.observatory_days(products)["days"]}
        self.assertEqual(days["2026-12-23"]["Tn"]["central"], -5.0)
        self.assertEqual(days["2026-12-22"]["Tn"]["central"], 5.0)

    def test_rain_sums_0900_to_0900_using_three_hourly_beyond_hourly(self):
        # 1 mm/h for all of the 25th (beyond the 48 h hourly product).
        def rain(dt):
            return 1.0 if utc(2026, 12, 25, 9) <= dt < utc(2026, 12, 26, 9) else 0.0
        products = synthetic_products(RUN, rain_fn=rain, days=6)
        days = {d["date"]: d for d in fcmod.observatory_days(products)["days"]}
        self.assertAlmostEqual(days["2026-12-25"]["RR"]["central"], 24.0, places=1)
        self.assertAlmostEqual(days["2026-12-24"]["RR"]["central"], 0.0, places=1)

    def test_partial_first_day_falls_back_to_daily(self):
        products = synthetic_products(RUN, days=4)
        days = {d["date"]: d for d in fcmod.observatory_days(products)["days"]}
        # Tx[21] window opens 09 UTC on the 21st, after the 06 UTC run: fully covered.
        self.assertEqual(days["2026-12-21"]["Tx"]["source"], "timeseries")
        # Tn[21] window (09 UTC on the 20th onwards) began before the run: daily fallback.
        self.assertEqual(days["2026-12-21"]["Tn"]["source"], "daily")

    def test_bounds_carried_from_daily_product(self):
        products = synthetic_products(RUN, days=4, spread=2.0)
        tx = {d["date"]: d for d in fcmod.observatory_days(products)["days"]}["2026-12-22"]["Tx"]
        self.assertAlmostEqual(tx["high"] - tx["central"], 2.0, places=1)
        self.assertAlmostEqual(tx["central"] - tx["low"], 2.0, places=1)


class EvaluateTests(unittest.TestCase):
    def find(self, findings, kind=None, type_=None):
        return next((f for f in findings
                     if (kind is None or f.get("kind") == kind) and (type_ is None or f["type"] == type_)), None)

    def test_monthly_record_likely(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tx=16.2)]}, make_records(), NOW), "Tx_hi")
        self.assertEqual((f["level"], f["scope"]), ("likely", "monthly"))
        self.assertIn("warmest December day on record", sentence(f))
        self.assertIn("15.8°C (2 December 1985)", sentence(f))
        self.assertNotIn("23 December day", sentence(f))

    def test_equal_record_says_equal(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tx=15.8)]}, make_records(), NOW), "Tx_hi")
        self.assertIn("would equal", sentence(f))

    def test_possible_from_upper_bound(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tx=14.0)]}, make_records(), NOW), "Tx_hi")
        self.assertEqual(f["level"], "possible")
        self.assertIn("outside chance", sentence(f))

    def test_near_monthly_record(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tx=15.0, spread=0.5)]}, make_records(), NOW), "Tx_hi")
        self.assertEqual(f["level"], "near")
        self.assertIn("close to the December record", sentence(f))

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
        self.assertIn("Thursday 24 December could also beat it", sentence(monthly[0]))

    def test_cold_night_monthly(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tn=-13.6)]}, make_records(), NOW), "Tn_lo")
        self.assertEqual((f["level"], f["scope"]), ("likely", "monthly"))
        self.assertIn("coldest December night on record", sentence(f))

    def test_single_day_rain_capped_at_possible(self):
        f = self.find(evaluate({"days": [day("2026-12-23", rr=45.0)]}, make_records(), NOW), "RR_hi")
        self.assertEqual(f["level"], "possible")
        self.assertIn("single point", sentence(f))

    def test_year_so_far_coldest_night_and_wettest_day(self):
        recs = make_records()
        recs["year_so_far"]["Tn_lo"] = rec(-4.0, "2026-02-01")
        findings = evaluate({"days": [day("2026-12-23", tn=-5.0, rr=23.0, spread=0.5)]}, recs, NOW)
        cold = self.find(findings, "Tn_lo")
        self.assertEqual(cold["scope"], "year")
        self.assertIn("coldest night of 2026 so far", sentence(cold))
        wet = self.find(findings, "RR_hi")
        self.assertEqual((wet["scope"], wet["level"]), ("year", "possible"))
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

    def test_likely_monthly_preferred_to_outside_chance_all_time(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tn=-13.6)]}, make_records(), NOW), "Tn_lo")
        self.assertEqual((f["level"], f["scope"]), ("likely", "monthly"))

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
        later = utc(2026, 12, 24, 10)
        self.assertEqual(evaluate({"days": [day("2026-12-23", tx=16.0)]}, make_records(), later), [])


class MonthTotalTests(unittest.TestCase):
    def rain_days(self, amounts, start=22):
        return {"days": [day(f"2026-12-{start + i:02d}", tx=8.0, tn=2.0, rr=a, spread=1)
                         for i, a in enumerate(amounts)]}

    def month(self, findings, type_):
        return next((f for f in findings if f["type"] == type_), None)

    def test_wettest_month_likely_with_day_it_passes(self):
        recs = make_records()
        recs["month_to_date"]["RR"]["sum"] = 140.0   # ~85% of the 165.4 mm record
        f = self.month(evaluate(self.rain_days([5, 20, 30]), recs, NOW), "month_rain")
        self.assertEqual(f["level"], "likely")          # 140 + 27.5 (half of 55) >= 165.4
        self.assertEqual(f["passed_on"], "2026-12-24")
        text = sentence(f)
        self.assertIn("could become the wettest December on record by **Thursday 24 December**", text)
        self.assertIn("140.0 mm** has fallen up to 17 December", text)
        self.assertIn("195.0 mm", text)
        self.assertIn("165.4 mm (December 1934)", text)
        self.assertIn("isn't in the record yet", text)

    def test_wettest_month_possible_when_reliant_on_forecast_rain(self):
        recs = make_records()
        recs["month_to_date"]["RR"]["sum"] = 120.0
        f = self.month(evaluate(self.rain_days([20, 30]), recs, NOW), "month_rain")
        self.assertEqual(f["level"], "possible")
        self.assertIn("depends on the forecast rain", sentence(f))

    def test_wettest_month_near(self):
        recs = make_records()
        recs["month_to_date"]["RR"]["sum"] = 140.0
        f = self.month(evaluate(self.rain_days([5, 5, 5]), recs, NOW), "month_rain")
        self.assertEqual(f["level"], "near")
        self.assertIn("94% of the record", sentence(f))

    def test_already_wettest(self):
        recs = make_records()
        recs["month_to_date"]["RR"]["sum"] = 170.0
        f = self.month(evaluate(self.rain_days([1]), recs, NOW), "month_rain")
        self.assertIn("is already the wettest December on record", sentence(f))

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
        out = build_outlook({"issued": "2026-12-21T06:00Z",
                             "days": [day("2026-12-22", tx=8.0, tn=2.0, spread=1),
                                      day("2026-12-23", tx=16.6, tn=2.0, spread=1)]},
                            make_records(), NOW)
        self.assertEqual(out["status"], "ok")
        self.assertTrue(out["headline"].startswith("Records could fall"))
        self.assertIn("Met Office", out["attribution"])
        self.assertIn("not a Met Office product", out["disclaimer"])
        self.assertEqual(len(out["items"]), 1)

    def test_quiet_week(self):
        out = build_outlook({"days": [day("2026-12-22", tx=8.0, tn=2.0, spread=1)]}, make_records(), NOW)
        self.assertTrue(out["headline"].startswith("No records in sight"))
        self.assertIn("close to the 1991–2020 average", out["summary"])


if __name__ == "__main__":
    unittest.main()
