"""Export one model run to the shared result files in ml/results/ (standard library only).

Input is the scored predictions written by the model's scoring script (for the CNN,
ml/src/models/cnn/score.py): scored_<split>.csv with image_id,true_label,predicted_label,predicted_score,
plus run.json and timing_<split>.json from the same folder. Works the same for the ViT.

  python ml/src/evaluation/export.py --model cnn --run-dir ml/checkpoints/cnn/d053c9012200c857 \\
      --split test --dataset-id internal_test

Rows with the same (model_id, run_id, split_id, dataset_id) are replaced, so re-running is safe.
Also writes ml/results/confusion/<model>_<run>_<dataset>.csv (rows = true class, columns = predicted class,
class order = class_to_idx) and ml/results/metadata/<model>_<run>_<dataset>.json.
Macro averages cover every class in class_to_idx (a class with no test images or no predictions counts as 0),
the same convention as the training script, so the numbers match run.json.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

ML = Path(__file__).resolve().parents[2]
RESULTS = ML / "results"
KEY = ("model_id", "run_id", "split_id", "dataset_id")


def read_scored(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def per_class(rows: list[dict], classes: list[str]) -> dict[str, dict]:
    tp = dict.fromkeys(classes, 0)
    fp = dict.fromkeys(classes, 0)
    fn = dict.fromkeys(classes, 0)
    support = dict.fromkeys(classes, 0)
    for r in rows:
        t, p = r["true_label"], r["predicted_label"]
        support[t] += 1
        if t == p:
            tp[t] += 1
        else:
            fn[t] += 1
            fp[p] += 1
    out = {}
    for c in classes:
        prec = tp[c] / (tp[c] + fp[c]) if tp[c] + fp[c] else 0.0
        rec = tp[c] / (tp[c] + fn[c]) if tp[c] + fn[c] else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        out[c] = {"precision": prec, "recall": rec, "f1": f1, "support": support[c]}
    return out


def summary(rows: list[dict], classes: list[str]) -> tuple[dict, dict]:
    pc = per_class(rows, classes)
    n = len(classes)
    correct = sum(r["true_label"] == r["predicted_label"] for r in rows)
    return {
        "accuracy": correct / len(rows),
        "macro_precision": sum(v["precision"] for v in pc.values()) / n,
        "macro_recall": sum(v["recall"] for v in pc.values()) / n,
        "macro_f1": sum(v["f1"] for v in pc.values()) / n,
    }, pc


def upsert(path: Path, new_rows: list[dict]) -> None:
    with path.open(newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        old = list(reader)
    replaced = {tuple(r[k] for k in KEY) for r in new_rows}
    kept = [r for r in old if tuple(r[k] for k in KEY) not in replaced]
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(kept + new_rows)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", required=True, choices=["cnn", "vit"])
    p.add_argument("--run-dir", type=Path, required=True)
    p.add_argument("--split", default="test", choices=["validation", "test"])
    p.add_argument("--dataset-id", default="internal_test",
                   help="e.g. internal_test (shared manifest) or field_test (separate farmer photos)")
    p.add_argument("--reject-below", type=float, default=None,
                   help="score threshold chosen on the VALIDATION split; predictions below it count as rejected")
    args = p.parse_args()

    run = json.loads((args.run_dir / "run.json").read_text())
    timing = json.loads((args.run_dir / f"timing_{args.split}.json").read_text())
    rows = read_scored(args.run_dir / f"scored_{args.split}.csv")
    classes = [c for c, _ in sorted(run["class_to_idx"].items(), key=lambda kv: kv[1])]
    unknown = {r[k] for r in rows for k in ("true_label", "predicted_label")} - set(classes)
    if unknown:
        raise SystemExit(f"labels not in class_to_idx: {sorted(unknown)[:5]}")

    run_id = args.run_dir.name
    ident = {"model_id": args.model, "run_id": run_id, "split_id": run["release_id"], "dataset_id": args.dataset_id}
    metrics, pc = summary(rows, classes)

    comparison = {**ident, "seed": run["seed"], **{k: f"{v:.6f}" for k, v in metrics.items()},
                  "parameter_count": timing["parameter_count"], "checkpoint_bytes": timing["checkpoint_bytes"],
                  "training_seconds": f"{run['training_seconds']:.1f}",
                  "inference_mean_ms": f"{timing['inference_mean_ms']:.3f}",
                  "inference_p95_ms": f"{timing['inference_p95_ms']:.3f}",
                  "device": timing["device_name"], "batch_size": timing["batch_size"], "test_images": len(rows)}
    upsert(RESULTS / "comparison.csv", [comparison])
    upsert(RESULTS / "per_class_metrics.csv", [
        {**ident, "class_label": c, "precision": f"{v['precision']:.6f}", "recall": f"{v['recall']:.6f}",
         "f1": f"{v['f1']:.6f}", "support": v["support"]} for c, v in pc.items()])
    upsert(RESULTS / "predictions.csv", [
        {**ident, "image_id": r["image_id"], "true_label": r["true_label"], "predicted_label": r["predicted_label"],
         "predicted_score": r["predicted_score"], "correct": r["true_label"] == r["predicted_label"],
         "rejected": args.reject_below is not None and float(r["predicted_score"]) < args.reject_below}
        for r in rows])

    index = {c: i for i, c in enumerate(classes)}
    matrix = [[0] * len(classes) for _ in classes]
    for r in rows:
        matrix[index[r["true_label"]]][index[r["predicted_label"]]] += 1
    stem = f"{args.model}_{run_id}_{args.dataset_id}"
    (RESULTS / "confusion").mkdir(exist_ok=True)
    with (RESULTS / "confusion" / f"{stem}.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["true\\predicted", *classes])
        for c, line in zip(classes, matrix):
            w.writerow([c, *line])

    (RESULTS / "metadata").mkdir(exist_ok=True)
    meta = {**ident, "training_run": {k: v for k, v in run.items() if k not in ("class_to_idx", "test_metrics")},
            "timing": timing, "checkpoint_sha256": sha256(args.run_dir / "best.pt") if (args.run_dir / "best.pt").exists()
        # a test-time configuration of existing checkpoints (ml/src/evaluation/ensemble.py) records its members
        else {m: v["checkpoint_sha256"] for m, v in run.get("members", {}).items()},
            "scored_file_sha256": sha256(args.run_dir / f"scored_{args.split}.csv"),
            "rejection_threshold": args.reject_below,
            "rejection_threshold_note": "selected on the validation split" if args.reject_below is not None else None,
            "notes": "comparison.csv batch_size is the latency batch size; inference ms excludes image decoding and preprocessing."}
    (RESULTS / "metadata" / f"{stem}.json").write_text(json.dumps(meta, indent=2))

    recorded = run.get("test_metrics") if args.split == "test" else None
    print(json.dumps(metrics, indent=2))
    if recorded:
        for k in metrics:
            print(f"  {k}: exported {metrics[k]:.6f} vs run.json {recorded[k]:.6f}")


if __name__ == "__main__":
    main()
