"""What do two or three photos give over one? A simulation on saved logits, no training and no new photos.
  ml/.venv/bin/python ml/src/evaluation/multi_photo.py --dataset-id tricrop_field_v5 \
      --logits ml/data/processed/field_test/tricrop_run3_logits.npz --out-name run3_tricrop_field_v5

The app lets the farmer add up to two more photos of leaves with the same signs, and the backend averages the served
model's probabilities over them before applying the crop rule (backend/cropwise_api/jobs.py, diagnosis.py). Here each
photo of a set is the "first photo", and the extra photos are drawn at random from other photos with the same true
label (and, where the set records it, a different capture group, so a near-copy is never the second photo). That is
optimistic in one way, because real extra leaves come from the same field and the same light as the first, and
pessimistic in another, because a farmer's second leaf is not a stranger's photo. It estimates the effect of averaging;
it is not a measurement on real multi-photo checks, which no public set has.

Reported for 1, 2 and 3 photos, averaged over --draws random draws: accuracy with the crop given (as in the app), the
share answered (confidence of at least 0.70), accuracy when answered, and for 2 and 3 photos how often the photos agree
(each alone gives the averaged answer) and the accuracy when they agree and when they do not.
Writes ml/results/field_test/<out-name>_multi_photo.json.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ML = Path(__file__).resolve().parents[2]
if str(ML) not in sys.path:
    sys.path.insert(0, str(ML))

from src.evaluation.ensemble import crop_given, crop_index, model_probs, softmax  # noqa: E402

THRESHOLD = 0.70


def load(args) -> tuple[np.ndarray, np.ndarray, list[str], list[dict]]:
    """Served probabilities (views, checkpoint temperature, serving temperature) of the manifest's photos."""
    cfg = json.loads(args.config.read_text())
    (run,) = cfg["weights"]
    d = np.load(args.logits, allow_pickle=False)
    data = {"logits": d["logits"], "views": [str(v) for v in d["views"]], "temperature": float(d["temperature"])}
    classes = [str(c) for c in d["classes"]]
    excluded = set(cfg.get("excluded_crops") or [])
    keep = np.array([c.split("__")[0] not in excluded for c in classes])
    data["logits"] = data["logits"][:, :, keep]
    classes = [c for c, k in zip(classes, keep) if k]
    index = {c: i for i, c in enumerate(classes)}
    with (args.manifest or ML / f"data/processed/field_test/{args.dataset_id}.csv").open(newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["label"] in index]
    column = {str(i): n for n, i in enumerate(d["image_ids"])}
    missing = [r["image_id"] for r in rows if r["image_id"] not in column]
    if missing:
        raise SystemExit(f"{len(missing)} manifest photos have no logits, for example {missing[:2]}")
    data["logits"] = data["logits"][:, [column[r["image_id"]] for r in rows]]
    probs = softmax(np.log(np.clip(model_probs(data, cfg["views"][run]), 1e-12, 1.0)), cfg["temperature"])
    labels = np.array([index[r["label"]] for r in rows])
    return probs, labels, classes, rows


def simulate(probs: np.ndarray, labels: np.ndarray, groups: list[str], class_crop: np.ndarray, k: int,
             draws: int, rng: np.random.Generator) -> dict:
    by_label: dict[int, list[int]] = defaultdict(list)
    for i, lab in enumerate(labels):
        by_label[int(lab)].append(i)
    acc, answered, acc_answered, agree, acc_agree, acc_disagree = [], [], [], [], [], []
    usable = np.array([len(by_label[int(lab)]) >= k for lab in labels])
    for _ in range(draws):
        rows = np.flatnonzero(usable)
        mean = np.empty((len(rows), probs.shape[1]))
        each_pred = np.empty((len(rows), k), dtype=np.int64)
        for n, i in enumerate(rows):
            pool = [j for j in by_label[int(labels[i])] if j != i and (not groups[i] or groups[j] != groups[i])]
            if len(pool) < k - 1:
                pool = [j for j in by_label[int(labels[i])] if j != i]
            pick = [i, *rng.choice(pool, size=k - 1, replace=False)] if k > 1 else [i]
            mean[n] = probs[pick].mean(axis=0)
            each_pred[n] = crop_given(probs[pick], labels[pick], class_crop).argmax(1)
        scoped = crop_given(mean, labels[rows], class_crop)
        pred, conf = scoped.argmax(1), scoped.max(1)
        right = pred == labels[rows]
        ok = conf >= THRESHOLD
        acc.append(right.mean())
        answered.append(ok.mean())
        acc_answered.append(right[ok].mean() if ok.any() else float("nan"))
        if k > 1:
            same = (each_pred == pred[:, None]).all(axis=1)
            agree.append(same.mean())
            acc_agree.append(right[same].mean() if same.any() else float("nan"))
            acc_disagree.append(right[~same].mean() if (~same).any() else float("nan"))
    out = {
        "photos_scored": int(usable.sum()),
        "accuracy_crop_given": round(float(np.mean(acc)), 4),
        "answered_share": round(float(np.mean(answered)), 4),
        "accuracy_when_answered": round(float(np.nanmean(acc_answered)), 4),
    }
    if k > 1:
        out.update(
            photos_agree_share=round(float(np.mean(agree)), 4),
            accuracy_when_photos_agree=round(float(np.nanmean(acc_agree)), 4),
            accuracy_when_photos_disagree=round(float(np.nanmean(acc_disagree)), 4),
        )
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dataset-id", required=True)
    p.add_argument("--manifest", type=Path)
    p.add_argument("--logits", type=Path, required=True)
    p.add_argument("--out-name", required=True)
    p.add_argument("--config", type=Path, default=ML / "configs/cnn_serving.json")
    p.add_argument("--draws", type=int, default=20)
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args()
    probs, labels, classes, rows = load(args)
    class_crop, _ = crop_index(classes)
    groups = [r.get("group_id") or "" for r in rows]
    rng = np.random.default_rng(args.seed)
    result = {
        "dataset_id": args.dataset_id,
        "served_setup": json.loads(args.config.read_text())["name"],
        "photos": len(rows),
        "draws": args.draws,
        "threshold": THRESHOLD,
        "by_photo_count": {str(k): simulate(probs, labels, groups, class_crop, k, args.draws if k > 1 else 1, rng) for k in (1, 2, 3)},
        "note": "Simulation: extra photos are other photos with the same true label from the same set (different capture "
                "group where recorded). Not a measurement on real multi-photo checks.",
    }
    out = ML / "results/field_test" / f"{args.out_name}_multi_photo.json"
    out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result["by_photo_count"], indent=2))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
