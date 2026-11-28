"""Rate how far each class's prediction can be trusted, from VALIDATION results only (standard library).

  python ml/src/evaluation/reliability.py --run-dir ml/checkpoints/cnn/<run> [--backend] [--decisions]

Reads scored_validation.csv (ml/src/models/cnn/score.py) and run.json. For every class it computes, over the
validation split: precision (when the model names this class, how often it is right), recall, F1 and support,
plus the 95% Wilson lower bound of the precision, which stays low when only a few photos back a perfect score.

Tiers (the thresholds are the constants below, recorded in the output):
  low       precision < 0.70 (< 0.85 for a "healthy" class, because a wrong "healthy" tells the farmer to do nothing).
            The advice engine answers "not sure" even when the model is confident.
  moderate  not low, but F1 < 0.85, or the precision lower bound < 0.85 (few photos). The engine never says "sure".
  reliable  everything else. No change.
Precision decides "low" because it is the chance that the farmer's answer is right once the model has named the
class. Low recall alone (the model often names a different class for these photos) already lowers the precision
of those other classes, so it is not counted twice. F1 still decides "moderate".

Writes ml/results/metadata/<model>_<run>_class_reliability.json. With --backend it also copies that file to
backend/cropwise_api/advisory/data/class_reliability.json, which the API reads (it is ignored unless its run_id
equals the loaded checkpoint's run id, so a new model is never judged by an old model's table).
With --decisions it writes ml/configs/class_decisions.csv, the per-class review record described in
docs/CLASS_REVIEW.md. Test-split results are never used here.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
from collections import Counter, defaultdict
from pathlib import Path

ML = Path(__file__).resolve().parents[2]
REPO = ML.parent
LOW_PRECISION = 0.70
LOW_PRECISION_HEALTHY = 0.85
MODERATE_F1 = 0.85
MODERATE_PRECISION_LOWER_BOUND = 0.85


def wilson_lower(successes: int, n: int, z: float = 1.96) -> float:
    if n == 0:
        return 0.0
    p = successes / n
    denom = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (centre - margin) / denom)


def compute(rows: list[dict], classes: list[str]) -> dict[str, dict]:
    tp, fp, fn, support = (Counter() for _ in range(4))
    confused: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        t, p = r["true_label"], r["predicted_label"]
        support[t] += 1
        if t == p:
            tp[t] += 1
        else:
            fn[t] += 1
            fp[p] += 1
            confused[t][p] += 1
    out = {}
    for c in classes:
        predicted = tp[c] + fp[c]
        precision = tp[c] / predicted if predicted else 0.0
        recall = tp[c] / support[c] if support[c] else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        lower = wilson_lower(tp[c], predicted)
        floor = LOW_PRECISION_HEALTHY if c.endswith("__healthy") else LOW_PRECISION
        if precision < floor:
            tier = "low"
        elif f1 < MODERATE_F1 or lower < MODERATE_PRECISION_LOWER_BOUND:
            tier = "moderate"
        else:
            tier = "reliable"
        top = confused[c].most_common(1)
        out[c] = {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
                  "support": support[c], "predicted": predicted, "precision_lower_bound": round(lower, 4),
                  "tier": tier, "most_confused_with": top[0][0] if top else None}
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run-dir", type=Path, required=True)
    p.add_argument("--model", default="cnn")
    p.add_argument("--dataset-dir", type=Path, help="prepared bundle folder for --decisions after moving datasets")
    p.add_argument("--backend", action="store_true", help="also install the table for the API")
    p.add_argument("--decisions", action="store_true", help="also write ml/configs/class_decisions.csv")
    args = p.parse_args()

    run = json.loads((args.run_dir / "run.json").read_text())
    with (args.run_dir / "scored_validation.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    classes = [c for c, _ in sorted(run["class_to_idx"].items(), key=lambda kv: kv[1])]
    result = compute(rows, classes)
    run_id = args.run_dir.name
    doc = {
        "run_id": run_id, "release_id": run["release_id"], "model_id": args.model, "split": "validation",
        "validation_images": len(rows),
        "thresholds": {"low_if_precision_below": LOW_PRECISION,
                       "low_if_precision_below_for_healthy_classes": LOW_PRECISION_HEALTHY,
                       "moderate_if_f1_below": MODERATE_F1,
                       "moderate_if_precision_lower_bound_below": MODERATE_PRECISION_LOWER_BOUND},
        "note": "Measured on validation photos from the same public datasets as training, not on farmer photos. "
                "Validation was also used to pick the best epoch, so these numbers are slightly optimistic.",
        "classes": result,
    }
    target = ML / "results" / "metadata" / f"{args.model}_{run_id}_class_reliability.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(doc, indent=2) + "\n")
    print("wrote", target)
    if args.backend:
        dest = REPO / "backend/cropwise_api/advisory/data/class_reliability.json"
        shutil.copyfile(target, dest)
        print("installed", dest)
    if args.decisions:
        data_dir = args.dataset_dir
        if data_dir is None and run.get("dataset_dir"):
            data_dir = Path(run["dataset_dir"])
        if data_dir is None:
            data_dir = ML / "data/processed/releases" / run["release_id"]
        counts = {r["label"]: r for r in csv.DictReader(
            (data_dir / "class_counts.csv").open(newline=""))}
        dest = ML / "configs/class_decisions.csv"
        with dest.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["label", "decision", "reliability_tier", "train_images", "validation_images",
                        "validation_precision", "validation_recall", "validation_f1", "most_confused_with", "note"])
            for c in classes:
                v = result[c]
                note = {"low": "Kept. The app answers 'not sure' for this class until a retrained model rates it higher.",
                        "moderate": "Kept. The app never says 'sure' for this class.",
                        "reliable": ""}[v["tier"]]
                w.writerow([c, "keep", v["tier"], counts[c]["train"], counts[c]["validation"], v["precision"],
                            v["recall"], v["f1"], v["most_confused_with"] or "", note])
        print("wrote", dest)
    tiers = Counter(v["tier"] for v in result.values())
    print(dict(tiers))
    for tier in ("low", "moderate"):
        print(f"\n{tier}:")
        for c, v in sorted(result.items(), key=lambda kv: kv[1]["f1"]):
            if v["tier"] == tier:
                print(f"  {c:55s} P={v['precision']:.2f} (lb {v['precision_lower_bound']:.2f}) R={v['recall']:.2f} "
                      f"F1={v['f1']:.2f} n={v['support']}")


if __name__ == "__main__":
    main()
