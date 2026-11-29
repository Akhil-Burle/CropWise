"""ml/.venv/bin/python -m unittest ml/src/evaluation/test_multi_photo.py"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

ML = Path(__file__).resolve().parents[2]
if str(ML) not in sys.path:
    sys.path.insert(0, str(ML))

from src.evaluation.ensemble import crop_index  # noqa: E402
from src.evaluation.multi_photo import simulate  # noqa: E402

CLASSES = ["tomato__leaf__a", "tomato__leaf__b", "potato__leaf__a"]


class MultiPhotoTests(unittest.TestCase):
    def test_averaging_fixes_a_photo_that_is_slightly_wrong(self) -> None:
        # four photos of class 0: three clearly right, one slightly wrong. Alone 3/4 right; averaged with others, all right.
        probs = np.array([[0.9, 0.1, 0.0], [0.9, 0.1, 0.0], [0.9, 0.1, 0.0], [0.45, 0.55, 0.0]])
        labels = np.zeros(4, dtype=np.int64)
        class_crop, _ = crop_index(CLASSES)
        rng = np.random.default_rng(0)
        one = simulate(probs, labels, [""] * 4, class_crop, 1, 1, rng)
        two = simulate(probs, labels, [""] * 4, class_crop, 2, 10, rng)
        self.assertAlmostEqual(one["accuracy_crop_given"], 0.75)
        self.assertAlmostEqual(two["accuracy_crop_given"], 1.0)
        self.assertLess(two["photos_agree_share"], 1.0)  # the wrong photo alone disagrees

    def test_extra_photos_avoid_the_same_capture_group(self) -> None:
        probs = np.array([[0.9, 0.1, 0.0], [0.1, 0.9, 0.0], [0.9, 0.1, 0.0]])
        labels = np.zeros(3, dtype=np.int64)
        class_crop, _ = crop_index(CLASSES)
        # photos 0 and 1 are the same capture group: photo 0's partner must be photo 2
        r = simulate(probs, labels, ["g", "g", "h"], class_crop, 2, 5, np.random.default_rng(1))
        self.assertEqual(r["photos_scored"], 3)


if __name__ == "__main__":
    unittest.main()
