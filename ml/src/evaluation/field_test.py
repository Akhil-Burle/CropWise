"""Score the served configuration once on an external field-test set and write the results.

  ml/.venv/bin/python ml/src/evaluation/field_test.py --dataset-id plantdoc_v1

Needs the manifest (ml/src/data/field_test.py) and the logits of the served run
(logits.py --manifest ... --out ml/data/processed/field_test/<id>_logits.npz --sizes 224 --flips none h v).
Applies ml/configs/cnn_serving.json as frozen: the views, checkpoint and serving temperatures, the excluded crops,
and the crop the farmer gives (diagnosis.py). Nothing is selected or tuned here.
Writes ml/results/field_test/<id>_{summary.json,per_class.csv,predictions.csv}.

Reported: accuracy with the crop given (as in the app) and without; macro-F1 over the classes the set contains;
accuracy per crop; the share of photos the app answers at the 0.70 "not sure" threshold and its accuracy on those;
a 95% bootstrap interval for accuracy, resampling photos (the photos are web-scraped, so it is only a rough guide).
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


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dataset-id", required=True, help="manifest ml/data/processed/field_test/<id>.csv")
    p.add_argument("--manifest", type=Path, help="manifest CSV (default: ml/data/processed/field_test/<id>.csv)")
    p.add_argument("--logits", type=Path, help="logits file (default: ml/data/processed/field_test/<id>_logits.npz)")
    p.add_argument("--out-name", help="prefix of the result files (default: the dataset id)")
    p.add_argument("--config", type=Path, default=ML / "configs/cnn_serving.json")
    p.add_argument("--threshold", type=float, default=THRESHOLD)
    args = p.parse_args()
    cfg = json.loads(args.config.read_text())
    (run,) = cfg["weights"]
    d = np.load(args.logits or ML / f"data/processed/field_test/{args.dataset_id}_logits.npz", allow_pickle=False)
    data = {"logits": d["logits"], "views": [str(v) for v in d["views"]], "temperature": float(d["temperature"])}
    classes = [str(c) for c in d["classes"]]
    excluded = set(cfg.get("excluded_crops") or [])
    keep = np.array([c.split("__")[0] not in excluded for c in classes])
    data["logits"] = data["logits"][:, :, keep]
    classes = [c for c, k in zip(classes, keep) if k]
    index = {c: i for i, c in enumerate(classes)}
    with (args.manifest or ML / f"data/processed/field_test/{args.dataset_id}.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    column = {str(i): n for n, i in enumerate(d["image_ids"])}  # the logits may cover more photos than the manifest
    missing = [r["image_id"] for r in rows if r["image_id"] not in column]
    if missing:
        raise SystemExit(f"{len(missing)} manifest photos have no logits, for example {missing[:2]}")
    data["logits"] = data["logits"][:, [column[r["image_id"]] for r in rows]]
    served = np.array([r["label"] in index for r in rows])  # photos of crops the app does not offer are not scored
    if not served.all():
        rows = [r for r, k in zip(rows, served) if k]
        data["logits"] = data["logits"][:, served]
    labels = np.array([index[r["label"]] for r in rows])
    probs = softmax(np.log(np.clip(model_probs(data, cfg["views"][run]), 1e-12, 1.0)), cfg["temperature"])
    class_crop, _ = crop_index(classes)
    given = crop_given(probs, labels, class_crop)
    pred_given, pred_free = given.argmax(1), probs.argmax(1)
    # Secondary, added after the first look at the results: restrict to the given crop even when the model puts
    # little probability there (the app falls back to every class below MIN_CROP_MASS).
    in_crop = class_crop[None, :] == class_crop[labels][:, None]
    pred_forced = np.where(in_crop, probs, -1.0).argmax(1)
    crop_mass = (probs * in_crop).sum(axis=1)
    score = given[np.arange(len(rows)), pred_given]
    correct = pred_given == labels
    answered = score >= args.threshold
    crops = np.array([r["crop_id"] for r in rows])

    rng = np.random.default_rng(0)
    boots = [correct[rng.integers(0, len(rows), len(rows))].mean() for _ in range(2000)]
    present = sorted(set(labels))
    f1s = []
    per_class = []
    for c in present:
        tp = int(((pred_given == c) & (labels == c)).sum())
        fp = int(((pred_given == c) & (labels != c)).sum())
        fn = int(((pred_given != c) & (labels == c)).sum())
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        f1s.append(f1)
        per_class.append({"class_label": classes[c], "support": tp + fn, "correct": tp, "recall": f"{rec:.4f}",
                          "precision": f"{prec:.4f}", "f1": f"{f1:.4f}"})
    per_crop = {}
    for crop in sorted(set(crops)):
        m = crops == crop
        per_crop[crop] = {"photos": int(m.sum()), "accuracy": round(float(correct[m].mean()), 4),
                          "answered_share": round(float(answered[m].mean()), 4)}
    healthy = np.array([classes[i].endswith("__healthy") for i in labels])
    pred_healthy = np.array([classes[i].endswith("__healthy") for i in pred_given])
    summary = {
        "dataset_id": args.dataset_id, "served_setup": cfg["name"], "photos": len(rows), "photos_of_unserved_crops_skipped": int((~served).sum()), "classes_present": len(present),
        "accuracy_crop_given": round(float(correct.mean()), 4),
        "accuracy_crop_given_95ci": [round(float(np.percentile(boots, 2.5)), 4), round(float(np.percentile(boots, 97.5)), 4)],
        "accuracy_all_classes": round(float((pred_free == labels).mean()), 4),
        "macro_f1_crop_given_present_classes": round(float(np.mean(f1s)), 4),
        "errors_crop_given": int((~correct).sum()),
        "secondary_accuracy_forced_inside_given_crop": round(float((pred_forced == labels).mean()), 4),
        "secondary_share_with_crop_mass_below_0.20": round(float((crop_mass < 0.20).mean()), 4),
        "answered_at_0.90_or_more": int((score >= 0.90).sum()),
        "wrong_among_answered_at_0.90_or_more": int(((score >= 0.90) & ~correct).sum()),
        "not_sure_threshold": args.threshold,
        "answered_share": round(float(answered.mean()), 4),
        "accuracy_when_answered": round(float(correct[answered].mean()), 4) if answered.any() else None,
        "accuracy_when_not_sure": round(float(correct[~answered].mean()), 4) if (~answered).any() else None,
        "healthy_vs_diseased_accuracy": round(float((healthy == pred_healthy).mean()), 4),
        "diseased_photos_called_healthy": int((~healthy & pred_healthy).sum()),
        "healthy_photos_called_diseased": int((healthy & ~pred_healthy).sum()),
        "per_crop": per_crop,
        "note": "External web-scraped photos, never trained or tuned on, scored once with the frozen served setup. "
                "Labels are the publisher's, mapped by ml/configs/field_test_mapping.csv, and not reviewed by me.",
    }
    prefix = args.out_name or args.dataset_id
    out = ML / "results/field_test"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{prefix}_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    with (out / f"{prefix}_per_class.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(per_class[0]))
        w.writeheader()
        w.writerows(per_class)
    with (out / f"{prefix}_predictions.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["image_id", "relative_path", "true_label", "predicted_label", "predicted_score", "correct", "answered"])
        for i, r in enumerate(rows):
            w.writerow([r["image_id"], r["relative_path"], classes[labels[i]], classes[pred_given[i]], f"{score[i]:.6f}",
                        bool(correct[i]), bool(answered[i])])
    print(json.dumps({k: v for k, v in summary.items() if k not in ("per_crop", "note")}, indent=2))
    for crop, v in per_crop.items():
        print(f"  {crop:12s} n={v['photos']:4d}  acc {v['accuracy']:.3f}  answered {v['answered_share']:.2f}")


if __name__ == "__main__":
    main()
