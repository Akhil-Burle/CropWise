"""Find likely wrong labels in the TRAINING split with out-of-fold predictions (confident learning).

A model scored on its own training photos has memorised them, so it rarely disagrees with a wrong label.
Here every training photo is scored by a model that never saw it: the train split is cut into K folds by
capture group (related photos stay together), K small models are each trained without one fold, and
each scores the fold it did not see. Then a photo is flagged when the model is more confident in another
class than that class's typical confidence, and less confident in the given label than that label's typical
confidence (Northcutt et al., "Confident Learning", JAIR 2021, the "confident joint" off-diagonal).

  # 1. make the K fold bundles (no training; seconds)
  ml/.venv/bin/python ml/src/data/oof.py prepare
  # 2. train and score each fold: prints the commands, or runs them one after another with --run
  ml/.venv/bin/python ml/src/data/oof.py train            # add --run to start them (about 2 hours on the Arc GPU)
  # 3. combine the K held-out scores into one review list for review_images.py
  ml/.venv/bin/python ml/src/data/oof.py collect

The same rule is applied to the VALIDATION split with the served models, which never trained on it:
  ml/.venv/bin/python ml/src/data/oof.py collect --validation-only     # both runs together (ensemble config)
Nothing is relabelled or removed. The lists go to a person through review_images.py and apply_review.py.
The test split is never touched.
"""
from __future__ import annotations
import argparse
import csv
import json
import random
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ML = Path(__file__).resolve().parents[2]
REVIEW_FIELDS = ["image_id", "relative_path", "label", "predicted_class", "crop_id", "predicted_crop", "same_crop",
                 "condition_type", "predicted_condition_type", "disease_predicted_healthy", "dataset_id", "source_label",
                 "license", "annotation_status", "review_flags", "decision", "review_notes", "predicted_score"]
# Fast recipe for the fold models: they only need to be good enough to disagree with wrong labels.
FOLD_TRAIN_ARGS = ["--arch", "efficientnet_b0", "--epochs", "4", "--batch-size", "64"]


def release_dir(release: str) -> Path:
    return ML / "data/processed/releases" / release


def latest_release() -> str:
    return json.loads((ML / "data/processed/latest.json").read_text())["release_id"]


def assign_folds(rows: list[dict], k: int, seed: int) -> dict[str, int]:
    """group_id → fold. Groups of each class are dealt round-robin from a shuffled list, so a class with at least
    two groups always keeps training photos in every fold. A group goes with its most common label."""
    label_counts = defaultdict(Counter)
    for r in rows:
        label_counts[r["group_id"]][r["label"]] += 1
    by_label = defaultdict(list)
    for g, counts in label_counts.items():
        by_label[counts.most_common(1)[0][0]].append(g)
    rng = random.Random(seed)
    fold_of, load = {}, [0] * k
    for label in sorted(by_label):
        groups = sorted(by_label[label])
        rng.shuffle(groups)
        # start where the folds are lightest, so the folds stay about the same size
        start = min(range(k), key=lambda i: load[i])
        for n, g in enumerate(groups):
            f = (start + n) % k
            fold_of[g] = f
            load[f] += sum(label_counts[g].values())
    return fold_of


def fold_dir(release: str, fold: int) -> Path:
    return ML / "data/processed/oof" / release / f"fold_{fold}"


def prepare(args) -> None:
    src = release_dir(args.release)
    with (src / "train.csv").open(newline="") as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    fold_of = assign_folds(rows, args.folds, args.seed)
    for k in range(args.folds):
        out = fold_dir(args.release, k)
        out.mkdir(parents=True, exist_ok=True)
        (out / "imagefolder").mkdir(exist_ok=True)  # train.py checks the bundle layout; images are read from ml/
        for name in ("class_to_idx.json", "summary.json", "class_counts.csv"):
            shutil.copyfile(src / name, out / name)
        train = [r for r in rows if fold_of[r["group_id"]] != k]
        held = [r for r in rows if fold_of[r["group_id"]] == k]
        missing = sorted({r["label"] for r in rows} - {r["label"] for r in train})
        if missing:
            raise SystemExit(f"fold {k}: no training photos left for {missing[:3]}")
        for name, part in (("train.csv", train), ("validation.csv", held), ("test.csv", held)):
            with (out / name).open("w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                w.writerows(part)
        print(f"fold {k}: train {len(train)}, held out {len(held)} → {out}")
    (ML / "data/processed/oof" / args.release / "folds.json").write_text(json.dumps(
        {"release_id": args.release, "folds": args.folds, "seed": args.seed, "train_args": FOLD_TRAIN_ARGS}, indent=2) + "\n")


def fold_commands(release: str, k: int, py: str) -> list[list[str]]:
    d, run = fold_dir(release, k), f"oof_{release}_fold_{k}"
    out = ML / "checkpoints/cnn" / run
    return [
        [py, str(ML / "src/models/cnn/train.py"), "--release", release, "--dataset-dir", str(d), "--output-dir", str(out), *FOLD_TRAIN_ARGS],
        [py, str(ML / "src/evaluation/logits.py"), "--runs", run, "--split", "train", "--manifest", str(d / "validation.csv"),
         "--out", str(d / "heldout_logits.npz")],
    ]


def train(args) -> None:
    meta = json.loads((ML / "data/processed/oof" / args.release / "folds.json").read_text())
    py = sys.executable
    for k in range(meta["folds"]):
        if (fold_dir(args.release, k) / "heldout_logits.npz").exists():
            print(f"fold {k}: done")
            continue
        for cmd in fold_commands(args.release, k, py):
            print("$ " + " ".join(cmd), flush=True)
            if args.run:
                subprocess.run(cmd, check=True)


def softmax(z):
    import numpy as np
    z = z.astype(np.float64)
    z -= z.max(axis=-1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=-1, keepdims=True)


def confident_errors(probs, labels, n_classes: int) -> list[tuple[int, int, float, float]]:
    """(row, suggested class, p(suggested), p(given)) for every off-diagonal entry of the confident joint."""
    import numpy as np
    thresholds = np.array([probs[labels == c, c].mean() if (labels == c).any() else 1.0 for c in range(n_classes)])
    above = probs >= thresholds[None, :]
    out = []
    for i in range(len(labels)):
        cands = np.flatnonzero(above[i])
        if not len(cands):
            continue
        best = cands[np.argmax(probs[i, cands])]
        if best != labels[i] and probs[i, labels[i]] < thresholds[labels[i]]:
            out.append((i, int(best), float(probs[i, best]), float(probs[i, labels[i]])))
    return out


def write_review(path: Path, flagged, rows_by_id: dict, image_ids, classes, source: str) -> None:
    items = []
    for i, c, p_new, p_given in flagged:
        r = rows_by_id[str(image_ids[i])]
        pred = classes[c]
        crop = pred.split("__")[0]
        items.append({**{k: r.get(k, "") for k in REVIEW_FIELDS}, "predicted_class": pred, "predicted_crop": crop,
                      "same_crop": str(crop == r["crop_id"]),
                      "disease_predicted_healthy": str(pred.endswith("__healthy") and r["condition_type"] != "healthy"),
                      "review_flags": f"{source};p_label={p_given:.3f}", "decision": "", "review_notes": "",
                      "predicted_score": f"{p_new:.4f}", "_margin": p_new - p_given})
    items.sort(key=lambda x: -x["_margin"])
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=REVIEW_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(items)
    by = Counter(x["label"].split("__")[0] for x in items)
    print(f"{len(items)} candidates → {path}\n  by crop: {dict(by.most_common(8))}")


def collect(args) -> None:
    import numpy as np
    out_dir = ML / "results" / "label_review"
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.validation_only:
        sys.path.insert(0, str(ML / "src/evaluation"))
        from ensemble import combine, load  # noqa: E402
        cfg = json.loads(Path(args.config).read_text())
        datas = {run: load(run, "validation") for run in cfg["weights"]}
        ref = next(iter(datas.values()))
        probs = combine(datas, cfg)
        with (release_dir(cfg["release_id"]) / "validation.csv").open(newline="") as f:
            rows = {r["image_id"]: r for r in csv.DictReader(f)}
        flagged = confident_errors(probs, ref["labels"], len(ref["classes"]))
        write_review(out_dir / f"validation_candidates_{cfg['name']}.csv", flagged, rows, ref["image_ids"], ref["classes"], f"confident_learning:{cfg['name']}")
        return
    meta = json.loads((ML / "data/processed/oof" / args.release / "folds.json").read_text())
    parts = []
    for k in range(meta["folds"]):
        f = fold_dir(args.release, k) / "heldout_logits.npz"
        if not f.exists():
            raise SystemExit(f"fold {k} has no held-out logits yet: run `oof.py train --run` first")
        d = np.load(f, allow_pickle=False)
        parts.append((softmax(d["logits"][0]), d["labels"].astype(np.int64), d["image_ids"], [str(c) for c in d["classes"]]))
    probs = np.concatenate([p[0] for p in parts])
    labels = np.concatenate([p[1] for p in parts])
    ids = np.concatenate([p[2] for p in parts])
    classes = parts[0][3]
    acc = float((probs.argmax(1) == labels).mean())
    print(f"out-of-fold accuracy on {len(labels)} training photos: {acc:.4f}")
    with (release_dir(args.release) / "train.csv").open(newline="") as f:
        rows = {r["image_id"]: r for r in csv.DictReader(f)}
    flagged = confident_errors(probs, labels, len(classes))
    write_review(out_dir / f"train_candidates_oof_{args.release}.csv", flagged, rows, ids, classes, "confident_learning:out_of_fold")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("prepare", "train", "collect"):
        s = sub.add_parser(name)
        s.add_argument("--release", default=None)
        if name == "prepare":
            s.add_argument("--folds", type=int, default=5)
            s.add_argument("--seed", type=int, default=13)
        if name == "train":
            s.add_argument("--run", action="store_true", help="run the commands instead of printing them")
        if name == "collect":
            s.add_argument("--validation-only", action="store_true")
            s.add_argument("--config", default=str(ML / "configs/cnn_serving_ensemble.json"),
                           help="models used for the validation list (default: both runs; neither trained on validation)")
    args = p.parse_args()
    args.release = args.release or latest_release()
    {"prepare": prepare, "train": train, "collect": collect}[args.cmd](args)


if __name__ == "__main__":
    main()
