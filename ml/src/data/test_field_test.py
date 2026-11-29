import csv
import json
import sys
import unittest
from pathlib import Path
import numpy as np

ML = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ML))
from src.data.field_test import nearest_distance, popcount64  # noqa: E402


class HashDistance(unittest.TestCase):
    def test_popcount(self):
        self.assertEqual(popcount64(np.array([0, 1, 3, 2**63, 2**64 - 1], dtype=np.uint64)).tolist(), [0, 1, 2, 1, 64])

    def test_nearest_distance(self):
        known = np.array([0b1111, 0b0], dtype=np.uint64)
        self.assertEqual(nearest_distance(0b0111, known), 1)
        self.assertEqual(nearest_distance(5, np.array([], dtype=np.uint64)), 64)


class Mapping(unittest.TestCase):
    def test_admitted_labels_are_served_classes(self):
        serving = json.loads((ML / "configs/cnn_serving.json").read_text())
        with (ML / "results/per_class_metrics.csv").open(newline="") as f:
            classes = {r["class_label"] for r in csv.DictReader(f)}
        self.assertEqual(len(classes), 105)
        with (ML / "configs/field_test_mapping.csv").open(newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertTrue(rows)
        for r in rows:
            if r["admit"] == "yes":
                self.assertIn(r["label"], classes, r["source_label"])
                self.assertNotIn(r["label"].split("__")[0], serving["excluded_crops"])
            else:
                self.assertEqual(r["label"], "", r["source_label"])


if __name__ == "__main__":
    unittest.main()
