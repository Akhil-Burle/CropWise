"""Run with the ML environment (needs numpy and matplotlib): ml/.venv/bin/python -m unittest ml/src/evaluation/test_figures.py"""
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

try:
    import numpy as np
    import matplotlib  # noqa: F401
except ImportError:  # the other evaluation tests are standard-library only
    raise unittest.SkipTest("numpy and matplotlib are not installed; run with ml/.venv/bin/python")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figures  # noqa: E402


class HelperTests(unittest.TestCase):
    def test_reliability_bins_group_by_confidence_and_skip_empty_bins(self):
        scores = [0.05, 0.08, 0.95, 0.99, 1.0]
        correct = [0, 1, 1, 1, 0]
        bins = figures.reliability_bins(scores, correct, n_bins=10)
        self.assertEqual([b[0] for b in bins], [2, 3])  # a score of exactly 1.0 falls in the last bin
        self.assertAlmostEqual(bins[0][1], 0.065)
        self.assertAlmostEqual(bins[0][2], 0.5)
        self.assertAlmostEqual(bins[1][2], 2 / 3)

    def test_crop_blocks_find_runs_of_one_crop(self):
        labels = ["a__leaf__x", "a__leaf__y", "b__leaf__x", "c__leaf__x", "c__leaf__y", "c__leaf__z"]
        self.assertEqual(figures.crop_blocks(labels), [("a", 0, 2), ("b", 2, 3), ("c", 3, 6)])

    def test_top_confusions_ignore_the_diagonal_and_sort_by_count(self):
        labels = ["a__leaf__x", "a__leaf__y", "b__leaf__z"]
        matrix = np.array([[50, 3, 0], [7, 40, 1], [0, 0, 9]])
        self.assertEqual(figures.top_confusions(labels, matrix, 5),
                         [("a__leaf__y", "a__leaf__x", 7), ("a__leaf__x", "a__leaf__y", 3), ("a__leaf__y", "b__leaf__z", 1)])

    def test_pretty_names_read_naturally(self):
        self.assertEqual(figures.pretty("malabar_spinach__leaf__pest_damage_unspecified"), "malabar spinach · pest damage")


class DrawingTests(unittest.TestCase):
    def test_a_figure_with_a_missing_input_is_skipped_not_fatal(self):
        with unittest.mock.patch.object(figures, "RESULTS", Path("/nonexistent")), \
             unittest.mock.patch.object(figures.sys, "argv", ["figures.py", "--only", "training"]):
            self.assertEqual(figures.main(), 0)

    def test_the_figure_files_are_written_for_the_requested_formats(self):
        with tempfile.TemporaryDirectory() as tmp, unittest.mock.patch.object(figures, "FIGURES", Path(tmp)):
            fig, ax = figures.plt.subplots()
            ax.plot([0, 1], [0, 1])
            figures.save(fig, "demo", ["png", "pdf"])
            self.assertTrue((Path(tmp) / "demo.png").stat().st_size > 1000)
            self.assertTrue((Path(tmp) / "demo.pdf").stat().st_size > 500)


if __name__ == "__main__":
    unittest.main()
