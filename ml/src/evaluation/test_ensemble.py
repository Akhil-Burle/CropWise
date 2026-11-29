"""Run with the ML environment (needs numpy):  ml/.venv/bin/python -m unittest ml/src/evaluation/test_ensemble.py"""
import sys
import unittest
import unittest.mock
from pathlib import Path

try:
    import numpy as np
except ImportError:  # the other evaluation tests are standard-library only
    raise unittest.SkipTest("numpy is not installed; run with ml/.venv/bin/python")

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "data"))
from ensemble import combine, crop_given, crop_index, fit_temperature, metrics, model_probs, softmax  # noqa: E402
from oof import assign_folds, confident_errors  # noqa: E402

CLASSES = ["a__leaf__healthy", "a__leaf__spot", "b__leaf__healthy", "b__leaf__rust"]


def data(views, logits, t=1.0):
    return {"views": views, "logits": np.asarray(logits, dtype=np.float32), "temperature": t}


class EnsembleTests(unittest.TestCase):
    def test_views_are_averaged_as_probabilities(self):
        d = data(["224:none", "224:h"], [[[2.0, 0, 0, 0]], [[0, 2.0, 0, 0]]])
        p = model_probs(d, ["224:none", "224:h"])
        self.assertAlmostEqual(p[0, 0], p[0, 1])
        self.assertAlmostEqual(p.sum(), 1.0)
        with self.assertRaises(SystemExit):
            model_probs(d, ["288:none"])

    def test_models_are_weighted(self):
        a = data(["224:none"], [[[5.0, 0, 0, 0]]])
        b = data(["224:none"], [[[0, 5.0, 0, 0]]])
        cfg = {"weights": {"A": 0.2, "B": 0.8}, "views": {"A": ["224:none"], "B": ["224:none"]}}
        p = combine({"A": a, "B": b}, cfg)
        self.assertGreater(p[0, 1], p[0, 0])
        self.assertAlmostEqual(p.sum(), 1.0)

    def test_crop_given_matches_the_backend_rule(self):
        idx, crops = crop_index(CLASSES)
        self.assertEqual(crops, ["a", "b"])
        # photo of crop a: most mass on crop b, but a still holds 30% → choose within a
        probs = np.array([[0.10, 0.20, 0.30, 0.40]])
        out = crop_given(probs, np.array([1]), idx)
        np.testing.assert_allclose(out[0], [1 / 3, 2 / 3, 0, 0])
        # crop a holds only 10% (< 20%): still only crop a's classes, not renormalised, so never confident
        probs = np.array([[0.04, 0.06, 0.40, 0.50]])
        out = crop_given(probs, np.array([0]), idx)[0]
        np.testing.assert_allclose(out, [0.04, 0.06, 0, 0])
        self.assertEqual(out.argmax(), 1)

    def test_metrics_count_every_class(self):
        m = metrics(np.array([0, 0, 2]), np.array([0, 1, 2]), 4)
        self.assertAlmostEqual(m["accuracy"], 2 / 3)
        self.assertEqual(m["errors"], 1)
        # classes: 0 P .5 R 1 → 2/3; 1 → 0; 2 → 1; 3 (no images) → 0
        self.assertAlmostEqual(m["macro_f1"], (2 / 3 + 0 + 1 + 0) / 4)

    def test_temperature_recovers_a_known_scale(self):
        rng = np.random.default_rng(0)
        z = rng.normal(size=(4000, 6)) * 3
        labels = np.array([rng.choice(6, p=p) for p in softmax(z)])
        t = fit_temperature(softmax(z, 0.5), labels)  # probabilities made too sharp by a factor of 2
        self.assertAlmostEqual(t, 2.0, delta=0.15)


class ScopeTests(unittest.TestCase):
    def test_excluded_crops_lose_their_classes_and_photos(self):
        import tempfile
        import ensemble
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / "r"
            run.mkdir()
            logits = np.zeros((1, 3, 4), dtype=np.float16)
            logits[0, :, 3] = 5  # every photo leans to b__leaf__rust
            np.savez(run / "logits_validation.npz", logits=logits, views=np.array(["224:none"]),
                     image_ids=np.array(["x", "y", "z"]), labels=np.array([0, 2, 3], dtype=np.int16),
                     temperature=np.float32(1), classes=np.array(CLASSES))
            with unittest.mock.patch.object(ensemble, "CKPT", Path(tmp)):
                d = ensemble.load("r", "validation", excluded_crops=["b"])
        self.assertEqual(d["classes"], CLASSES[:2])
        self.assertEqual(list(d["image_ids"]), ["x"])  # the crop-b photos are gone
        self.assertEqual(list(d["labels"]), [0])
        self.assertEqual(d["logits"].shape, (1, 1, 2))


class ConfidentLearningTests(unittest.TestCase):
    def test_flags_a_photo_confidently_seen_as_another_class(self):
        probs = np.array([[0.9, 0.1], [0.8, 0.2], [0.1, 0.9], [0.2, 0.8], [0.95, 0.05]])
        labels = np.array([0, 0, 1, 1, 1])  # the last one is labelled 1 but looks like 0
        flagged = confident_errors(probs, labels, 2)
        self.assertEqual([f[:2] for f in flagged], [(4, 0)])

    def test_clean_data_is_not_flagged(self):
        probs = np.array([[0.9, 0.1], [0.7, 0.3], [0.2, 0.8], [0.4, 0.6]])
        self.assertEqual(confident_errors(probs, np.array([0, 0, 1, 1]), 2), [])


class FoldTests(unittest.TestCase):
    def test_groups_stay_together_and_every_class_keeps_training_photos(self):
        rows = [{"group_id": f"{lab}-{g}", "label": lab} for lab in ("x", "y") for g in range(3) for _ in range(2)]
        folds = assign_folds(rows, 3, seed=1)
        self.assertEqual(set(folds), {r["group_id"] for r in rows})
        for k in range(3):
            train_labels = {r["label"] for r in rows if folds[r["group_id"]] != k}
            self.assertEqual(train_labels, {"x", "y"})


if __name__ == "__main__":
    unittest.main()
