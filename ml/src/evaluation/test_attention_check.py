"""ml/.venv/bin/python -m unittest ml/src/evaluation/test_attention_check.py"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

ML = Path(__file__).resolve().parents[2]
if str(ML) not in sys.path:
    sys.path.insert(0, str(ML))

from src.evaluation.attention_check import auc, auc_ci  # noqa: E402


class AucTests(unittest.TestCase):
    def test_perfect_chance_and_reversed(self) -> None:
        wrong = np.array([True, True, False, False])
        self.assertEqual(auc(np.array([0.9, 0.8, 0.2, 0.1]), wrong), 1.0)
        self.assertEqual(auc(np.array([0.1, 0.2, 0.8, 0.9]), wrong), 0.0)
        self.assertEqual(auc(np.array([0.5, 0.5, 0.5, 0.5]), wrong), 0.5)  # ties count half

    def test_needs_both_kinds(self) -> None:
        self.assertTrue(np.isnan(auc(np.array([0.1, 0.2]), np.array([True, True]))))

    def test_interval_surrounds_the_estimate_and_is_wide_for_noise(self) -> None:
        rng = np.random.default_rng(1)
        score = rng.random(300)
        wrong = rng.random(300) < 0.3  # unrelated to the score
        lo, hi = auc_ci(score, wrong, draws=200)
        self.assertLess(lo, 0.5)
        self.assertGreater(hi, 0.5)


if __name__ == "__main__":
    unittest.main()
