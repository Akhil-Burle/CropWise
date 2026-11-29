"""Choose and apply a test-time configuration (which models, which views) from saved logits.

  # 1. choose on validation only (writes the choice; looks at no test image)
  ml/.venv/bin/python ml/src/evaluation/ensemble.py select --runs d053c9012200c857_convnext_tiny --name run2_tta_v1
  ml/.venv/bin/python ml/src/evaluation/ensemble.py select --runs d053c9012200c857 d053c9012200c857_convnext_tiny \
      --name ensemble_v1 --config ml/configs/cnn_serving_ensemble.json
  # 2. after logits.py has written logits_test.npz for the chosen views, apply each frozen choice once
  ml/.venv/bin/python ml/src/evaluation/ensemble.py apply --split validation
  ml/.venv/bin/python ml/src/evaluation/ensemble.py apply --split test

Inputs: ml/checkpoints/cnn/<run>/logits_<split>.npz from logits.py. With one run, only its views are compared.
A configuration is: for each model a set of views ("<size>:<flip>") whose probabilities are averaged, then
a weighted average over models, then one temperature fitted on validation. The candidates form a small grid
fixed in this file (VIEW_SETS, WEIGHTS), so that choosing on 9,083 validation photos does not overfit them.

`select` scores every candidate on validation (macro-F1, then accuracy), prints the table, and writes
ml/configs/cnn_serving.json: the chosen models, views, weights and temperature. That file is what the API
serves (backend/cropwise_api/ml/cnn.py) and what `apply` reproduces.

`apply` writes ml/checkpoints/cnn/<name>/ with scored_<split>.csv, run.json and timing_<split>.json in the
format score.py writes, so calibrate.py, reliability.py, export.py and compare_runs.py work unchanged.
Scores are written the way the app sees them: when --crop-given is on (the default), the prediction is
chosen among the classes of the photo's crop, as backend/cropwise_api/diagnosis.py does with the crop the
farmer picked. This assumes the farmer names the crop correctly, so report it as a crop-given result.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ML = Path(__file__).resolve().parents[2]
CKPT = ML / "checkpoints" / "cnn"
SERVING = ML / "configs" / "cnn_serving.json"

# Candidate view sets per model. 224 px no-flip is what training validated and the API used so far.
VIEW_SETS = {
    "224": ["224:none"],
    "224+h": ["224:none", "224:h"],
    "224+h+v": ["224:none", "224:h", "224:v"],
    "256+h": ["256:none", "256:h"],
    "288+h": ["288:none", "288:h"],
    "224,256+h": ["224:none", "224:h", "256:none", "256:h"],
}
# Weight of the last run in a two-model average (the first run gets the rest).
WEIGHTS = [0.5, 0.6, 0.7, 0.8]
MIN_CROP_MASS = 0.20  # the backend default (CROPWISE_MIN_CROP_MASS)


def softmax(z: np.ndarray, t: float = 1.0) -> np.ndarray:
    z = z.astype(np.float64) / t
    z -= z.max(axis=-1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=-1, keepdims=True)


def load(run: str, split: str, labels_release: str | None = None, excluded_crops: list[str] | None = None) -> dict:
    """Saved logits of one run. `labels_release` takes the true labels from that release instead (for example
    after a manual label review); `excluded_crops` drops those crops' classes and photos (the served task)."""
    d = np.load(CKPT / run / f"logits_{split}.npz", allow_pickle=False)
    out = {"logits": d["logits"], "views": [str(v) for v in d["views"]], "image_ids": d["image_ids"],
           "labels": d["labels"].astype(np.int64), "temperature": float(d["temperature"]), "classes": [str(c) for c in d["classes"]]}
    if labels_release:
        with (ML / "data/processed/releases" / labels_release / f"{split}.csv").open(newline="") as f:
            truth = {r["image_id"]: r["label"] for r in csv.DictReader(f)}
        index = {c: i for i, c in enumerate(out["classes"])}
        missing = [str(i) for i in out["image_ids"] if str(i) not in truth]
        if missing:
            raise SystemExit(f"{len(missing)} {split} photos are not in release {labels_release}")
        out["labels"] = np.array([index[truth[str(i)]] for i in out["image_ids"]], dtype=np.int64)
    if excluded_crops:
        keep_cls = np.array([c.split("__")[0] not in excluded_crops for c in out["classes"]])
        keep_img = keep_cls[out["labels"]]
        remap = np.cumsum(keep_cls) - 1
        out["logits"] = out["logits"][:, keep_img][:, :, keep_cls]
        out["image_ids"] = out["image_ids"][keep_img]
        out["labels"] = remap[out["labels"][keep_img]]
        out["classes"] = [c for c, k in zip(out["classes"], keep_cls) if k]
    return out


def model_probs(data: dict, views: list[str]) -> np.ndarray:
    """Average of the per-view probabilities, each with the checkpoint's own temperature."""
    missing = [v for v in views if v not in data["views"]]
    if missing:
        raise SystemExit(f"logits for views {missing} were not saved; rerun logits.py with those sizes/flips")
    return np.mean([softmax(data["logits"][data["views"].index(v)], data["temperature"]) for v in views], axis=0)


def crop_index(classes: list[str]) -> tuple[np.ndarray, list[str]]:
    crops = sorted({c.split("__")[0] for c in classes})
    return np.array([crops.index(c.split("__")[0]) for c in classes]), crops


def crop_given(probs: np.ndarray, labels: np.ndarray, class_crop: np.ndarray) -> np.ndarray:
    """Exactly backend/cropwise_api/diagnosis.py: only the given crop's classes can be answered. They are renormalised
    when the crop holds at least MIN_CROP_MASS of the probability; below that they keep their raw (low) probabilities,
    so the answer is not confident and the app says "not sure"."""
    given = class_crop[labels]
    mask = class_crop[None, :] == given[:, None]
    out = np.where(mask, probs, 0.0)
    mass = out.sum(axis=1)
    ok = mass >= MIN_CROP_MASS
    out[ok] /= mass[ok, None]
    return out


def metrics(pred: np.ndarray, labels: np.ndarray, n_classes: int) -> dict:
    tp = np.bincount(labels[pred == labels], minlength=n_classes).astype(float)
    pc = np.bincount(pred, minlength=n_classes).astype(float)
    tc = np.bincount(labels, minlength=n_classes).astype(float)
    precision = np.divide(tp, pc, out=np.zeros_like(tp), where=pc > 0)
    recall = np.divide(tp, tc, out=np.zeros_like(tp), where=tc > 0)
    f1 = np.divide(2 * precision * recall, precision + recall, out=np.zeros_like(tp), where=precision + recall > 0)
    return {"accuracy": float((pred == labels).mean()), "macro_precision": float(precision.mean()),
            "macro_recall": float(recall.mean()), "macro_f1": float(f1.mean()), "errors": int((pred != labels).sum())}


def fit_temperature(probs: np.ndarray, labels: np.ndarray) -> float:
    """Temperature on the log of the averaged probabilities, by golden-section search on validation NLL."""
    logp = np.log(np.clip(probs, 1e-12, 1.0))

    def nll(t: float) -> float:
        return float(-np.log(np.clip(softmax(logp, t)[np.arange(len(labels)), labels], 1e-12, 1.0)).mean())

    lo, hi = 0.25, 4.0
    g = (5 ** 0.5 - 1) / 2
    for _ in range(60):
        a, b = hi - g * (hi - lo), lo + g * (hi - lo)
        if nll(a) < nll(b):
            hi = b
        else:
            lo = a
    return (lo + hi) / 2


def combine(datas: dict, config: dict) -> np.ndarray:
    total = sum(config["weights"].values())
    return sum(config["weights"][run] / total * model_probs(datas[run], config["views"][run]) for run in config["weights"])


def candidates(runs: list[str]) -> list[dict]:
    out = []
    for run in runs:
        for name, views in VIEW_SETS.items():
            out.append({"label": f"{run} [{name}]", "weights": {run: 1.0}, "views": {run: views}})
    if len(runs) == 2:
        a, b = runs
        for va in ("224", "224+h"):
            for vb in VIEW_SETS:
                for w in WEIGHTS:
                    out.append({"label": f"{1 - w:.1f}×{a} [{va}] + {w:.1f}×{b} [{vb}]",
                                "weights": {a: round(1 - w, 2), b: w}, "views": {a: VIEW_SETS[va], b: VIEW_SETS[vb]}})
    return out


def select(args) -> None:
    datas = {run: load(run, "validation", args.labels_release, args.exclude_crops) for run in args.runs}
    ref = datas[args.runs[0]]
    if any(not np.array_equal(d["image_ids"], ref["image_ids"]) or d["classes"] != ref["classes"] for d in datas.values()):
        raise SystemExit("the runs' validation logits cover different images or classes")
    labels, classes = ref["labels"], ref["classes"]
    class_crop, _ = crop_index(classes)
    rows = []
    for cand in candidates(args.runs):
        probs = combine(datas, cand)
        m_all = metrics(probs.argmax(1), labels, len(classes))
        m_crop = metrics(crop_given(probs, labels, class_crop).argmax(1), labels, len(classes))
        rows.append((cand, m_all, m_crop))
    views = lambda r: -sum(len(v) for v in r[0]["views"].values())  # on a tie, the setup with fewer passes wins
    key = (lambda r: (r[2]["macro_f1"], r[2]["accuracy"], views(r))) if args.crop_given else (lambda r: (r[1]["macro_f1"], r[1]["accuracy"], views(r)))
    rows.sort(key=key, reverse=True)
    print(f"{len(rows)} candidates on {len(labels)} validation images (sorted by {'crop-given' if args.crop_given else 'all-class'} macro-F1)")
    print(f"{'configuration':78s}  all-class acc / mF1 / err   crop-given acc / mF1 / err")
    baseline = next(r for r in rows if r[0]["label"] == f"{args.runs[-1]} [224]")
    for cand, a, c in rows[: args.show] + ([baseline] if baseline not in rows[: args.show] else []):
        print(f"{cand['label'][:78]:78s}  {a['accuracy']:.4f} {a['macro_f1']:.4f} {a['errors']:4d}    {c['accuracy']:.4f} {c['macro_f1']:.4f} {c['errors']:4d}")
    best = rows[0][0]
    best_probs = combine(datas, best)
    t = fit_temperature(best_probs, labels)
    doc = {
        "name": args.name,
        # the release whose labels were scored (its class counts are used by reliability.py)
        "release_id": args.labels_release or json.loads((CKPT / args.runs[-1] / "run.json").read_text())["release_id"],
        "weights": best["weights"],
        "views": best["views"],
        "temperature": t,
        "min_crop_mass": MIN_CROP_MASS,
        "excluded_crops": args.exclude_crops,
        "labels_release": args.labels_release,
        "selected_on": "validation",
        "selection_metric": "crop-given macro-F1, then accuracy" if args.crop_given else "macro-F1, then accuracy",
        "validation": {"all_classes": rows[0][1], "crop_given": rows[0][2]},
        "baseline_validation": {"label": baseline[0]["label"], "all_classes": baseline[1], "crop_given": baseline[2]},
        "candidates_tried": len(rows),
        "note": "Views are '<size>:<flip>': Resize(size + 32), CenterCrop(size), flip h = left-right, v = up-down. "
                "Probabilities are averaged per model (each with its checkpoint temperature), weighted across models, "
                "then sharpened or softened by `temperature` on their log.",
    }
    args.config.write_text(json.dumps(doc, indent=2) + "\n")
    print(f"\nchosen: {best['label']}  temperature {t:.3f}\nwrote {args.config}")
    sizes = sorted({v.split(':')[0] for vs in best["views"].values() for v in vs})
    flips = sorted({v.split(':')[1] for vs in best["views"].values() for v in vs})
    print(f"next: ml/.venv/bin/python ml/src/evaluation/logits.py --runs {' '.join(best['weights'])} --split test "
          f"--sizes {' '.join(sizes)} --flips {' '.join(flips)}")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def apply(args) -> None:
    cfg = json.loads(args.config.read_text())
    args.name = cfg["name"]
    runs = list(cfg["weights"])
    datas = {run: load(run, args.split, cfg.get("labels_release"), cfg.get("excluded_crops")) for run in runs}
    ref = datas[runs[0]]
    labels, classes = ref["labels"], ref["classes"]
    class_crop, _ = crop_index(classes)
    probs = softmax(np.log(np.clip(combine(datas, cfg), 1e-12, 1.0)), cfg["temperature"])
    if args.crop_given:
        probs = crop_given(probs, labels, class_crop)
    pred = probs.argmax(1)
    out = CKPT / args.name
    out.mkdir(parents=True, exist_ok=True)
    with (out / f"scored_{args.split}.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["image_id", "true_label", "predicted_label", "predicted_score"])
        for i in range(len(labels)):
            w.writerow([ref["image_ids"][i], classes[labels[i]], classes[pred[i]], f"{probs[i, pred[i]]:.6f}"])
    members = {run: json.loads((CKPT / run / "run.json").read_text()) for run in runs}
    timings = [json.loads((CKPT / run / f"timing_{args.split}.json").read_text()) for run in runs]
    n_views = {run: len(cfg["views"][run]) for run in runs}
    m = metrics(pred, labels, len(classes))
    run_doc = {
        "model": "ensemble", "architecture": "ensemble", "release_id": cfg["release_id"], "seed": members[runs[-1]]["seed"],
        "members": {run: {"architecture": members[run].get("architecture", "torchvision.efficientnet_b0"),
                          "weight": cfg["weights"][run], "views": cfg["views"][run],
                          "checkpoint_sha256": sha256(CKPT / run / "best.pt")} for run in runs},
        "temperature": cfg["temperature"], "crop_given": args.crop_given, "min_crop_mass": cfg["min_crop_mass"],
        "excluded_crops": cfg.get("excluded_crops") or [], "labels_release": cfg.get("labels_release"),
        "class_to_idx": {c: i for i, c in enumerate(classes)},
        "training_seconds": sum(members[r]["training_seconds"] for r in runs),
        f"{args.split}_metrics": {k: m[k] for k in ("accuracy", "macro_precision", "macro_recall", "macro_f1")},
        "selection": {k: cfg[k] for k in ("selected_on", "selection_metric", "candidates_tried")},
        "warning": "Publisher labels are experimental; internal source-split metrics, not field accuracy. "
                   + ("Crop-given: the prediction is chosen among the photo's crop's classes, as in the app." if args.crop_given else ""),
    }
    run_path = out / "run.json"
    if run_path.exists():
        old = json.loads(run_path.read_text())
        old.update({k: v for k, v in run_doc.items() if not k.endswith("_metrics")})
        old[f"{args.split}_metrics"] = run_doc[f"{args.split}_metrics"]
        run_doc = old
    run_path.write_text(json.dumps(run_doc, indent=2) + "\n")
    # Latency: the members run one after another, once per view. Forward passes only, as in score.py.
    timing = {
        "split": args.split, "batch_size": 1, "includes_preprocessing": False,
        "inference_mean_ms": sum(t["inference_mean_ms"] * n_views[r] for t, r in zip(timings, runs)),
        "inference_p95_ms": sum(t["inference_p95_ms"] * n_views[r] for t, r in zip(timings, runs)),
        "estimated_from": "member forward-pass latency × number of views (224 px measurement; larger views are slower)",
        "device_name": timings[-1]["device_name"],
        "parameter_count": sum(t["parameter_count"] for t in timings),
        "checkpoint_bytes": sum(t["checkpoint_bytes"] for t in timings),
    }
    (out / f"timing_{args.split}.json").write_text(json.dumps(timing, indent=2) + "\n")
    print(f"{args.split}: accuracy {m['accuracy']:.4f} macro-F1 {m['macro_f1']:.4f} errors {m['errors']}  → {out}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("select")
    s.add_argument("--runs", nargs="+", required=True, help="one or two runs; with two, the last is the main model")
    s.add_argument("--name", required=True, help="run id of the result, e.g. run2_tta_v1 or ensemble_v1")
    s.add_argument("--config", type=Path, default=SERVING, help="where to write the choice (default: the served config)")
    s.add_argument("--show", type=int, default=15)
    s.add_argument("--all-classes", dest="crop_given", action="store_false", help="select on all-class scores instead")
    s.add_argument("--exclude-crops", nargs="*", default=[], help="crops the app does not offer: their classes and photos are dropped")
    s.add_argument("--labels-release", help="take validation labels from this release (e.g. after a manual label review)")
    a = sub.add_parser("apply")
    a.add_argument("--config", type=Path, default=SERVING, help="the frozen choice to apply (its name is the run id)")
    a.add_argument("--split", choices=["validation", "test"], required=True)
    a.add_argument("--all-classes", dest="crop_given", action="store_false", help="score without the crop the farmer gives")
    args = p.parse_args()
    {"select": select, "apply": apply}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
