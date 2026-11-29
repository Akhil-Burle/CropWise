"""Tests for the training helpers (CPU only, no dataset needed).  Run from the repository root:
  ml/.venv/bin/python -m unittest discover -s ml/src/models/cnn -p 'test_*.py'
"""
import contextlib
import io
import sys
import unittest
import unittest.mock
from argparse import Namespace
from pathlib import Path

import torch
from torch import nn

ML = Path(__file__).resolve().parents[3]
if str(ML) not in sys.path:
    sys.path.insert(0, str(ML))
from src.models.cnn.arch import ARCHS, arch_from_checkpoint, build_model, classifier_out_features  # noqa: E402
from src.models.cnn.temperature import temperature_from_logits  # noqa: E402
from src.models.cnn import train as train_module  # noqa: E402
from src.models.cnn.train import Ema, param_groups, resume_signature  # noqa: E402


class ArchTests(unittest.TestCase):
    def test_every_backbone_builds_with_the_requested_head_and_round_trips(self):
        for name in ARCHS:
            model = build_model(name, 7)
            self.assertEqual(classifier_out_features(model), 7, name)
            ckpt = {"architecture": f"torchvision.{name}", "state_dict": model.state_dict()}
            rebuilt = build_model(arch_from_checkpoint(ckpt), 7)
            rebuilt.load_state_dict(ckpt["state_dict"])  # strict: names and shapes must match

    def test_first_run_checkpoints_without_an_architecture_field_mean_efficientnet_b0(self):
        self.assertEqual(arch_from_checkpoint({}), "efficientnet_b0")

    def test_unknown_architecture_is_rejected(self):
        with self.assertRaises(ValueError):
            arch_from_checkpoint({"architecture": "torchvision.resnet50"})


class ParamGroupTests(unittest.TestCase):
    def test_every_parameter_is_in_exactly_one_group_and_norms_and_biases_skip_decay(self):
        for name in ("efficientnet_b0", "convnext_tiny"):
            model = build_model(name, 5)
            groups = param_groups(model, 1e-4, 0.05, head_lr_mult=10)
            ids = [id(p) for g in groups for p in g["params"]]
            self.assertEqual(len(ids), len(set(ids)), name)
            self.assertEqual(set(ids), {id(p) for p in model.parameters()}, name)
            no_decay = {id(p) for n, p in model.named_parameters() if p.ndim <= 1 or "layer_scale" in n}
            for g in groups:
                decayed = g["weight_decay"] > 0
                self.assertTrue(all((id(p) not in no_decay) == decayed for p in g["params"]), name)
            head = {id(p) for p in model.classifier[-1].parameters()}
            for g in groups:
                in_head = {id(p) in head for p in g["params"]}
                self.assertEqual(len(in_head), 1, "a group must not mix head and body parameters")
                self.assertAlmostEqual(g["lr"], 1e-3 if in_head == {True} else 1e-4)
            self.assertEqual(groups[0]["lr"], 1e-4)  # group 0 is the body: schedulers log it

    def test_head_multiplier_of_one_keeps_one_learning_rate(self):
        groups = param_groups(build_model("efficientnet_b0", 5), 1e-4, 0.05, head_lr_mult=1.0)
        self.assertEqual({g["lr"] for g in groups}, {1e-4})


class EmaTests(unittest.TestCase):
    def test_average_moves_towards_the_model_and_tracks_batchnorm_buffers(self):
        model = nn.Sequential(nn.Linear(3, 3), nn.BatchNorm1d(3))
        ema = Ema(model, decay=0.9)
        start = ema.module[0].weight.clone()
        with torch.no_grad():
            model[0].weight.add_(1.0)
            model[1].running_mean.add_(2.0)
            model[1].num_batches_tracked += 5
        for _ in range(50):
            ema.update(model)
        self.assertGreater((ema.module[0].weight - start).mean().item(), 0.9)  # has caught up with +1.0
        self.assertTrue(torch.allclose(ema.module[1].running_mean, model[1].running_mean, atol=0.05))
        self.assertEqual(int(ema.module[1].num_batches_tracked), 5)
        self.assertFalse(any(p.requires_grad for p in ema.module.parameters()))

    def test_first_updates_are_not_stuck_on_the_starting_weights(self):
        model = nn.Linear(2, 2)
        ema = Ema(model, decay=0.999)
        with torch.no_grad():
            model.weight.fill_(1.0)
        ema.update(model)
        self.assertGreater(ema.module.weight.mean().item(), 0.05)

    def test_state_round_trip_keeps_updating_the_same_tensors(self):
        model = nn.Linear(2, 2)
        ema = Ema(model, decay=0.9)
        ema.update(model)
        other = Ema(nn.Linear(2, 2), decay=0.9)
        other.load_state_dict(ema.state_dict())
        self.assertEqual(other.steps, 1)
        self.assertTrue(torch.equal(other.module.weight, ema.module.weight))
        with torch.no_grad():
            model.weight.add_(1.0)
        other.update(model)
        self.assertEqual(other.steps, 2)


class TemperatureTests(unittest.TestCase):
    def _calibrated_logits(self, n=6000, classes=10):
        g = torch.Generator().manual_seed(0)
        z = torch.randn(n, classes, generator=g) * 3
        labels = torch.multinomial(torch.softmax(z, 1), 1, generator=g).squeeze(1)  # the model is right at its own rate
        return z, labels

    def test_recovers_the_scale_of_an_underconfident_model(self):
        z, y = self._calibrated_logits()
        fit = temperature_from_logits(z * 0.5, y)  # logits shrunk to half: scores too flat
        self.assertAlmostEqual(fit["temperature"], 0.5, delta=0.06)
        self.assertLess(fit["nll_after"], fit["nll_before"])

    def test_recovers_the_scale_of_an_overconfident_model(self):
        z, y = self._calibrated_logits()
        self.assertAlmostEqual(temperature_from_logits(z * 2.0, y)["temperature"], 2.0, delta=0.2)

    def test_accepts_logits_gathered_under_inference_mode(self):
        z, y = self._calibrated_logits(n=500)
        with torch.inference_mode():
            z_inf = z * 0.5  # an inference tensor, like the ones collect_logits returns
        self.assertTrue(z_inf.is_inference())
        self.assertAlmostEqual(temperature_from_logits(z_inf, y)["temperature"], 0.5, delta=0.15)

    def test_scaling_never_changes_the_predicted_class(self):
        z, y = self._calibrated_logits(n=500)
        t = temperature_from_logits(z * 0.5, y)["temperature"]
        self.assertTrue(torch.equal((z / t).argmax(1), z.argmax(1)))

    def test_already_calibrated_logits_give_about_one(self):
        z, y = self._calibrated_logits()
        self.assertAlmostEqual(temperature_from_logits(z, y)["temperature"], 1.0, delta=0.08)


class DefaultsTests(unittest.TestCase):
    def parse(self, *argv):
        with unittest.mock.patch.object(sys, "argv", ["train.py", *argv]):
            return train_module.parse_args()

    def test_a_bare_command_is_the_final_recipe(self):
        a = self.parse()
        self.assertEqual((a.arch, a.scheduler, a.augment, a.class_weights), ("convnext_tiny", "cosine", "strong", "sqrt_inverse"))
        self.assertEqual((a.max_per_class, a.ema, a.mix_prob, a.label_smoothing, a.head_lr_mult), (0, 0.999, 0.25, 0.1, 10.0))
        self.assertEqual((a.epochs, a.batch_size, a.weight_decay, a.learning_rate), (8, 32, 0.05, 1e-4))

    def test_cosine_never_stops_early_but_plateau_still_does(self):
        self.assertGreater(self.parse().patience, self.parse().epochs)
        self.assertEqual(self.parse("--scheduler", "plateau").patience, 5)
        self.assertEqual(self.parse("--scheduler", "plateau", "--patience", "3").patience, 3)

    def test_first_run_recipe_can_still_be_requested(self):
        a = self.parse("--arch", "efficientnet_b0", "--ema", "0", "--mix-prob", "0", "--max-per-class", "0",
                       "--class-weights", "none", "--label-smoothing", "0", "--augment", "standard",
                       "--scheduler", "plateau", "--head-lr-mult", "1", "--weight-decay", "1e-4")
        self.assertEqual((a.ema, a.mix_prob, a.max_per_class, a.label_smoothing), (0, 0, 0, 0))

    def test_bad_values_are_rejected(self):
        for bad in (["--ema", "1.5"], ["--mix-prob", "2"], ["--max-per-class", "-1"], ["--head-lr-mult", "0"]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                self.parse(*bad)


class ResumeSignatureTests(unittest.TestCase):
    def test_changing_a_training_argument_changes_the_signature(self):
        base = dict(arch="convnext_tiny", image_size=224, batch_size=32, learning_rate=1e-4, weight_decay=0.05,
                    head_lr_mult=10.0, epochs=12, scheduler="cosine", augment="strong", class_weights="sqrt_inverse", max_per_class=0,
                    label_smoothing=0.1, ema=0.999, mix_prob=0.25, seed=42, release="x",
                    field_sources=[], field_repeat=1, lab_sources=[], lab_background_p=0.0)
        self.assertEqual(resume_signature(Namespace(**base)), resume_signature(Namespace(**base)))
        for key, value in (("epochs", 20), ("learning_rate", 3e-4), ("arch", "efficientnet_b0"), ("max_per_class", 400),
                           ("field_repeat", 3), ("lab_background_p", 0.5), ("field_sources", ["plantdoc_v1"])):
            self.assertNotEqual(resume_signature(Namespace(**base)), resume_signature(Namespace(**{**base, key: value})))


if __name__ == "__main__":
    unittest.main()
