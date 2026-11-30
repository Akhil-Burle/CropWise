"""Weather risk rules (advisory/risk.py, data/disease_risk.json) on made-up weather. Run from backend/:
    ../ml/.venv/bin/python -m unittest discover -s tests -v
"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cropwise_api.advisory import risk  # noqa: E402
from cropwise_api.advisory.kb import load  # noqa: E402

NOW = datetime(2026, 12, 1, 9, 0)
DAY0 = NOW - timedelta(days=2)  # the series starts two days back and runs five days


def week(days):
    """days: five (wet_hours, temp_c, rain_mm_for_the_day) tuples, from two days ago to two days ahead."""
    rows = []
    for i, (wet_hours, temp, rain) in enumerate(days):
        d = DAY0 + timedelta(days=i)
        for h in range(24):
            rows.append({"time": f"{d.date()}T{h:02d}:00", "temp_c": temp, "rh_pct": 96 if h < wet_hours else 55, "rain_mm": rain / 24})
    return rows


DRY = (2, 20, 0)


class RuleFileTests(unittest.TestCase):
    def test_the_file_is_consistent(self) -> None:
        self.assertEqual(risk.validate(risk.load(), load()), [])

    def test_every_crop_gets_a_rule(self) -> None:
        for crop in load().crops:
            self.assertIn(risk.rule_for(crop)[0], risk.load())

    def test_published_rules_are_for_their_crops(self) -> None:
        self.assertEqual(risk.rule_for("potato")[0], "late_blight")
        self.assertEqual(risk.rule_for("tomato")[0], "late_blight")
        self.assertEqual(risk.rule_for("apple")[0], "apple_scab")
        self.assertEqual(risk.rule_for("grape")[0], "grape_downy_mildew")
        self.assertEqual(risk.rule_for("okra")[0], "wet_weather")


class LateBlightTests(unittest.TestCase):
    def test_smith_period_is_high(self) -> None:
        r = risk.assess("potato", week([DRY, DRY, (12, 14, 0), (12, 14, 0), DRY]), NOW)
        self.assertEqual((r["level"], r["phase"]), ("high", "now"))
        self.assertEqual(r["facts"]["wetHours"], [12, 12])
        self.assertEqual(r["from_date"], "2026-12-01")

    def test_hutton_criteria_alone_are_moderate(self) -> None:
        r = risk.assess("tomato", week([DRY, DRY, (7, 14, 0), (7, 14, 0), DRY]), NOW)
        self.assertEqual(r["level"], "moderate")

    def test_one_wet_day_is_not_enough(self) -> None:
        self.assertEqual(risk.assess("potato", week([DRY, DRY, (14, 14, 0), DRY, DRY]), NOW)["level"], "none")

    def test_a_cold_night_breaks_it(self) -> None:
        self.assertEqual(risk.assess("potato", week([DRY, DRY, (14, 8, 0), (14, 8, 0), DRY]), NOW)["level"], "none")

    def test_a_spell_in_the_forecast_is_coming(self) -> None:
        r = risk.assess("potato", week([DRY, DRY, DRY, (12, 15, 0), (12, 15, 0)]), NOW)
        self.assertEqual((r["level"], r["phase"], r["from_date"]), ("high", "coming", "2026-12-02"))

    def test_a_spell_that_ended_yesterday_is_recent(self) -> None:
        # days 0 and 1 are two days ago and yesterday: the infection already happened, symptoms may show in the next days
        r = risk.assess("potato", week([(12, 15, 0), (12, 15, 0), DRY, DRY, DRY]), NOW)
        self.assertEqual((r["level"], r["phase"], r["to_date"]), ("high", "recent", "2026-11-30"))

    def test_a_spell_that_includes_today_is_now(self) -> None:
        r = risk.assess("potato", week([DRY, (12, 15, 0), (12, 15, 0), DRY, DRY]), NOW)
        self.assertEqual((r["level"], r["phase"]), ("high", "now"))

    def test_missing_hours_do_not_count(self) -> None:
        rows = [h for h in week([DRY, DRY, (12, 14, 0), (12, 14, 0), DRY]) if not (h["time"].startswith("2026-12-02") and int(h["time"][11:13]) > 8)]
        self.assertEqual(risk.assess("potato", rows, NOW)["level"], "none")  # the second day has too few hours to judge


class AppleScabTests(unittest.TestCase):
    def spell(self, hours, temp):
        rows = week([DRY] * 5)
        for r in rows:
            if r["time"].startswith("2026-12-01") and 6 <= int(r["time"][11:13]) < 6 + hours:
                r["rh_pct"], r["temp_c"] = 95, temp
        return rows

    def test_a_long_enough_wet_spell_at_12c_is_high(self) -> None:
        # 12 C = 53.6 F: the row for 52 F needs 9 hours
        self.assertEqual(risk.assess("apple", self.spell(10, 12), NOW)["level"], "high")

    def test_most_of_it_is_moderate(self) -> None:
        r = risk.assess("apple", self.spell(7, 12), NOW)
        self.assertEqual((r["level"], r["facts"]["neededHours"]), ("moderate", 9))

    def test_too_short_or_too_cold(self) -> None:
        self.assertEqual(risk.assess("apple", self.spell(4, 12), NOW)["level"], "none")
        self.assertEqual(risk.assess("apple", self.spell(20, 0), NOW)["level"], "none")  # 32 F is below the table


class GrapeTests(unittest.TestCase):
    def test_ten_mm_of_rain_on_a_warm_day_is_moderate(self) -> None:
        r = risk.assess("grape", week([DRY, DRY, (3, 22, 14), DRY, DRY]), NOW)
        self.assertEqual((r["level"], r["can_diagnose"]), ("moderate", False))

    def test_two_such_days_are_high(self) -> None:
        self.assertEqual(risk.assess("grape", week([DRY, DRY, (3, 22, 14), (3, 22, 11), DRY]), NOW)["level"], "high")

    def test_light_rain_is_nothing(self) -> None:
        self.assertEqual(risk.assess("grape", week([DRY, DRY, (3, 22, 6), DRY, DRY]), NOW)["level"], "none")


class GeneralRuleTests(unittest.TestCase):
    def test_three_humid_days_are_moderate_and_never_high(self) -> None:
        r = risk.assess("okra", week([DRY, (11, 25, 0), (11, 25, 0), (11, 25, 0), DRY]), NOW)
        self.assertEqual((r["level"], r["basis"], r["can_diagnose"]), ("moderate", "rule_of_thumb", True))

    def test_two_days_are_not_enough_and_a_hot_spell_does_not_count(self) -> None:
        self.assertEqual(risk.assess("okra", week([DRY, DRY, (11, 25, 0), (11, 25, 0), DRY]), NOW)["level"], "none")
        self.assertEqual(risk.assess("okra", week([DRY, (11, 33, 0), (11, 33, 0), (11, 33, 0), DRY]), NOW)["level"], "none")


if __name__ == "__main__":
    unittest.main()
