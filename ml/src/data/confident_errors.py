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
    args = p.parse_args()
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


if __name__ == "__main__":
    main()
