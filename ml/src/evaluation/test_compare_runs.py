import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_runs import compare, macro, mcnemar_exact  # noqa: E402

CLASSES = ["a", "b", "c"]


def runs(rows):
    """rows: (image_id, true, pred_A, pred_B) → the two dicts compare() takes."""
    a = {i: {"true_label": t, "predicted_label": pa, "split_id": "s"} for i, t, pa, _ in rows}
    b = {i: {"true_label": t, "predicted_label": pb, "split_id": "s"} for i, t, _, pb in rows}
    return a, b


class MacroTests(unittest.TestCase):
    def test_macro_counts_every_class_even_without_images(self):
        m = macro(["a", "a", "b"], ["a", "b", "b"], CLASSES)
        self.assertAlmostEqual(m["accuracy"], 2 / 3)
        # a: P 1, R .5 → F1 2/3; b: P .5, R 1 → 2/3; c: no images, no predictions → 0
        self.assertAlmostEqual(m["macro_f1"], (2 / 3 + 2 / 3 + 0) / 3)
        self.assertEqual(m["per_class"]["c"]["support"], 0)


class McNemarTests(unittest.TestCase):
    def test_symmetric_disagreement_is_not_significant(self):
        self.assertEqual(mcnemar_exact(5, 5), 1.0)
        self.assertEqual(mcnemar_exact(0, 0), 1.0)

    def test_known_value(self):
        # 10 discordant pairs, all one way: 2 * 0.5**10
        self.assertAlmostEqual(mcnemar_exact(10, 0), 2 / 1024)
        self.assertAlmostEqual(mcnemar_exact(0, 10), 2 / 1024)


class CompareTests(unittest.TestCase):
    def test_paired_counts_differences_and_intervals(self):
        rows = [(f"i{n}", "a", "a", "a") for n in range(20)] + [("x1", "b", "a", "b"), ("x2", "c", "a", "c"), ("x3", "b", "b", "a")]
        a, b = runs(rows)
        r = compare(a, b, CLASSES, rounds=200, seed=1)
        self.assertEqual(r["mcnemar"]["only_b_right"], 2)
        self.assertEqual(r["mcnemar"]["only_a_right"], 1)
        self.assertEqual(r["errors"], {"a": 2, "b": 1})
        self.assertAlmostEqual(r["difference_b_minus_a"]["accuracy"], 1 / 23)
        lo, hi = r["bootstrap_95"]["diff_accuracy"]
        self.assertLessEqual(lo, r["difference_b_minus_a"]["accuracy"])
        self.assertGreaterEqual(hi, r["difference_b_minus_a"]["accuracy"])

    def test_identical_runs_have_a_zero_interval(self):
        a, b = runs([(f"i{n}", "a" if n % 2 else "b", "a", "a") for n in range(10)])
        r = compare(a, b, CLASSES, rounds=50, seed=1)
        self.assertEqual(r["bootstrap_95"]["diff_macro_f1"], [0.0, 0.0])

    def test_refuses_different_images_or_labels(self):
        a, b = runs([("i1", "a", "a", "a")])
        with self.assertRaises(SystemExit):
            compare(a, {**b, "extra": b["i1"]}, CLASSES, rounds=0, seed=1)
        b["i1"] = {**b["i1"], "true_label": "b"}
        with self.assertRaises(SystemExit):
            compare(a, b, CLASSES, rounds=0, seed=1)


if __name__ == "__main__":
    unittest.main()
