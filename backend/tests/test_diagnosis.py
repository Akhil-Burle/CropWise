"""The crop the farmer picks always decides which diseases can be answered (cropwise_api/diagnosis.py)."""
from __future__ import annotations
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cropwise_api.diagnosis import build_diagnosis  # noqa: E402
from cropwise_api.ml.base import ModelInfo  # noqa: E402

INFO = ModelInfo(model_id="convnext_tiny", run_id="test_run", device="cpu", num_classes=4)


def diagnose(probs: dict[str, float], crop: str = "tomato") -> dict:
    return build_diagnosis(probs, analysis_id="a1", crop_id=crop, info=INFO, threshold=0.70, min_crop_mass=0.20,
                           leaf_image_url=None)


class CropRuleTests(unittest.TestCase):
    def test_enough_mass_on_the_crop_is_renormalised_inside_it(self):
        d = diagnose({"tomato__leaf__early_blight": 0.6, "tomato__leaf__healthy": 0.2, "chilli__leaf__healthy": 0.2})
        self.assertEqual(d["cropId"], "tomato")
        self.assertEqual(d["diseaseId"], "tomato_early_blight")
        self.assertAlmostEqual(d["confidence"], 0.75)
        self.assertFalse(d["lowConfidence"])

    def test_little_mass_on_the_crop_still_answers_that_crop_and_is_never_confident(self):
        d = diagnose({"tomato__leaf__early_blight": 0.06, "tomato__leaf__healthy": 0.04, "bitter_gourd__leaf__healthy": 0.9})
        self.assertEqual(d["cropId"], "tomato")  # not bitter gourd
        self.assertEqual(d["diseaseId"], "tomato_early_blight")
        self.assertAlmostEqual(d["confidence"], 0.06)
        self.assertTrue(d["lowConfidence"])
        self.assertIn("does not look much like a tomato leaf", d["description"])
        self.assertTrue(all(a["diseaseId"] is None or a["diseaseId"].startswith("tomato_") for a in d["alternatives"]))

    def test_a_crop_the_model_does_not_know_is_classified_over_every_class(self):
        d = diagnose({"tomato__leaf__early_blight": 0.7, "chilli__leaf__healthy": 0.3}, crop="onion")
        self.assertEqual(d["cropId"], "tomato")
        self.assertIn("looks like a tomato leaf, not onion", d["description"])


if __name__ == "__main__":
    unittest.main()
