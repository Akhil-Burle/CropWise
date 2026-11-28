"""Paired comparison of two exported runs on the same test images (standard library only).

  python3 ml/src/evaluation/compare_runs.py --a d053c9012200c857 --b d053c9012200c857_convnext_tiny
  python3 ml/src/evaluation/compare_runs.py --model-a cnn --a d053c9012200c857_convnext_tiny \
      --model-b vit --b d053c9012200c857_vit_b_16

Reads ml/results/predictions.csv (written by export.py) and joins the two runs image by image. With
--split validation it reads ml/checkpoints/<family>/<run>/scored_validation.csv (written by score.py) instead. Writes
ml/results/comparisons/<model>_<a>__vs__<b>_<dataset>.json with:
  - accuracy, macro precision/recall/F1 of each run, with 95% bootstrap intervals (images resampled
    with replacement, the same resample for both runs, so the interval of the difference is paired),
  - McNemar's exact test on the images one run gets right and the other wrong,
  - per-class F1 of both runs and the change, sorted by change,
  - per-crop accuracy, and the confusions each run makes most often.
Both runs must have been scored on the same images (same split_id and dataset_id); the script refuses otherwise.
Use it only on the test split after all choices were made on validation; it does not select anything.
"""
from __future__ import annotations
import argparse
import csv
import json
import math
import random
from collections import Counter, defaultdict
from pathlib import Path

ML = Path(__file__).resolve().parents[2]
RESULTS = ML / "results"


def macro(true: list[str], pred: list[str], classes: list[str]) -> dict:
    """Macro averages over every class in `classes` (a class with no images or predictions counts 0),
    the same convention as export.py and train.py."""
    tp, fp, fn = Counter(), Counter(), Counter()
    for t, p in zip(true, pred):
        if t == p:
            tp[t] += 1
        else:
            fp[p] += 1
            fn[t] += 1
    precision = recall = f1 = 0.0
    per_class = {}
    for c in classes:
        p = tp[c] / (tp[c] + fp[c]) if tp[c] + fp[c] else 0.0
        r = tp[c] / (tp[c] + fn[c]) if tp[c] + fn[c] else 0.0
        f = 2 * p * r / (p + r) if p + r else 0.0
        per_class[c] = {"precision": p, "recall": r, "f1": f, "support": tp[c] + fn[c]}
        precision, recall, f1 = precision + p, recall + r, f1 + f
    n = len(classes)
    return {"accuracy": sum(tp.values()) / len(true) if true else 0.0, "macro_precision": precision / n,
            "macro_recall": recall / n, "macro_f1": f1 / n, "per_class": per_class}


def mcnemar_exact(b_only: int, a_only: int) -> float:
    """Two-sided exact McNemar p-value: discordant pairs under H0 are Binomial(n, 0.5)."""
    n = b_only + a_only
    if n == 0:
        return 1.0
    k = min(b_only, a_only)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def bootstrap(rows: list[tuple[str, str, str]], classes: list[str], rounds: int, seed: int) -> dict:
    """Percentile 95% intervals for each metric of A, of B and of B − A, from one paired resample per round."""
    rng = random.Random(seed)
    n = len(rows)
    keys = ("accuracy", "macro_precision", "macro_recall", "macro_f1")
    draws = {f"{w}_{k}": [] for w in ("a", "b", "diff") for k in keys}
    for _ in range(rounds):
        sample = [rows[rng.randrange(n)] for _ in range(n)]
        t = [s[0] for s in sample]
        ma, mb = macro(t, [s[1] for s in sample], classes), macro(t, [s[2] for s in sample], classes)
        for k in keys:
            draws[f"a_{k}"].append(ma[k])
            draws[f"b_{k}"].append(mb[k])
            draws[f"diff_{k}"].append(mb[k] - ma[k])
    out = {}
    for name, values in draws.items():
        values.sort()
        out[name] = [values[int(0.025 * (rounds - 1))], values[int(0.975 * (rounds - 1))]]
    return out


def read_run(path: Path, run_id: str, dataset_id: str, model: str = "cnn") -> dict[str, dict]:
    with path.open(newline="") as f:
        rows = {r["image_id"]: r for r in csv.DictReader(f)
                if r["run_id"] == run_id and r["dataset_id"] == dataset_id and r["model_id"] == model}
    if not rows:
        raise SystemExit(f"no rows for run {run_id!r} / dataset {dataset_id!r} in {path}")
    return rows


def read_scored(run_id: str, split: str, model: str = "cnn") -> dict[str, dict]:
    run_dir = ML / "checkpoints" / model / run_id
    release = json.loads((run_dir / "run.json").read_text())["release_id"]
    with (run_dir / f"scored_{split}.csv").open(newline="") as f:
        return {r["image_id"]: {**r, "split_id": release} for r in csv.DictReader(f)}


def compare(a: dict[str, dict], b: dict[str, dict], classes: list[str], rounds: int, seed: int) -> dict:
    if set(a) != set(b):
        raise SystemExit(f"the runs were scored on different images ({len(set(a) ^ set(b))} differ)")
    if {r["split_id"] for r in a.values()} != {r["split_id"] for r in b.values()}:
        raise SystemExit("the runs use different split releases")
    ids = sorted(a)
    rows = []
    for i in ids:
        if a[i]["true_label"] != b[i]["true_label"]:
            raise SystemExit(f"{i}: the runs disagree about the true label")
        rows.append((a[i]["true_label"], a[i]["predicted_label"], b[i]["predicted_label"]))
    true = [r[0] for r in rows]
    ma, mb = macro(true, [r[1] for r in rows], classes), macro(true, [r[2] for r in rows], classes)
    a_right = [r[0] == r[1] for r in rows]
    b_right = [r[0] == r[2] for r in rows]
    b_only = sum(br and not ar for ar, br in zip(a_right, b_right))
    a_only = sum(ar and not br for ar, br in zip(a_right, b_right))
    crop = lambda label: label.split("__")[0]
    by_crop = defaultdict(lambda: [0, 0, 0])
    for t, pa, pb in rows:
        c = by_crop[crop(t)]
        c[0] += 1
        c[1] += t == pa
        c[2] += t == pb
    confusions = {}
    for name, idx in (("a", 1), ("b", 2)):
        pairs = Counter((r[0], r[idx]) for r in rows if r[0] != r[idx])
        confusions[name] = [{"true": t, "predicted": p, "count": n} for (t, p), n in pairs.most_common(15)]
    per_class = sorted(
        ({"class": c, "support": ma["per_class"][c]["support"], "f1_a": ma["per_class"][c]["f1"], "f1_b": mb["per_class"][c]["f1"],
          "change": mb["per_class"][c]["f1"] - ma["per_class"][c]["f1"]} for c in classes),
        key=lambda x: x["change"],
    )
    metric = lambda m: {k: m[k] for k in ("accuracy", "macro_precision", "macro_recall", "macro_f1")}
    return {
        "images": len(rows),
        "classes": len(classes),
        "a": metric(ma),
        "b": metric(mb),
        "difference_b_minus_a": {k: mb[k] - ma[k] for k in metric(ma)},
        "bootstrap_95": {"rounds": rounds, "seed": seed, **bootstrap(rows, classes, rounds, seed)} if rounds else None,
        "mcnemar": {"both_right": sum(x and y for x, y in zip(a_right, b_right)), "both_wrong": sum(not x and not y for x, y in zip(a_right, b_right)),
                    "only_b_right": b_only, "only_a_right": a_only, "p_value_exact": mcnemar_exact(b_only, a_only)},
        "errors": {"a": a_right.count(False), "b": b_right.count(False)},
        "same_crop_errors": {"a": sum(crop(r[0]) == crop(r[1]) for r in rows if r[0] != r[1]),
                             "b": sum(crop(r[0]) == crop(r[2]) for r in rows if r[0] != r[2])},
        "per_crop": {c: {"images": v[0], "accuracy_a": v[1] / v[0], "accuracy_b": v[2] / v[0]} for c, v in sorted(by_crop.items())},
        "per_class": per_class,
        "top_confusions": confusions,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--a", required=True, help="baseline run id (as in ml/results/predictions.csv)")
    p.add_argument("--b", required=True, help="new run id")
    p.add_argument("--model", default="cnn", choices=["cnn", "vit"], help="family of both runs unless overridden")
    p.add_argument("--model-a", choices=["cnn", "vit"], help="baseline family (default: --model)")
    p.add_argument("--model-b", choices=["cnn", "vit"], help="new run family (default: --model)")
    p.add_argument("--class-map", type=Path, help="class_to_idx.json if the prepared release is not on this machine")
    p.add_argument("--dataset-id", default="internal_test")
    p.add_argument("--split", choices=["test", "validation"], default="test",
                   help="validation: compare scored_validation.csv of the two checkpoints")
    p.add_argument("--bootstrap", type=int, default=1000, help="resampling rounds (0 = skip)")
    p.add_argument("--seed", type=int, default=20261128)
    args = p.parse_args()
    if args.bootstrap < 0:
        p.error("bootstrap cannot be negative")
    family_a, family_b = args.model_a or args.model, args.model_b or args.model
    family_label = family_a if family_a == family_b else f"{family_a}_vs_{family_b}"
    if args.split == "test":
        a = read_run(RESULTS / "predictions.csv", args.a, args.dataset_id, family_a)
        b = read_run(RESULTS / "predictions.csv", args.b, args.dataset_id, family_b)
    else:
        a, b = read_scored(args.a, "validation", family_a), read_scored(args.b, "validation", family_b)
        args.dataset_id = "internal_validation"
    split = next(iter(a.values()))["split_id"]
    # Every class of the release counts in the macro average, as in export.py and train.py.
    map_path = args.class_map or ML / "data/processed/releases" / split / "class_to_idx.json"
    class_map = json.loads(map_path.read_text())
    classes = [c for c, _ in sorted(class_map.items(), key=lambda kv: kv[1])]
    report = {"model": family_label, "model_a": family_a, "model_b": family_b,
              "dataset_id": args.dataset_id, "run_a": args.a, "run_b": args.b,
              **compare(a, b, classes, args.bootstrap, args.seed)}
    target = RESULTS / "comparisons" / f"{family_label}_{args.a}__vs__{args.b}_{args.dataset_id}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2) + "\n")
    d, m = report["difference_b_minus_a"], report["mcnemar"]
    print(f"{report['images']} images, {report['classes']} classes")
    for k in ("accuracy", "macro_f1"):
        print(f"  {k}: A {report['a'][k]:.4f}  B {report['b'][k]:.4f}  B−A {d[k]:+.4f}"
              + (f"  95% CI of B−A {report['bootstrap_95'][f'diff_{k}'][0]:+.4f} … {report['bootstrap_95'][f'diff_{k}'][1]:+.4f}" if report["bootstrap_95"] else ""))
    print(f"  McNemar: only B right {m['only_b_right']}, only A right {m['only_a_right']}, exact p = {m['p_value_exact']:.2g}")
    print("wrote", target)


if __name__ == "__main__":
    main()
