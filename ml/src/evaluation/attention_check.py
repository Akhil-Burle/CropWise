"""Does where the model looks tell us when it is wrong? A test, on real-world photos, of the Grad-CAM statistics.
  ml/.venv/bin/python ml/src/evaluation/attention_check.py --manifest rw_validation --predictions run3_rw_validation \
      --out-name run3_rw_validation
The app shows farmers a picture of where the model looked (backend/cropwise_api/attention.py). It was tempting to also
use the map as a warning ("the model is looking at the background, so be careful"). This script asks whether that
would work, before it is built: for each photo, the map of the answer the app gave is summarised (how concentrated it
is, how much of it lies on plain background, how much at the frame), and each summary is scored as a predictor of a
wrong answer by the area under the ROC curve (0.5 = no better than chance), with a 95% bootstrap interval, among all
photos and among the photos the app answers (confidence at least 0.70). Nothing is tuned here: every statistic is
defined in attention.py before looking at any result.
Writes ml/results/field_test/<out-name>_attention.json.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ML = Path(__file__).resolve().parents[2]
REPO = ML.parent
for p in (str(ML), str(REPO / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

from cropwise_api import attention as att  # noqa: E402
from cropwise_api.config import Settings  # noqa: E402
from cropwise_api.ml.registry import build_leaf_classifier  # noqa: E402

THRESHOLD = 0.70
STATS = ("concentration", "on_plant", "edge")


def auc(score: np.ndarray, positive: np.ndarray) -> float:
    """P(score of a random positive > score of a random negative), ties half. positive = the answer was wrong."""
    from scipy.stats import rankdata

    n_pos, n_neg = int(positive.sum()), int((~positive).sum())
    if not n_pos or not n_neg:
        return float("nan")
    ranks = rankdata(score)
    return float((ranks[positive].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


def auc_ci(score: np.ndarray, positive: np.ndarray, draws: int = 1000, seed: int = 0) -> list[float]:
    rng = np.random.default_rng(seed)
    n = len(score)
    vals = []
    for _ in range(draws):
        i = rng.integers(0, n, n)
        a = auc(score[i], positive[i])
        if a == a:
            vals.append(a)
    return [round(float(np.percentile(vals, 2.5)), 3), round(float(np.percentile(vals, 97.5)), 3)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", required=True, help="manifest name in ml/data/processed/field_test/ (without .csv)")
    ap.add_argument("--predictions", required=True, help="ml/results/field_test/<name>_predictions.csv from field_test.py")
    ap.add_argument("--out-name", required=True)
    ap.add_argument("--limit", type=int, default=0, help="score at most this many photos (a fixed random sample)")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    with (ML / "data/processed/field_test" / f"{args.manifest}.csv").open(newline="") as f:
        paths = {r["image_id"]: r["relative_path"] for r in csv.DictReader(f)}
    with (ML / "results/field_test" / f"{args.predictions}_predictions.csv").open(newline="") as f:
        rows = [r for r in csv.DictReader(f)]
    if args.limit and len(rows) > args.limit:
        rows = [rows[i] for i in sorted(np.random.default_rng(args.seed).choice(len(rows), args.limit, replace=False))]
    model = build_leaf_classifier(Settings())
    labels = set(model.labels)
    out = []
    for n, r in enumerate(rows, 1):
        path = ML / paths[r["image_id"]]
        if r["predicted_label"] not in labels or not path.is_file():
            continue
        image = Image.open(path)
        image.load()
        heat, box, _ = model.attention(image, r["predicted_label"])
        out.append({"correct": r["correct"] == "True", "score": float(r["predicted_score"]), **att.focus_stats(image, heat, box)})
        if n % 100 == 0:
            print(f"{n}/{len(rows)}", flush=True)
    wrong = np.array([not o["correct"] for o in out])
    answered = np.array([o["score"] >= THRESHOLD for o in out])
    result: dict = {"photos": len(out), "wrong": int(wrong.sum()), "answered": int(answered.sum()), "wrong_when_answered": int((wrong & answered).sum()), "by_statistic": {}}
    for stat in STATS:
        v = np.array([o[stat] for o in out])
        entry = {
            "mean_when_right": round(float(v[~wrong].mean()), 3),
            "mean_when_wrong": round(float(v[wrong].mean()), 3),
            "auc_all": round(auc(v, wrong), 3),
            "auc_all_95ci": auc_ci(v, wrong),
            "auc_answered": round(auc(v[answered], wrong[answered]), 3) if (wrong & answered).any() else None,
        }
        if (wrong & answered).sum() > 5:
            entry["auc_answered_95ci"] = auc_ci(v[answered], wrong[answered])
        result["by_statistic"][stat] = entry
    v = np.array([o["score"] for o in out])
    result["confidence_alone_auc_all"] = round(auc(-v, wrong), 3)  # for comparison: low confidence predicting an error
    result["note"] = ("AUC of each attention statistic as a predictor of a wrong answer (0.5 = chance; for 'on_plant' a value below 0.5 "
                      "means less attention on plant pixels goes with more errors). Photos of the set the app answered for, the map is that of the answer shown.")
    out_path = ML / "results/field_test" / f"{args.out_name}_attention.json"
    out_path.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
