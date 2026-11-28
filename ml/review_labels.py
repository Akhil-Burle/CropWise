"""Prepare model-assisted image review, then serve the existing local review viewer.

Run: python ml/review_labels.py --run-dir ml/checkpoints/cnn/<run>
Optional: --csv /path/to/the-106-images.csv, --compare-run-dir <another scored run>.
Only train/validation are supported. Suggestions never become saved review decisions automatically.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

ML = Path(__file__).resolve().parent
sys.path.insert(0, str(ML))
from src.data.dataset import CropWiseDataset

FIELDS = ["image_id", "relative_path", "label", "predicted_class", "crop_id", "dataset_id", "source_label",
          "review_flags", "predicted_score", "suggested_label", "suggestion_status", "comparison_prediction",
          "comparison_score", "references", "decision", "review_notes"]


def read_rows(path):
    with Path(path).open(newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def by_id(rows, source):
    indexed = {}
    for row in rows:
        image_id = row.get("image_id", "").strip()
        if not image_id or image_id in indexed:
            raise ValueError(f"Missing or duplicate image_id in {source}: {image_id!r}")
        indexed[image_id] = row
    return indexed


def dataset_folder(run, explicit=None):
    if explicit:
        return explicit.resolve()
    candidates = [Path(run["dataset_dir"])] if run.get("dataset_dir") else []
    candidates += [ML / "data/processed/releases" / run["release_id"], ML / "data/training" / run["release_id"]]
    for folder in candidates:
        if (folder / "train.csv").is_file():
            return folder.resolve()
    raise ValueError("Dataset is not on this machine; pass --dataset-dir /path/to/prepared/bundle")


def validate_run(run_dir, dataset, split):
    run = json.loads((run_dir / "run.json").read_text())
    summary = json.loads((dataset / "summary.json").read_text())
    classes = json.loads((dataset / "class_to_idx.json").read_text())
    if summary["release_id"] != run["release_id"] or classes != run["class_to_idx"]:
        raise ValueError("Run and dataset release/class map differ; use the dataset this run was trained on")
    expected = run.get("manifest_sha256", {}).get(split)
    if expected and hashlib.sha256((dataset / f"{split}.csv").read_bytes()).hexdigest() != expected:
        raise ValueError("The split manifest changed after training")
    return run, classes


def checked_scores(path, manifest, labels):
    scores = by_id(read_rows(path), path)
    if set(scores) != set(manifest):
        raise ValueError(f"{path}: scores must cover exactly the selected split's image IDs")
    for image_id, score in scores.items():
        confidence = float(score["predicted_score"])
        if not math.isfinite(confidence) or not 0 <= confidence <= 1:
            raise ValueError(f"{image_id}: score must be a finite probability in [0, 1]")
        if (score["true_label"] != manifest[image_id]["label"] or score["true_label"] not in labels
                or score["predicted_label"] not in labels):
            raise ValueError(f"{image_id}: scored labels disagree with this dataset")
    return scores


def build_queue(manifest, scores, training, test_ids, labels, min_score=0.85, selected=None, comparison=None):
    if set(manifest) & test_ids:
        raise ValueError("Review split overlaps the held-out test set")
    if any(row["image_id"] in test_ids for row in training):
        raise ValueError("Training reference images overlap the held-out test set")
    if selected is not None:
        unknown = selected - set(manifest)
        if unknown:
            raise ValueError(f"Requested images are outside the {len(manifest)}-image review split: {sorted(unknown)[:5]}")
    references = {}
    for row in sorted(training, key=lambda r: r["image_id"]):
        if row["label"] not in labels:
            raise ValueError(f"Unknown training label: {row['label']}")
        references.setdefault(row["label"], []).append(row)
    queue = []
    for image_id, original in manifest.items():
        scored = scores[image_id]
        predicted, confidence = scored["predicted_label"], float(scored["predicted_score"])
        if selected is not None:
            if image_id not in selected:
                continue
        elif predicted == original["label"] or confidence < min_score:
            continue
        other = comparison.get(image_id) if comparison else None
        if predicted == original["label"]:
            status = "model_matches_source"
        elif other and (other["predicted_label"] != predicted or float(other["predicted_score"]) < min_score):
            status = "runs_disagree_or_low_score"
        elif confidence < min_score:
            status = "low_score_needs_review"
        elif other:
            status = "two_runs_suggest_alternative"
        else:
            status = "one_run_suggests_alternative"
        examples = []
        for label in dict.fromkeys((original["label"], predicted)):
            chosen, seen_sources = [], set()
            # Prefer different source folders where available. These are source labels, not verified diagnoses.
            candidates = [r for r in references.get(label, []) if r["image_id"] != image_id
                          and (not original.get("sha256") or r.get("sha256") != original["sha256"])]
            for row in candidates:
                source = row.get("dataset_id", "")
                if source not in seen_sources:
                    chosen.append(row)
                    seen_sources.add(source)
            chosen += [r for r in candidates if r not in chosen]
            examples += [{"image_id": r["image_id"], "relative_path": r["relative_path"], "label": label}
                         for r in chosen[:2]]
        queue.append({"image_id": image_id, "relative_path": original["relative_path"], "label": original["label"],
                      "predicted_class": predicted, "crop_id": original["label"].split("__", 1)[0],
                      "dataset_id": original.get("dataset_id", ""), "source_label": original.get("source_label", ""),
                      "review_flags": status, "predicted_score": f"{confidence:.6f}", "suggested_label": predicted,
                      "suggestion_status": status, "comparison_prediction": other["predicted_label"] if other else "",
                      "comparison_score": other["predicted_score"] if other else "", "references": json.dumps(examples),
                      "decision": "", "review_notes": ""})
    return sorted(queue, key=lambda r: (-float(r["predicted_score"]), r["image_id"]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run-dir", type=Path, required=True, help="trained CNN or ViT run with run.json and best.pt")
    parser.add_argument("--dataset-dir", type=Path, help="prepared release or standalone bundle on this machine")
    parser.add_argument("--split", choices=["train", "validation"], default="validation")
    parser.add_argument("--csv", type=Path, help="optional list containing image_id; review exactly those images")
    parser.add_argument("--compare-run-dir", type=Path, help="optional second run; must already have scored_<split>.csv")
    parser.add_argument("--min-score", type=float, default=0.85, help="minimum score when selecting disagreements automatically")
    parser.add_argument("--device", default="auto")
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--rescore", action="store_true", help="regenerate saved scores")
    parser.add_argument("--prepare-only", action="store_true", help="write the queue without starting the viewer")
    args = parser.parse_args(argv)
    if not 0 <= args.min_score <= 1 or args.batch_size < 1 or args.workers < 0:
        parser.error("min-score must be in [0, 1], batch-size positive and workers nonnegative")
    try:
        run_dir = args.run_dir.resolve()
        run = json.loads((run_dir / "run.json").read_text())
        dataset = dataset_folder(run, args.dataset_dir)
        run, labels = validate_run(run_dir, dataset, args.split)
        manifest = by_id(read_rows(dataset / f"{args.split}.csv"), "review manifest")
        if not manifest:
            raise ValueError("The review split is empty")
        training = read_rows(dataset / "train.csv")
        test_ids = set(by_id(read_rows(dataset / "test.csv"), "test manifest"))
        selected = set(by_id(read_rows(args.csv), args.csv)) if args.csv else None
        # Check requested IDs before scoring a whole split.
        if selected is not None and selected - set(manifest):
            raise ValueError("The requested CSV includes images outside this train/validation split; test images cannot be reviewed")
        scored_path = run_dir / f"scored_{args.split}.csv"
        if args.rescore or not scored_path.exists():
            print(f"Scoring {len(manifest)} {args.split} images with the saved checkpoint...", flush=True)
            subprocess.run([sys.executable, str(ML / "src/models/cnn/score.py"), "--run-dir", str(run_dir),
                            "--dataset-dir", str(dataset), "--split", args.split, "--device", args.device,
                            "--batch-size", str(args.batch_size), "--workers", str(args.workers),
                            "--latency-images", "1", "--latency-warmup", "0"], check=True)
        scores = checked_scores(scored_path, manifest, labels)
        comparison = None
        if args.compare_run_dir:
            if args.compare_run_dir.resolve() == run_dir:
                raise ValueError("Choose a different comparison run")
            validate_run(args.compare_run_dir, dataset, args.split)
            comparison = checked_scores(args.compare_run_dir / f"scored_{args.split}.csv", manifest, labels)
        queue = build_queue(manifest, scores, training, test_ids, labels, args.min_score, selected, comparison)
        folder = run_dir / f"assisted_review_{args.split}"
        folder.mkdir(exist_ok=True)
        target = folder / "queue.csv"
        temporary = target.with_suffix(".csv.tmp")
        with temporary.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(queue)
        temporary.replace(target)
        summary = {"run_dir": str(run_dir), "release_id": run["release_id"], "split": args.split,
                   "review_images": len(queue), "min_score": args.min_score,
                   "selection": str(args.csv) if args.csv else "model_disagreements",
                   "comparison_run": str(args.compare_run_dir) if args.compare_run_dir else None,
                   "note": "Model suggestions only. No labels, images or decisions were changed."}
        (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(f"Prepared {len(queue)} review images: {target}", flush=True)
        if not queue or args.prepare_only:
            return
        root = CropWiseDataset(dataset / f"{args.split}.csv").root
        subprocess.run([sys.executable, str(ML / "src/data/review_images.py"), "--csv", str(target),
                        "--release", str(dataset), "--ml-root", str(root), "--output", str(folder / "decisions.csv"),
                        "--port", str(args.port)], check=True)
    except (ValueError, KeyError, OSError) as error:
        parser.exit(2, f"Review setup failed: {error}\n")
    except subprocess.CalledProcessError as error:
        parser.exit(error.returncode or 1, "Scoring or the review viewer failed; see the command output above.\n")
    except KeyboardInterrupt:
        print("\nReview stopped. Saved decisions are preserved.")


if __name__ == "__main__":
    main()
