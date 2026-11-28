"""Which leaf model the API builds. Torch is not needed: the classifiers are replaced by recorders."""

from __future__ import annotations

import dataclasses
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cropwise_api.config import REPO_ROOT, Settings  # noqa: E402
from cropwise_api.ml import cnn, registry  # noqa: E402
from cropwise_api.ml.base import MlError  # noqa: E402


class Recorder:
    def __init__(self, path, device):
        self.path, self.device = Path(path), device


class LeafModelChoiceTests(unittest.TestCase):
    def build(self, **overrides):
        settings = dataclasses.replace(Settings(), **{"leaf_checkpoint": "", "leaf_serving": "", **overrides})
        with mock.patch.object(cnn, "CnnLeafClassifier", type("Single", (Recorder,), {})), \
             mock.patch.object(cnn, "EnsembleLeafClassifier", type("Served", (Recorder,), {})):
            return registry.build_leaf_classifier(settings)

    def test_default_is_the_serving_config_chosen_on_validation(self):
        model = self.build()
        self.assertEqual(type(model).__name__, "Served")
        self.assertEqual(model.path, REPO_ROOT / "ml/configs/cnn_serving.json")

    def test_a_single_checkpoint_override_wins(self):
        model = self.build(leaf_checkpoint="/tmp/some/best.pt")
        self.assertEqual(type(model).__name__, "Single")
        self.assertEqual(model.path, Path("/tmp/some/best.pt"))

    def test_a_missing_explicit_serving_config_is_an_error_not_a_silent_fallback(self):
        with self.assertRaises(MlError):
            self.build(leaf_serving="/tmp/does-not-exist.json")

    def test_without_any_config_run_2_alone_is_served(self):
        with mock.patch.object(cnn, "default_serving_config", lambda root: Path("/tmp/no-such-config.json")):
            model = self.build()
        self.assertEqual(type(model).__name__, "Single")
        self.assertEqual(model.path.parent.name, "d053c9012200c857_convnext_tiny")


class ServingConfigTests(unittest.TestCase):
    def test_tracked_config_names_run_2_and_was_chosen_on_validation(self):
        cfg = json.loads((REPO_ROOT / "ml/configs/cnn_serving.json").read_text())
        self.assertEqual(list(cfg["weights"]), ["d053c9012200c857_convnext_tiny"])
        self.assertEqual(cfg["selected_on"], "validation")
        for views in cfg["views"].values():
            for view in views:
                size, flip = view.split(":")
                self.assertGreater(int(size), 0)
                self.assertIn(flip, ("none", "h", "v", "hv"))

    def test_the_installed_reliability_table_describes_the_served_config(self):
        cfg = json.loads((REPO_ROOT / "ml/configs/cnn_serving.json").read_text())
        table = json.loads((REPO_ROOT / "backend/cropwise_api/advisory/data/class_reliability.json").read_text())
        self.assertEqual(table["run_id"], cfg["name"])


if __name__ == "__main__":
    unittest.main()
