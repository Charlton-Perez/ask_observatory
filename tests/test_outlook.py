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


def make_records(**overrides):
    """Minimal records table: 23 Dec calendar records plus monthly/all-time."""
    cal = {
        "Tx_hi": [rec(14.2, "1977-12-23"), rec(13.4, "2022-12-23"), rec(13.4, "2023-12-23")],
        "Tx_lo": [rec(-1.5, "1994-12-23"), rec(-0.4, "1962-12-23"), rec(0.4, "1981-12-23")],
        "Tn_hi": [rec(11.7, "1991-12-23"), rec(10.4, "2014-12-23"), rec(10.0, "1967-12-23")],
        "Tn_lo": [rec(-7.1, "2009-12-23"), rec(-7.0, "1981-12-23"), rec(-6.2, "1935-12-23")],
        "RR_hi": [rec(29.0, "2013-12-23"), rec(17.3, "1999-12-23"), rec(16.5, "1924-12-23")],
        "n": {"Tx": 117, "Tn": 117, "RR": 118},
    }
    records = {
        "last_obs": {"Tx": "2026-12-17", "Tn": "2026-12-18", "RR": "2026-12-17"},
        "normals_period": "1991–2020",
        "all_time": {
            "Tx_hi": [rec(37.6, "2022-07-19")], "Tx_lo": [rec(-6.8, "1987-01-12")],
            "Tn_hi": [rec(21.3, "2026-06-26")], "Tn_lo": [rec(-14.5, "1982-01-14")],
            "RR_hi": [rec(76.3, "1992-09-22")],
        },
        "monthly": {"12": {
            "Tx_hi": [rec(17.1, "1985-12-04")], "Tx_lo": [rec(-4.0, "1981-12-12")],
            "Tn_hi": [rec(12.8, "1971-12-03")], "Tn_lo": [rec(-13.0, "1981-12-13")],
            "RR_hi": [rec(45.0, "1979-12-27")],
        }},
        "calendar": {"12-23": cal},
        "climatology": {"12-22": {"Tx": 8.1, "Tn": 2.3}, "12-23": {"Tx": 8.07, "Tn": 2.26}},
        "so_far": None,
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
    def find(self, findings, kind):
        return next((f for f in findings if f["kind"] == kind), None)

    def test_likely_calendar_record(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tx=14.6)]}, make_records(), NOW), "Tx_hi")
        self.assertEqual((f["level"], f["scope"]), ("likely", "calendar"))
        self.assertIn("warmest 23 December day on record", sentence(f))
        self.assertIn("14.2°C (1977)", sentence(f))

    def test_equal_record_says_equal(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tx=14.2)]}, make_records(), NOW), "Tx_hi")
        self.assertIn("would equal", sentence(f))

    def test_possible_from_upper_bound(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tx=12.5)]}, make_records(), NOW), "Tx_hi")
        self.assertEqual(f["level"], "possible")
        self.assertIn("outside chance", sentence(f))

    def test_near_record(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tx=13.5, spread=0.5)]}, make_records(), NOW), "Tx_hi")
        self.assertEqual(f["level"], "near")
        self.assertIn("close to the 23 December record", sentence(f))

    def test_monthly_beats_calendar(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tx=17.5)]}, make_records(), NOW), "Tx_hi")
        self.assertEqual(f["scope"], "monthly")
        self.assertIn("warmest December day on record", sentence(f))

    def test_shared_monthly_record_merged_with_also(self):
        recs = make_records()
        recs["calendar"]["12-24"] = recs["calendar"]["12-23"]
        findings = evaluate({"days": [day("2026-12-23", tx=17.5), day("2026-12-24", tx=17.3)]}, recs, NOW)
        monthly = [f for f in findings if f["scope"] == "monthly" and f["kind"] == "Tx_hi"]
        self.assertEqual(len(monthly), 1)
        self.assertEqual((monthly[0]["date"], monthly[0]["also"]), ("2026-12-23", ["2026-12-24"]))
        self.assertIn("Thursday 24 December could also beat it", sentence(monthly[0]))

    def test_weaker_shared_record_falls_back_to_calendar(self):
        recs = make_records()
        recs["calendar"]["12-24"] = recs["calendar"]["12-23"]
        findings = evaluate({"days": [day("2026-12-23", tx=17.5), day("2026-12-24", tx=13.8, spread=3.5)]},
                            recs, NOW)
        dec24 = [f for f in findings if f["date"] == "2026-12-24"]
        self.assertEqual([(f["scope"], f["level"]) for f in dec24], [("calendar", "possible")])

    def test_cold_night_record(self):
        f = self.find(evaluate({"days": [day("2026-12-23", tn=-7.5)]}, make_records(), NOW), "Tn_lo")
        self.assertEqual((f["level"], f["scope"]), ("likely", "calendar"))
        self.assertIn("coldest 23 December night", sentence(f))

    def test_rain_capped_at_possible(self):
        f = self.find(evaluate({"days": [day("2026-12-23", rr=31.0)]}, make_records(), NOW), "RR_hi")
        self.assertEqual(f["level"], "possible")
        self.assertIn("single point", sentence(f))

    def test_nothing_for_ordinary_day(self):
        self.assertEqual(evaluate({"days": [day("2026-12-23", tx=8.0, tn=2.0, rr=1.0, spread=1)]},
                                  make_records(), NOW), [])

    def test_skips_days_already_observed(self):
        recs = make_records(last_obs={"Tx": "2026-12-23", "Tn": "2026-12-23", "RR": "2026-12-23"})
        self.assertEqual(evaluate({"days": [day("2026-12-23", tx=16.0)]}, recs, NOW), [])

    def test_skips_closed_windows(self):
        later = utc(2026, 12, 24, 10)
        self.assertEqual(evaluate({"days": [day("2026-12-23", tx=16.0)]}, make_records(), later), [])

    def test_so_far_this_winter(self):
        so_far = {"year": 2026, "season_start": "2026-07-01",
                  "season_min_Tn": rec(-4.6, "2026-11-14"), "season_min_Tx": None,
                  "year_max_Tx": None, "year_max_Tn": None}
        f = self.find(evaluate({"days": [day("2026-12-22", tn=-5.0, spread=0.5)]},
                               make_records(so_far=so_far), NOW), "Tn_lo")
        self.assertEqual(f["scope"], "so_far")
        self.assertIn("coldest night so far this winter", sentence(f))


class BuildOutlookTests(unittest.TestCase):
    def test_headline_and_attribution(self):
        out = build_outlook({"issued": "2026-12-21T06:00Z",
                             "days": [day("2026-12-22", tx=8.0, tn=2.0, spread=1),
                                      day("2026-12-23", tx=14.6, tn=2.0, spread=1)]},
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
