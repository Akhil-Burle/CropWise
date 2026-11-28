"""List validation images the model got wrong while being confident: the best label-error candidates.

  python ml/src/data/confident_errors.py --run-dir ml/checkpoints/cnn/<run> [--min-score 0.85]

Joins misclassified_validation.csv (ml/src/data/review_dataset.py) with scored_validation.csv (ml/src/models/cnn/score.py)
and writes high_confidence_errors_validation.csv beside them, strongest first, in the same columns plus
predicted_score, so the review tool can open it:  python ml/src/data/review_images.py --csv <that file>
A confident disagreement is a lead, not proof: the label may be wrong, the photo may show two problems, or the model
may be wrong. Nothing is edited or removed. Only the validation split is used, never the test split.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run-dir", type=Path, required=True)
    p.add_argument("--min-score", type=float, default=0.85)
    p.add_argument("--split", choices=["validation", "train"], default="validation",
                   help="train: needs scored_train.csv (score.py --split train); a network that fits its own training "
                        "images and still disagrees confidently with a label points at a likely label error")
    args = p.parse_args()
    if args.split == "train":
        return main_train(args)
    with (args.run_dir / "scored_validation.csv").open(newline="") as f:
        score = {r["image_id"]: float(r["predicted_score"]) for r in csv.DictReader(f)}
    with (args.run_dir / "misclassified_validation.csv").open(newline="") as f:
        reader = csv.DictReader(f)
        fields = list(reader.fieldnames)
        errors = [r for r in reader]
    keep = []
    for r in errors:
        s = score.get(r["image_id"])
        if s is not None and s >= args.min_score:
            keep.append({**r, "predicted_score": f"{s:.4f}"})
    keep.sort(key=lambda r: -float(r["predicted_score"]))
    target = args.run_dir / "high_confidence_errors_validation.csv"
    with target.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields + ["predicted_score"])
        w.writeheader()
        w.writerows(keep)
    print(f"{len(keep)} of {len(errors)} validation errors have score >= {args.min_score}; wrote {target}")


def main_train(args) -> None:
    import json
    ml = Path(__file__).resolve().parents[2]
    run = json.loads((args.run_dir / "run.json").read_text())
    with (ml / "data/processed/releases" / run["release_id"] / "train.csv").open(newline="") as f:
        rows = {r["image_id"]: r for r in csv.DictReader(f)}
    with (args.run_dir / "scored_train.csv").open(newline="") as f:
        scored = list(csv.DictReader(f))
    fields = ["image_id", "relative_path", "label", "predicted_class", "crop_id", "predicted_crop", "same_crop",
              "condition_type", "predicted_condition_type", "disease_predicted_healthy", "dataset_id", "source_label",
              "license", "annotation_status", "review_flags", "decision", "review_notes", "predicted_score"]
    keep = []
    for s in scored:
        score = float(s["predicted_score"])
        if s["predicted_label"] == s["true_label"] or score < args.min_score:
            continue
        r = rows[s["image_id"]]
        crop = s["predicted_label"].split("__")[0]
        keep.append({**{k: r.get(k, "") for k in fields}, "predicted_class": s["predicted_label"],
                     "predicted_crop": crop, "same_crop": str(crop == r["crop_id"]),
                     "disease_predicted_healthy": str(s["predicted_label"].endswith("__healthy") and r["condition_type"] != "healthy"),
                     "review_flags": "train_label_candidate", "decision": "", "review_notes": "",
                     "predicted_score": f"{score:.4f}"})
    keep.sort(key=lambda r: -float(r["predicted_score"]))
    target = args.run_dir / "high_confidence_errors_train.csv"
    with target.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(keep)
    print(f"{len(keep)} of {len(scored)} train images are confidently predicted as another class; wrote {target}")
if __name__ == "__main__":
    main()
