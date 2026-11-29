import sys
import unittest
from pathlib import Path
import numpy as np

ML = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ML))
from src.evaluation.photo_conditions import judge, plain_border, stats_from_rgb  # noqa: E402


class SameRulesAsTheApp(unittest.TestCase):
    """The cases of app/src/test/production.test.jsx ('photo check'), so the Python copy cannot drift from quality.ts."""

    def test_thresholds(self):
        self.assertEqual(judge({"mean": 245, "std": 30, "sharpness": 400, "shortSide": 1200}), ["bright"])
        self.assertEqual(judge({"mean": 210, "std": 8, "sharpness": 400, "shortSide": 1200}), ["bright"])
        self.assertEqual(judge({"mean": 150, "std": 40, "sharpness": 400, "shortSide": 160}), ["small"])
        self.assertEqual(len(judge({"mean": 248, "std": 5, "sharpness": 2, "shortSide": 100})), 2)
        self.assertEqual(judge({"mean": 40, "std": 10, "sharpness": 2, "shortSide": 1200}), ["dark"])  # dark, not also blurry

    def test_a_smooth_ramp_is_blurry_and_texture_is_sharp(self):
        x = np.tile(120 + np.arange(64) / 8, (64, 1))
        ramp = np.stack([x, x, x], axis=-1)
        self.assertEqual(judge(stats_from_rgb(ramp, 1200)), ["blurry"])
        noise = np.random.default_rng(0).integers(60, 200, (64, 64, 3))
        self.assertEqual(judge(stats_from_rgb(noise, 1200)), [])


class Background(unittest.TestCase):
    def test_plain_and_busy(self):
        plain = np.full((100, 100, 3), 128, dtype=np.uint8)
        plain[30:70, 30:70] = (40, 120, 40)
        self.assertTrue(plain_border(plain))
        busy = np.random.default_rng(1).integers(0, 255, (100, 100, 3), dtype=np.uint8)
        self.assertFalse(plain_border(busy))


if __name__ == "__main__":
    unittest.main()
