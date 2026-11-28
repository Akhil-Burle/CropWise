"""CPU checks with synthetic images; no dataset or pretrained weight downloads.

The full ViT-B/16 gets a real forward/backward pass. The end-to-end workflow uses a small torchvision ViT
to keep training, resume, scoring, prediction and backend parity checks fast.
"""
from __future__ import annotations

import contextlib
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import torch
from PIL import Image
from torchvision.models.vision_transformer import VisionTransformer

ML = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ML))
sys.path.insert(0, str(ML.parent / "backend"))

import run_cnn
import evaluate_run
from src.models import arch
from src.models.cnn import predict, score, train
from src.evaluation import calibrate, compare_runs, export, reliability
from cropwise_api.ml.base import LeafClassifier, MlError
from cropwise_api.ml.cnn import CnnLeafClassifier, default_checkpoint as cnn_checkpoint
from cropwise_api.ml.vit import VitLeafClassifier
from cropwise_api.ml.registry import build_leaf_classifier
from cropwise_api.config import Settings


def tiny_vit(*, weights=None):
    return VisionTransformer(image_size=224, patch_size=16, num_layers=1, num_heads=2,
                             hidden_dim=32, mlp_dim=64)


class VitArchitectureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.threads = torch.get_num_threads()
        torch.set_num_threads(2)

    @classmethod
    def tearDownClass(cls):
        torch.set_num_threads(cls.threads)

    def test_real_vit_forward_backward_and_optimizer_groups(self):
        model = arch.build_model("vit_b_16", 3)
        model.train()
        output = model(torch.randn(1, 3, 224, 224))
        self.assertEqual(tuple(output.shape), (1, 3))
        torch.nn.functional.cross_entropy(output, torch.tensor([1])).backward()
        self.assertGreater(model.encoder.layers[0].self_attention.in_proj_weight.grad.abs().sum().item(), 0)
        self.assertEqual(arch.classifier_out_features(model), 3)
        groups = train.param_groups(model, 3e-5, 0.05, 10)
        all_ids = [id(p) for g in groups for p in g["params"]]
        self.assertEqual(len(all_ids), len(set(all_ids)))
        self.assertEqual(set(all_ids), {id(p) for p in model.parameters()})
        no_decay = {id(model.class_token), id(model.encoder.pos_embedding)}
        head_ids = {id(p) for p in model.heads.head.parameters()}
        for group in groups:
            self.assertEqual({id(p) in head_ids for p in group["params"]}, {group["lr"] != 3e-5})
            if group["weight_decay"]:
                self.assertFalse(no_decay & {id(p) for p in group["params"]})

    def test_explicit_pretrained_weight_version(self):
        with mock.patch.object(arch.models, "vit_b_16", side_effect=tiny_vit) as builder:
            arch.build_model("vit_b_16", 2, pretrained=True)
            self.assertIs(builder.call_args.kwargs["weights"], arch.models.ViT_B_16_Weights.IMAGENET1K_V1)

    def test_defaults_and_invalid_resolution(self):
        args = train.parse_args("vit", [])
        self.assertEqual((args.arch, args.batch_size, args.eval_batch_size, args.ema), ("vit_b_16", 16, 16, 0))
        self.assertEqual(args.learning_rate, 3e-5)
        self.assertFalse(args.channels_last)
        for flags in (["--image-size", "256"], ["--channels-last"], ["--eval-batch-size", "0"],
                      ["--arch", "convnext_tiny"], ["--learning-rate", "0"]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                train.parse_args("vit", flags)

    def test_legacy_cnn_checkpoint_architecture(self):
        self.assertEqual(arch.arch_from_checkpoint({}), "efficientnet_b0")
        self.assertEqual(arch.model_family("torchvision.vit_b_16"), "vit")
        with self.assertRaises(ValueError):
            arch.arch_from_checkpoint({"architecture": "unexpected"})

    def test_legacy_cnn_backend_checkpoint_still_predicts_the_same_probabilities(self):
        model = arch.build_model("efficientnet_b0", 2).eval()
        labels = {"tomato__leaf__healthy": 0, "tomato__leaf__early_blight": 1}
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / "best.pt"
            # The first CNN checkpoint format has no architecture, size or temperature fields.
            torch.save({"state_dict": model.state_dict(), "class_to_idx": labels}, checkpoint)
            classifier = CnnLeafClassifier(checkpoint)
            image = Image.new("RGB", (300, 250), (10, 120, 30))
            with torch.inference_mode():
                expected = torch.softmax(model(classifier._transform(image).unsqueeze(0)), 1)[0].tolist()
            self.assertEqual(classifier.info.model_id, "efficientnet_b0")
            self.assertEqual(classifier.labels, list(labels))
            self.assertEqual(list(classifier.predict(image).values()), expected)


class RunnerTests(unittest.TestCase):
    def test_vit_runner_reuses_prepared_data_and_forwards_training_flags(self):
        with mock.patch.object(run_cnn, "prepared_release", return_value=("shared", Path("/prepared"))), \
             mock.patch.object(run_cnn, "command") as command:
            run_cnn.main("vit", ["--skip-install", "--skip-data-setup", "--", "--batch-size", "4"])
        cmd = list(map(str, command.call_args.args[0]))
        self.assertTrue(cmd[1].endswith("/models/vit/train.py"))
        self.assertEqual(cmd[cmd.index("--release") + 1], "shared")
        self.assertEqual(cmd[cmd.index("--batch-size") + 1], "4")
        self.assertNotIn("--", cmd)

    def test_standalone_bundle_skips_preparation(self):
        with mock.patch.object(run_cnn, "prepare_dataset") as prepare, mock.patch.object(run_cnn, "command") as command:
            run_cnn.main("vit", ["--skip-install", "--dataset-dir", "/bundle"])
        prepare.assert_not_called()
        self.assertIn(Path("/bundle"), command.call_args.args[0])


class VitWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.threads = torch.get_num_threads()
        torch.set_num_threads(2)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.data = cls.root / "bundle"
        cls.data.mkdir()
        cls.classes = {"tomato__leaf__healthy": 0, "tomato__leaf__early_blight": 1}
        (cls.data / "class_to_idx.json").write_text(json.dumps(cls.classes))
        (cls.data / "summary.json").write_text(json.dumps({"release_id": "toy"}))
        for split, count in (("train", 4), ("validation", 2), ("test", 2)):
            rows = []
            for i in range(count):
                image = cls.data / "imagefolder" / split / f"{i}.png"
                image.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (256, 224), (20 + i * 40, 120, 30)).save(image)
                rows.append({"image_id": f"{split}-{i}", "relative_path": image.relative_to(cls.data).as_posix(),
                             "label": list(cls.classes)[i % 2]})
            with (cls.data / f"{split}.csv").open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=["image_id", "relative_path", "label"])
                writer.writeheader()
                writer.writerows(rows)
        cls.run_dir = cls.root / "toy_vit_b_16"
        cls.flags = ["--release", "toy", "--dataset-dir", str(cls.data), "--output-dir", str(cls.run_dir),
                     "--epochs", "1", "--batch-size", "2", "--num-workers", "0", "--device", "cpu",
                     "--no-pretrained", "--mix-prob", "0"]
        with mock.patch.object(arch.models, "vit_b_16", side_effect=tiny_vit), contextlib.redirect_stdout(io.StringIO()):
            train.main("vit", cls.flags)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        torch.set_num_threads(cls.threads)

    def test_training_saves_metadata_checkpoints_and_all_split_outputs(self):
        run = json.loads((self.run_dir / "run.json").read_text())
        self.assertEqual(run["model_family"], "vit")
        self.assertEqual(run["architecture"], "torchvision.vit_b_16")
        self.assertEqual(run["class_to_idx"], self.classes)
        self.assertIsNone(run["weights"])
        self.assertEqual(run["manifest_sha256"]["test"], hashlib.sha256((self.data / "test.csv").read_bytes()).hexdigest())
        for name in ("best.pt", "last.pt", "history.csv", "predictions.csv", "validation_predictions.csv",
                     "per_class_metrics.csv", "validation_per_class_metrics.csv"):
            self.assertTrue((self.run_dir / name).is_file(), name)
        ckpt = torch.load(self.run_dir / "best.pt", weights_only=True)
        self.assertGreater(ckpt["temperature"], 0)

    def test_resume_reloads_without_pretrained_download_and_preserves_finished_history(self):
        with mock.patch.object(arch.models, "vit_b_16", side_effect=tiny_vit) as builder, \
             contextlib.redirect_stdout(io.StringIO()):
            train.main("vit", [*self.flags, "--resume"])
        self.assertIsNone(builder.call_args.kwargs["weights"])
        self.assertEqual(json.loads((self.run_dir / "run.json").read_text())["epochs_completed"], 1)

    def test_scoring_prediction_and_backend_use_the_same_checkpoint_and_probabilities(self):
        args = ["score.py", "--run-dir", str(self.run_dir), "--dataset-dir", str(self.data), "--device", "cpu",
                "--batch-size", "1", "--workers", "0", "--latency-images", "1", "--latency-warmup", "0"]
        with mock.patch.object(arch.models, "vit_b_16", side_effect=tiny_vit), \
             mock.patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()):
            score.main()
            classifier = build_leaf_classifier(Settings(leaf_model="vit", leaf_checkpoint=str(self.run_dir / "best.pt")))
            self.assertIsInstance(classifier, LeafClassifier)
            self.assertIsInstance(classifier, VitLeafClassifier)
            with Image.open(self.data / "imagefolder/test/0.png") as image:
                probs = classifier.predict(image)
            self.assertAlmostEqual(sum(probs.values()), 1.0, places=6)
            self.assertEqual(classifier.info.model_id, "vit_b_16")
            self.assertEqual(classifier.info.run_id, self.run_dir.name)
            with (self.run_dir / "scored_test.csv").open() as stream:
                row = next(csv.DictReader(stream))
            self.assertEqual(row["predicted_label"], max(probs, key=probs.get))
            self.assertAlmostEqual(float(row["predicted_score"]), max(probs.values()), places=5)
            predict.main("vit", [str(self.data / "imagefolder/test/0.png"), "--checkpoint", str(self.run_dir / "best.pt"),
                                 "--topk", "5"])
        timing = json.loads((self.run_dir / "timing_test.json").read_text())
        self.assertEqual((timing["batch_size"], timing["images_timed"]), (1, 1))

    def test_cnn_adapter_refuses_vit_weights_and_missing_vit_never_falls_back(self):
        with self.assertRaisesRegex(MlError, "Unsupported CNN"):
            CnnLeafClassifier(self.run_dir / "best.pt")
        with self.assertRaisesRegex(MlError, "ViT checkpoint not found"):
            VitLeafClassifier(self.root / "missing.pt")
        self.assertIn("convnext_tiny", str(cnn_checkpoint(ML.parent)))

    def test_changed_manifest_is_rejected(self):
        import shutil
        moved = self.root / "changed_bundle"
        shutil.copytree(self.data, moved)
        with (moved / "test.csv").open("a") as stream:
            stream.write("\n")
        with mock.patch.object(sys, "argv", ["score.py", "--run-dir", str(self.run_dir), "--dataset-dir", str(moved)]):
            with self.assertRaisesRegex(SystemExit, "Manifest changed"):
                score.main()

    def test_evaluation_exports_vit_and_compares_with_cnn_without_touching_backend(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_ml = Path(tmp)
            results = fake_ml / "results"
            results.mkdir()
            for name in ("comparison.csv", "predictions.csv", "per_class_metrics.csv"):
                with (ML / "results" / name).open() as source:
                    (results / name).write_text(source.readline())

            def execute(*command):
                module = {"score.py": score, "calibrate.py": calibrate, "reliability.py": reliability,
                          "export.py": export}[Path(command[1]).name]
                with mock.patch.object(sys, "argv", list(map(str, command[1:]))):
                    module.main()

            backend_table = ML.parent / "backend/cropwise_api/advisory/data/class_reliability.json"
            original_table = backend_table.read_bytes()
            with mock.patch.object(arch.models, "vit_b_16", side_effect=tiny_vit), \
                 mock.patch.object(evaluate_run, "run", side_effect=execute), \
                 mock.patch.object(export, "RESULTS", results), mock.patch.object(reliability, "ML", fake_ml), \
                 contextlib.redirect_stdout(io.StringIO()):
                evaluate_run.main(["--run-dir", str(self.run_dir), "--no-backend", "--dataset-dir", str(self.data),
                                   "--device", "cpu", "--batch-size", "1", "--workers", "0"])
            self.assertEqual(original_table, backend_table.read_bytes())
            with (results / "comparison.csv").open() as stream:
                summary = list(csv.DictReader(stream))
            self.assertEqual(len(summary), 1)
            self.assertEqual(summary[0]["model_id"], "vit")
            table = json.loads((results / "metadata" / f"vit_{self.run_dir.name}_class_reliability.json").read_text())
            self.assertEqual(table["model_id"], "vit")
            with (results / "predictions.csv").open() as stream:
                reader = csv.DictReader(stream)
                fields, rows = reader.fieldnames, list(reader)
            with (results / "predictions.csv").open("a", newline="") as stream:
                csv.DictWriter(stream, fieldnames=fields).writerows({**r, "model_id": "cnn"} for r in rows)
            # Identical run names across families must still select distinct rows by model_id.
            with mock.patch.object(compare_runs, "RESULTS", results), contextlib.redirect_stdout(io.StringIO()), \
                 mock.patch.object(sys, "argv", ["compare_runs.py", "--model-a", "cnn", "--model-b", "vit",
                     "--a", self.run_dir.name, "--b", self.run_dir.name, "--bootstrap", "5",
                     "--class-map", str(self.data / "class_to_idx.json")]):
                compare_runs.main()
            reports = list((results / "comparisons").glob("cnn_vs_vit_*.json"))
            self.assertEqual(len(reports), 1)
            report = json.loads(reports[0].read_text())
            self.assertEqual((report["model_a"], report["model_b"]), ("cnn", "vit"))
            self.assertEqual(report["images"], 2)
            self.assertEqual(report["difference_b_minus_a"]["macro_f1"], 0.0)


if __name__ == "__main__":
    unittest.main()
