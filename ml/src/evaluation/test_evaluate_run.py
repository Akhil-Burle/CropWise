import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ML = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ML))
import evaluate_run  # noqa: E402


class EvaluateRunTests(unittest.TestCase):
    def _run(self, calibration, extra=(), metadata=None):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            (run_dir / "best.pt").write_bytes(b"x")
            (run_dir / "run.json").write_text(json.dumps(metadata or {}))
            (run_dir / "calibration_validation.json").write_text(json.dumps(calibration))
            with mock.patch.object(evaluate_run.subprocess, "run") as sub:
                evaluate_run.main(["--run-dir", str(run_dir), *extra])
            return [[Path(a).name for a in call.args[0]] for call in sub.call_args_list]

    def test_steps_run_in_order_and_the_validation_threshold_reaches_the_export(self):
        calls = self._run({"lowest_threshold_reaching_target": {"threshold": 0.66}})
        self.assertEqual([c[1] for c in calls],
                         ["score.py", "score.py", "calibrate.py", "reliability.py", "export.py"])
        self.assertEqual([c[c.index("--split") + 1] for c in calls[:2]], ["validation", "test"])
        self.assertIn("--backend", calls[3])
        self.assertEqual(calls[4][calls[4].index("--reject-below") + 1], "0.66")

    def test_no_backend_leaves_the_api_table_alone(self):
        calls = self._run({"lowest_threshold_reaching_target": {"threshold": 0.7}}, ["--no-backend"])
        self.assertNotIn("--backend", calls[3])
        self.assertNotIn("--decisions", calls[3])

    def test_falls_back_to_the_app_threshold_when_no_threshold_reaches_the_target(self):
        calls = self._run({"lowest_threshold_reaching_target": None})
        self.assertEqual(calls[4][calls[4].index("--reject-below") + 1], "0.7")

    def test_refuses_an_unfinished_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit):
                evaluate_run.main(["--run-dir", tmp])

    def test_vit_is_scored_and_exported_as_vit_with_no_backend_changes(self):
        calls = self._run({"lowest_threshold_reaching_target": {"threshold": 0.6}},
                          ["--no-backend", "--dataset-dir", "/bundle", "--batch-size", "4"],
                          {"model_family": "vit", "architecture": "torchvision.vit_b_16"})
        for c in calls[:2]:
            self.assertEqual(c[c.index("--batch-size") + 1], "4")
            self.assertEqual(c[c.index("--dataset-dir") + 1], "bundle")
        for c in calls[3:]:
            self.assertEqual(c[c.index("--model") + 1], "vit")
        self.assertNotIn("--backend", calls[3])

    def test_family_override_cannot_mislabel_results(self):
        with self.assertRaises(SystemExit):
            self._run({}, ["--model", "cnn"], {"model_family": "vit"})


if __name__ == "__main__":
    unittest.main()
