"""Model-assisted review tests use synthetic manifests and cached scores; no trained model needed."""
import contextlib
import csv
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ML = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ML))
import review_labels
from src.data.review_images import ReviewState
from src.data.review_images import handler_for
from src.data.apply_review import source_decisions, convert
from src.data import apply_review

HEALTHY = "tomato__leaf__healthy"
DISEASE = "tomato__leaf__early_blight"
CLASSES = {HEALTHY: 0, DISEASE: 1}


def original(image_id, label=HEALTHY):
    return {"image_id": image_id, "relative_path": f"imagefolder/{image_id}.jpg", "label": label,
            "dataset_id": "source", "source_label": label}


def scored(image_id, true=HEALTHY, predicted=DISEASE, score="0.99"):
    return {"image_id": image_id, "true_label": true, "predicted_label": predicted, "predicted_score": score}


def write_csv(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


class QueueTests(unittest.TestCase):
    def queue(self, **kw):
        args = {"manifest": {"v": original("v")}, "scores": {"v": scored("v")},
                "training": [original("h"), original("d", DISEASE)], "test_ids": {"test"}, "labels": CLASSES}
        args.update(kw)
        return review_labels.build_queue(**args)

    def test_candidates_have_suggestions_and_training_examples_but_no_decisions(self):
        queue = self.queue()
        self.assertEqual(len(queue), 1)
        row = queue[0]
        self.assertEqual(row["suggested_label"], DISEASE)
        self.assertEqual(row["decision"], "")
        self.assertEqual(row["suggestion_status"], "one_run_suggests_alternative")
        self.assertEqual({r["image_id"] for r in json.loads(row["references"])}, {"h", "d"})

    def test_low_score_and_matching_labels_are_filtered_without_an_explicit_list(self):
        self.assertEqual(self.queue(scores={"v": scored("v", score="0.2")}), [])
        self.assertEqual(self.queue(scores={"v": scored("v", predicted=HEALTHY)}), [])

    def test_explicit_list_keeps_low_score_images_for_review(self):
        row = self.queue(scores={"v": scored("v", score="0.2")}, selected={"v"})[0]
        self.assertEqual(row["suggestion_status"], "low_score_needs_review")
        with self.assertRaisesRegex(ValueError, "outside"):
            self.queue(selected={"test"})

    def test_second_run_agreement_is_a_suggestion_never_an_automatic_relabel(self):
        row = self.queue(comparison={"v": scored("v")})[0]
        self.assertEqual(row["suggestion_status"], "two_runs_suggest_alternative")
        self.assertEqual(row["decision"], "")
        row = self.queue(comparison={"v": scored("v", predicted=HEALTHY)})[0]
        self.assertEqual(row["suggestion_status"], "runs_disagree_or_low_score")

    def test_test_images_are_rejected_as_targets_and_references(self):
        with self.assertRaisesRegex(ValueError, "held-out"):
            self.queue(test_ids={"v"})
        with self.assertRaisesRegex(ValueError, "held-out"):
            self.queue(test_ids={"h"})

    def test_training_image_does_not_reference_itself_or_identical_bytes(self):
        row = {**original("v"), "sha256": "same"}
        queue = self.queue(manifest={"v": row}, training=[row, {**original("duplicate"), "sha256": "same"}, original("other")])
        self.assertEqual([r["image_id"] for r in json.loads(queue[0]["references"])], ["other"])

    def test_priority_uses_descending_score(self):
        queue = self.queue(manifest={"v": original("v"), "v2": original("v2")},
                           scores={"v": scored("v", score="0.9"), "v2": scored("v2", score="0.99")})
        self.assertEqual([r["image_id"] for r in queue], ["v2", "v"])


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.data = self.root / "bundle"
        self.data.mkdir()
        self.run_dir = self.root / "run"
        self.run_dir.mkdir()
        write_csv(self.data / "train.csv", [original("h"), original("d", DISEASE)])
        write_csv(self.data / "validation.csv", [original("v")])
        write_csv(self.data / "test.csv", [original("test")])
        (self.data / "summary.json").write_text(json.dumps({"release_id": "toy"}))
        (self.data / "class_to_idx.json").write_text(json.dumps(CLASSES))
        (self.run_dir / "run.json").write_text(json.dumps({"release_id": "toy", "class_to_idx": CLASSES}))
        write_csv(self.run_dir / "scored_validation.csv", [scored("v")])

    def launch(self, *extra):
        with contextlib.redirect_stdout(io.StringIO()):
            review_labels.main(["--run-dir", str(self.run_dir), "--dataset-dir", str(self.data), *extra])

    def test_prepare_and_resume_do_not_create_or_overwrite_review_decisions(self):
        with mock.patch.object(review_labels.subprocess, "run") as sub:
            self.launch("--prepare-only")
        sub.assert_not_called()
        folder = self.run_dir / "assisted_review_validation"
        self.assertFalse((folder / "decisions.csv").exists())
        (folder / "decisions.csv").write_text("saved review")
        self.launch("--prepare-only")
        self.assertEqual((folder / "decisions.csv").read_text(), "saved review")
        self.assertEqual(json.loads((folder / "summary.json").read_text())["review_images"], 1)

    def test_viewer_gets_standalone_bundle_root(self):
        with mock.patch.object(review_labels.subprocess, "run") as sub:
            self.launch()
        command = sub.call_args.args[0]
        self.assertEqual(command[command.index("--ml-root") + 1], str(self.data))
        self.assertTrue(command[1].endswith("review_images.py"))

    def test_missing_scores_launch_checkpoint_scorer_for_validation_only(self):
        target = self.run_dir / "scored_validation.csv"
        target.unlink()
        def run(command, **kwargs):
            self.assertEqual(command[command.index("--split") + 1], "validation")
            write_csv(target, [scored("v")])
        with mock.patch.object(review_labels.subprocess, "run", side_effect=run):
            self.launch("--prepare-only")

    def test_wrong_split_csv_is_refused_before_scoring(self):
        selection = self.root / "106.csv"
        write_csv(selection, [{"image_id": "test"}])
        with mock.patch.object(review_labels.subprocess, "run") as sub, contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                self.launch("--csv", str(selection))
        sub.assert_not_called()

    def test_malformed_scores_and_wrong_class_map_are_refused(self):
        for score in ("nan", "1.1", "-0.1"):
            write_csv(self.run_dir / "scored_validation.csv", [scored("v", score=score)])
            with self.assertRaises(ValueError):
                review_labels.checked_scores(self.run_dir / "scored_validation.csv", {"v": original("v")}, CLASSES)
        (self.data / "class_to_idx.json").write_text(json.dumps({HEALTHY: 1, DISEASE: 0}))
        with self.assertRaisesRegex(ValueError, "class map"):
            review_labels.validate_run(self.run_dir, self.data, "validation")

    def test_viewer_references_and_saved_decisions_are_separate(self):
        self.launch("--prepare-only")
        folder = self.run_dir / "assisted_review_validation"
        state = ReviewState(folder / "queue.csv", self.data, folder / "decisions.csv", set(CLASSES))
        self.assertEqual(state.decisions, {})
        self.assertEqual(state.reference_path("v", "h"), self.data / "imagefolder/h.jpg")
        with self.assertRaises(ValueError):
            state.reference_path("v", "test")
        with self.assertRaises(ValueError):
            state.resolve_image("../../outside.jpg")
        with self.assertRaisesRegex(ValueError, "reason"):
            state.save({"image_id": "v", "decision": "propose_relabel", "proposed_label": DISEASE, "reviewer": "A"})
        state.save({"image_id": "v", "decision": "keep_label", "reviewer": "A"})
        restored = ReviewState(folder / "queue.csv", self.data, folder / "decisions.csv", set(CLASSES))
        self.assertEqual(restored.decisions["v"]["decision"], "keep_label")

    def test_bundle_decisions_convert_to_original_paths_and_reject_test_ids(self):
        image = {**original("v"), "source_relative_path": "data/raw/source/v.jpg"}
        decision = {"image_id": "v", "relative_path": image["relative_path"], "label": HEALTHY,
                    "decision": "propose_relabel", "proposed_label": DISEASE, "reviewer": "A", "review_notes": "Reviewed symptoms"}
        normalized = source_decisions([decision], [], [image], [original("test")])
        overrides, problems = convert(normalized, set(), set(CLASSES))
        self.assertEqual(problems, [])
        self.assertEqual(overrides[0]["relative_path"], "data/raw/source/v.jpg")
        with self.assertRaisesRegex(ValueError, "test split"):
            source_decisions([{**decision, "image_id": "test"}], [], [image], [original("test")])
        with self.assertRaisesRegex(ValueError, "differs"):
            source_decisions([{**decision, "label": DISEASE}], [], [image], [])

    def test_reference_endpoint_serves_only_listed_images(self):
        from PIL import Image
        self.launch("--prepare-only")
        folder = self.run_dir / "assisted_review_validation"
        state = ReviewState(folder / "queue.csv", self.data, folder / "decisions.csv", set(CLASSES))
        image = self.data / "imagefolder/h.jpg"
        image.parent.mkdir()
        Image.new("RGB", (32, 32), "green").save(image)
        Handler = handler_for(state)
        handler = object.__new__(Handler)
        handler.send = mock.Mock()
        handler.path = "/reference?image=v&id=h"
        handler.do_GET()
        self.assertEqual(handler.send.call_args.args[0], 200)
        self.assertTrue(handler.send.call_args.args[1].startswith(b"\xff\xd8"))
        handler.path = "/reference?image=v&id=test"
        handler.do_GET()
        self.assertEqual(handler.send.call_args.args[0], 404)

    def test_apply_cli_writes_only_confirmed_decisions_and_preserves_output_on_error(self):
        decisions = self.root / "decisions.csv"
        overrides = self.root / "configs/overrides.csv"
        row = {"image_id": "v", "relative_path": "imagefolder/v.jpg", "label": HEALTHY,
               "decision": "propose_relabel", "proposed_label": DISEASE, "reviewer": "A",
               "review_notes": "Confirmed after reviewing symptoms"}
        write_csv(decisions, [row])
        argv = ["apply_review.py", "--dataset-dir", str(self.data), "--decisions", str(decisions),
                "--overrides", str(overrides)]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            apply_review.main()
        saved = review_labels.read_rows(overrides)
        self.assertEqual(saved[0]["action"], "relabel")
        self.assertEqual(saved[0]["label"], DISEASE)
        before = overrides.read_bytes()
        write_csv(decisions, [{**row, "image_id": "test", "relative_path": "imagefolder/test.jpg"}])
        with mock.patch.object(sys, "argv", argv), self.assertRaises(SystemExit):
            apply_review.main()
        self.assertEqual(overrides.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
