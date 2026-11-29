"""Weak-class rule: the engine answers 'not sure' for classes the model often gets wrong, even when it is confident."""
from __future__ import annotations

import csv
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_advisory import REPO, admitted_classes, advise, analysis  # noqa: E402
from cropwise_api.advisory.reliability import DEFAULT_PATH, ClassReliability, Reliability, load, parse  # noqa: E402

RUN = "run_under_test"


def table(**tiers: str) -> Reliability:
    """table(lemon__leaf__melanose='low') -> a table with that one class rated."""
    return Reliability(RUN, {k: ClassReliability(k, t, 0.5 if t == "low" else 0.8, 0.6, 20) for k, t in tiers.items()})


def rated(crop: str, disease: str | None, **kw) -> dict:
    a = analysis(crop, disease, **kw)
    a["diagnosis"]["runId"] = RUN
    return a


class WeakClassTests(unittest.TestCase):
    def test_low_class_is_not_sure_even_when_confident(self) -> None:
        r = table(lemon__leaf__melanose="low")
        out = advise(rated("lemon", "lemon_melanose", conf=0.97), reliability=r)
        self.assertEqual(out.confidence_tier, "unsure")
        self.assertTrue(out.low_confidence)
        self.assertEqual(out.recommendation, "see_expert")
        self.assertIsNone(out.chemical)
        self.assertIn("often wrong", out.summary)
        titles = [x.title for x in out.rationale]
        self.assertIn("How well we know this problem", titles)

    def test_same_photo_without_a_rating_is_unchanged(self) -> None:
        plain = advise(rated("lemon", "lemon_melanose", conf=0.97), reliability=None)
        self.assertNotEqual(plain.confidence_tier, "unsure")

    def test_table_for_another_run_is_ignored(self) -> None:
        a = rated("lemon", "lemon_melanose", conf=0.97)
        a["diagnosis"]["runId"] = "some_other_run"
        out = advise(a, reliability=table(lemon__leaf__melanose="low"))
        self.assertNotEqual(out.confidence_tier, "unsure")
        a["diagnosis"].pop("runId")
        self.assertNotEqual(advise(a, reliability=table(lemon__leaf__melanose="low")).confidence_tier, "unsure")

    def test_moderate_class_is_never_sure(self) -> None:
        r = table(lemon__leaf__melanose="moderate")
        out = advise(rated("lemon", "lemon_melanose", conf=0.99, alts=[]), reliability=r)
        self.assertEqual(out.confidence_tier, "likely")
        self.assertNotEqual(out.recommendation, "see_expert")

    def test_reliable_class_keeps_sure(self) -> None:
        r = table(lemon__leaf__melanose="reliable")
        out = advise(rated("lemon", "lemon_melanose", conf=0.99, alts=[]), reliability=r)
        self.assertEqual(out.confidence_tier, "sure")

    def test_low_healthy_class_is_not_announced_as_healthy(self) -> None:
        out = advise(rated("lemon", None, conf=0.97), reliability=table(lemon__leaf__healthy="low"))
        self.assertEqual(out.confidence_tier, "unsure")
        self.assertFalse(out.is_healthy)
        self.assertNotIn("looks healthy", out.headline)
        self.assertIn("healthy", out.summary)

    def test_a_rating_never_makes_advice_more_confident(self) -> None:
        r = table(lemon__leaf__melanose="reliable")
        out = advise(rated("lemon", "lemon_melanose", conf=0.5), reliability=r)  # below the app threshold
        self.assertEqual(out.confidence_tier, "unsure")

    def test_other_classes_are_untouched(self) -> None:
        r = table(lemon__leaf__melanose="low")
        a = rated("tomato", "tomato_early_blight", conf=0.97, alts=[])
        self.assertEqual(advise(a, reliability=r).model_dump(by_alias=True), advise(a, reliability=None).model_dump(by_alias=True))


class InstalledTableTests(unittest.TestCase):
    def test_default_table_is_applied_to_the_run_it_was_measured_on(self) -> None:
        # The default path (no explicit table) uses the loader's table. A fixed table stands in for the installed one,
        # because which classes the served setup rates "low" changes with every retrain (the current one rates none).
        from unittest import mock
        installed = table(tomato__leaf__early_blight="low")
        a = analysis("tomato", "tomato_early_blight", conf=0.97)
        a["diagnosis"]["runId"] = RUN
        with mock.patch("cropwise_api.advisory.engine.load_reliability", lambda: installed):
            out = advise(a)  # no explicit table: the installed one is used
            self.assertEqual(out.confidence_tier, "unsure")
            self.assertIsNone(out.chemical)
            a["diagnosis"]["runId"] = "retrained_but_not_yet_rated"
            self.assertNotEqual(advise(a).confidence_tier, "unsure")

    def test_installed_table_names_the_served_setup(self) -> None:
        cfg = json.loads((REPO / "ml/configs/cnn_serving.json").read_text())
        self.assertEqual(load().run_id, cfg["name"])
    def test_installed_table_matches_the_checkpoint_it_was_measured_on(self) -> None:
        raw = json.loads(DEFAULT_PATH.read_text())
        t = parse(raw)
        self.assertEqual(set(t.classes), set(raw["classes"]))
        self.assertLessEqual(set(t.classes), set(admitted_classes()))
        run_json = REPO / "ml" / "checkpoints" / "cnn" / t.run_id / "run.json"
        if run_json.exists():  # the checkpoints are not in git; skip on a fresh clone
            self.assertEqual(set(json.loads(run_json.read_text())["class_to_idx"]), set(t.classes))

    def test_every_tier_is_known_and_low_classes_have_low_precision(self) -> None:
        for c in load().classes.values():
            self.assertIn(c.tier, ("reliable", "moderate", "low"))
            if c.tier == "low":
                self.assertLess(c.precision, 0.85)

    def test_table_matches_a_fresh_computation_from_the_scores(self) -> None:
        sys.path.insert(0, str(REPO / "ml" / "src" / "evaluation"))
        from reliability import compute  # noqa: E402

        t = load()
        scored = REPO / "ml" / "checkpoints" / "cnn" / t.run_id / "scored_validation.csv"
        if not scored.exists():
            self.skipTest("validation scores are not in the repository")
        with scored.open(newline="") as f:
            rows = list(csv.DictReader(f))
        fresh = compute(rows, sorted(t.classes))
        for label, c in t.classes.items():
            self.assertEqual(fresh[label]["tier"], c.tier, label)


if __name__ == "__main__":
    unittest.main()
