"""Run: python -m unittest ml/src/evaluation/test_export.py  (or pytest)"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from export import per_class, summary  # noqa: E402

CLASSES = ["a", "b", "c"]


def rows(pairs):
    return [{"true_label": t, "predicted_label": p} for t, p in pairs]


class MetricsTest(unittest.TestCase):
    def test_perfect(self):
        m, _ = summary(rows([("a", "a"), ("b", "b"), ("c", "c")]), CLASSES)
        self.assertEqual(m["accuracy"], 1.0)
        self.assertEqual(m["macro_f1"], 1.0)

    def test_one_error_hand_checked(self):
        data = rows([("a", "a"), ("a", "b"), ("b", "b"), ("c", "c")])
        m, pc = summary(data, CLASSES)
        self.assertAlmostEqual(m["accuracy"], 0.75)
        self.assertAlmostEqual(pc["a"]["recall"], 0.5)
        self.assertAlmostEqual(pc["b"]["precision"], 0.5)
        self.assertEqual(pc["a"]["support"], 2)

    def test_class_without_images_counts_as_zero(self):
        m, pc = summary(rows([("a", "a"), ("b", "b")]), CLASSES)
        self.assertEqual(pc["c"]["f1"], 0.0)
        self.assertAlmostEqual(m["macro_f1"], 2 / 3)


if __name__ == "__main__":
    unittest.main()
