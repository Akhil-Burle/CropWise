"""Draw the report figures from the saved results (no training, no GPU, no randomness).

  ml/.venv/bin/python ml/src/evaluation/figures.py                 # all figures, PNG + PDF → ml/results/figures/
  ml/.venv/bin/python ml/src/evaluation/figures.py --only training reliability --formats png

Every number in a figure is read from files in ml/results/ (histories, comparisons, per-class metrics, confusion
matrices, calibration files) or from the saved validation scores in ml/checkpoints/cnn/<run>/scored_validation.csv.
A figure whose inputs are missing is skipped with a message, so the script also works on a fresh clone.
Needs matplotlib (ml/requirements-train.txt). Captions and sources: ml/results/figures/README.md.
"""
from __future__ import annotations
import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, LogNorm  # noqa: E402
from matplotlib.ticker import FuncFormatter, MaxNLocator  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

ML = Path(__file__).resolve().parents[2]
RESULTS = ML / "results"
FIGURES = RESULTS / "figures"
CKPT = ML / "checkpoints" / "cnn"

RUN1, RUN2 = "d053c9012200c857", "d053c9012200c857_convnext_tiny"
TTA, ENS, SERVED = "run2_tta_v1", "ensemble_v1", "run2_tta_23crops_v1"
LABEL = {RUN1: "Run 1: EfficientNet-B0", RUN2: "Run 2: ConvNeXt-Tiny", TTA: "Run 2 + flip averaging",
         ENS: "Run 1 + run 2 average", SERVED: "Served, 23 crops"}
# Okabe-Ito colour-blind-safe palette
COLOR = {RUN1: "#E69F00", RUN2: "#0072B2", TTA: "#009E73", ENS: "#CC79A7", SERVED: "#D55E00"}
EXCLUDED_COLOR = "#B22222"
MIN_BIN = 20  # reliability-diagram bins with fewer photos are too noisy to plot

plt.rcParams.update({
    "figure.dpi": 100, "font.size": 10, "axes.titlesize": 11, "axes.titleweight": "bold", "axes.labelsize": 10,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.alpha": 0.3, "grid.linewidth": 0.6,
    "legend.frameon": False, "savefig.facecolor": "white",
})


class Missing(Exception):
    """An input file for a figure does not exist."""


# ------------------------------------------------------------------ data helpers (pure; tested)

def shown(path: Path) -> str:
    try:
        return str(path.relative_to(ML))
    except ValueError:
        return str(path)


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        raise Missing(shown(path))
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def read_json(path: Path) -> dict:
    if not path.exists():
        raise Missing(shown(path))
    return json.loads(path.read_text())


def comparison(a: str, b: str, split: str = "test") -> dict:
    return read_json(RESULTS / "comparisons" / f"cnn_{a}__vs__{b}_internal_{split}.json")


def excluded_crops() -> list[str]:
    path = ML / "configs" / "cnn_serving.json"
    return list(json.loads(path.read_text()).get("excluded_crops") or []) if path.exists() else []


def pretty(label: str) -> str:
    crop, _, disease = label.partition("__leaf__")
    return f"{crop.replace('_', ' ')} · {disease.replace('_unspecified', '').replace('_', ' ')}"


def crop_of(label: str) -> str:
    return label.split("__")[0]


def reliability_bins(scores, correct, n_bins: int = 10) -> list[tuple[int, float, float]]:
    """(count, mean confidence, accuracy) for each equal-width confidence bin that holds at least one photo."""
    scores, correct = np.asarray(scores, dtype=float), np.asarray(correct, dtype=float)
    index = np.minimum((scores * n_bins).astype(int), n_bins - 1)
    out = []
    for b in range(n_bins):
        mask = index == b
        if mask.any():
            out.append((int(mask.sum()), float(scores[mask].mean()), float(correct[mask].mean())))
    return out


def crop_blocks(labels: list[str]) -> list[tuple[str, int, int]]:
    """(crop, first index, one past last index) for each run of consecutive classes of the same crop."""
    blocks, start = [], 0
    for i in range(1, len(labels) + 1):
        if i == len(labels) or crop_of(labels[i]) != crop_of(labels[start]):
            blocks.append((crop_of(labels[start]), start, i))
            start = i
    return blocks


def read_confusion(name: str) -> tuple[list[str], np.ndarray]:
    rows = read_csv(RESULTS / "confusion" / name)
    labels = [r["true\\predicted"] for r in rows]
    return labels, np.array([[int(r[c]) for c in labels] for r in rows])


def top_confusions(labels: list[str], matrix: np.ndarray, n: int = 15) -> list[tuple[str, str, int]]:
    off = matrix.copy()
    np.fill_diagonal(off, 0)
    order = np.argsort(off, axis=None)[::-1][:n]
    return [(labels[i], labels[j], int(off[i, j])) for i, j in (np.unravel_index(k, off.shape) for k in order) if off[i, j] > 0]


def save(fig, name: str, formats: list[str]) -> None:
    FIGURES.mkdir(parents=True, exist_ok=True)
    for ext in formats:
        fig.savefig(FIGURES / f"{name}.{ext}", dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"wrote ml/results/figures/{name}.{'/'.join(formats)}")


# ------------------------------------------------------------------ figures

def fig_training(formats):
    """Epoch histories of run 1 and run 2: validation scores, learning-rate schedule, loss."""
    hist = {r: read_csv(RESULTS / "history" / f"cnn_{r}_history.csv") for r in (RUN1, RUN2)}
    fig, ax = plt.subplots(2, 2, figsize=(10.5, 7.2), constrained_layout=True)
    for run, rows in hist.items():
        ep = np.array([int(r["epoch"]) for r in rows])
        col = lambda k: np.array([float(r[k]) for r in rows])
        best = int(np.argmax(col("validation_macro_f1")))
        for a, key, title in ((ax[0, 0], "validation_macro_f1", "Validation macro-F1"), (ax[0, 1], "validation_accuracy", "Validation accuracy")):
            a.plot(ep, col(key), "-o", ms=4, color=COLOR[run], label=LABEL[run])
            a.plot(ep[best], col(key)[best], "*", ms=14, color=COLOR[run], mec="black", mew=0.8, zorder=5)
            a.set_title(title)
        ax[1, 0].plot(ep, col("learning_rate"), "-o", ms=4, color=COLOR[run], label=LABEL[run])
        ax[1, 1].plot(ep, col("train_loss"), "--", color=COLOR[run], label=f"{LABEL[run].split(':')[0]} train")
        ax[1, 1].plot(ep, col("validation_loss"), "-", color=COLOR[run], label=f"{LABEL[run].split(':')[0]} validation")
    ax[0, 0].set_ylim(0.75, 0.95)
    ax[0, 1].set_ylim(0.90, 0.98)
    ax[1, 0].set_yscale("log")
    ax[1, 0].set_title("Learning rate (run 1: halved when validation stalls; run 2: warm-up, then cosine)")
    ax[1, 0].title.set_fontsize(9)
    ax[1, 1].set_title("Loss (not comparable between runs)")
    for a in ax.flat:
        a.set_xlabel("epoch")
    ax[1, 1].set_ylabel("cross-entropy")
    ax[0, 0].legend(loc="lower right")
    ax[1, 1].legend(ncol=2, fontsize=8)
    ax[1, 1].text(0.30, 0.36, "Run 2 trains on mixed images with smoothed targets,\nso its loss is higher at equal accuracy.",
                  transform=ax[1, 1].transAxes, fontsize=8, color="0.35", va="center")
    fig.suptitle("Training curves, runs 1 and 2 (★ = checkpoint kept)", fontsize=10.5, y=1.03)
    save(fig, "fig01_training_curves", formats)


def fig_setups(formats):
    """Test accuracy, macro-F1 and errors of every setup, with paired-bootstrap 95% intervals."""
    c12, ctta, cens = comparison(RUN1, RUN2), comparison(RUN2, TTA), comparison(RUN2, ENS)
    setups = [
        (RUN1, c12["a"], c12["bootstrap_95"], "a_", c12["errors"]["a"]),
        (RUN2, c12["b"], c12["bootstrap_95"], "b_", c12["errors"]["b"]),
        (TTA, ctta["b"], ctta["bootstrap_95"], "b_", ctta["errors"]["b"]),
        (ENS, cens["b"], cens["bootstrap_95"], "b_", cens["errors"]["b"]),
    ]
    fig, ax = plt.subplots(1, 3, figsize=(11.5, 3.6), constrained_layout=True, sharey=True)
    y = np.arange(len(setups))[::-1]
    for a, key, title in ((ax[0], "accuracy", "Test accuracy"), (ax[1], "macro_f1", "Test macro-F1")):
        for yi, (run, m, boot, pre, _) in zip(y, setups):
            lo, hi = boot[f"{pre}{key}"]
            a.errorbar(m[key], yi, xerr=[[m[key] - lo], [hi - m[key]]], fmt="o", color=COLOR[run], capsize=4, ms=7)
            a.text(m[key], yi + 0.28, f"{m[key]:.4f}", ha="center", fontsize=8)
        a.set_title(title)
        a.set_xlabel("95% bootstrap interval over test photos")
        a.xaxis.set_major_locator(MaxNLocator(4))
    for yi, (run, _, _, _, errors) in zip(y, setups):
        ax[2].barh(yi, errors, color=COLOR[run], height=0.55)
        ax[2].text(errors + 3, yi, str(errors), va="center", fontsize=9)
    ax[2].set_title("Test errors (of 11,616)")
    ax[2].set_xlim(0, 400)
    ax[0].set_yticks(y)
    ax[0].set_yticklabels([LABEL[r] for r, *_ in setups])
    p = lambda c: c["mcnemar"]["p_value_exact"]
    fmt = lambda v: f"{v:.0e}" if v < 0.001 else f"{v:.2f}"
    verdict = lambda c: f"p = {fmt(p(c))}, {'significant' if p(c) < 0.05 else 'not significant'}"
    fig.suptitle("All 25 crops, same 11,616 test photos. Paired test (McNemar), run 1 → run 2: "
                 f"{verdict(c12)}; run 2 → flip averaging: {verdict(ctta)}; run 2 → run 1+2: {verdict(cens)}.", fontsize=9.5)
    fig.text(0.0, -0.1, "Intervals are per setup; the paired test on the same photos is more sensitive than comparing intervals by eye.\n"
             "Served setup on the 23 crops (different, smaller test set, not comparable): accuracy 0.9946, macro-F1 0.9748, 58 errors.",
             fontsize=8.5, color="0.3")
    save(fig, "fig02_setups_test", formats)


def _scored(run: str) -> tuple[np.ndarray, np.ndarray]:
    rows = read_csv(CKPT / run / "scored_validation.csv")
    return (np.array([float(r["predicted_score"]) for r in rows]), np.array([r["true_label"] == r["predicted_label"] for r in rows]))


def fig_reliability(formats):
    """Calibration of the confidence score, and the accuracy/coverage trade-off the app's thresholds use (validation)."""
    runs = [RUN1, RUN2, TTA, SERVED]
    name = lambda run: LABEL[run] + (" (corrected labels)" if run == SERVED else "")
    style = lambda run: "--" if run == SERVED else "-"
    fig, ax = plt.subplots(1, 3, figsize=(13, 4.2), constrained_layout=True)
    ax[0].plot([0, 1], [0, 1], ":", color="0.4", label="perfect")
    for run in runs:
        try:
            s, c = _scored(run)
        except Missing:
            continue
        bins = [b for b in reliability_bins(s, c) if b[0] >= MIN_BIN]
        ax[0].plot([b[1] for b in bins], [b[2] for b in bins], style(run) + "o", color=COLOR[run], ms=4, label=name(run))
    ax[0].set_xlabel(f"confidence (top-class probability; bins with at least {MIN_BIN} photos)")
    ax[0].set_ylabel("fraction correct")
    ax[0].set_title("Reliability diagram")
    ax[0].legend(fontsize=8, loc="upper left")
    ax[0].set_xlim(0.2, 1.02)
    ax[0].set_ylim(0.2, 1.02)
    for run in runs:
        calib = read_json(RESULTS / "metadata" / f"cnn_{run}_calibration_validation.json")
        curve = calib["curve"]
        ax[1].plot([q["coverage"] for q in curve], [q["accuracy_of_accepted"] for q in curve], style(run), color=COLOR[run], label=name(run))
        if run == SERVED:
            p70, p85 = calib["app_reject_threshold_0.70"], calib["app_sure_threshold_0.85"]
            ax[1].plot([p70["coverage"], p85["coverage"]], [p70["accuracy_of_accepted"], p85["accuracy_of_accepted"]], "s", color="black", ms=6,
                       label="app thresholds 0.70 and 0.85 (served)")
            ax[1].annotate("0.70", (p70["coverage"], p70["accuracy_of_accepted"]), textcoords="offset points", xytext=(0, -14), ha="center", fontsize=8)
            ax[1].annotate("0.85", (p85["coverage"], p85["accuracy_of_accepted"]), textcoords="offset points", xytext=(-5, 8), ha="right", fontsize=8)
    ax[1].set_xlabel("coverage (share of photos answered)")
    ax[1].set_ylabel("accuracy of the answered photos")
    ax[1].set_title("Answering fewer photos raises accuracy")
    ax[1].set_xlim(0.85, 1.003)
    ax[1].set_ylim(0.96, 1.002)
    ax[1].legend(fontsize=8, loc="lower left")
    s, c = _scored(SERVED)
    edges = np.linspace(0, 1, 21)
    ax[2].hist([s[c], s[~c]], bins=edges, color=[COLOR[SERVED], "black"], label=["correct", "wrong"])
    ax[2].set_yscale("log")
    ax[2].axvline(0.70, color="0.4", ls="--", lw=1)
    ax[2].text(0.69, 0.92, "0.70", transform=ax[2].get_xaxis_transform(), ha="right", fontsize=8, color="0.3")
    ax[2].set_xlabel("confidence")
    ax[2].set_ylabel("photos (log scale)")
    ax[2].set_title("Served setup (23 crops): where the errors sit")
    ax[2].legend(loc="upper left")
    fig.suptitle("Calibration on the validation split. Runs 1, 2 and the 25-crop setup use the original labels; the 23-crop setup uses the corrected labels.", fontsize=9.5)
    save(fig, "fig03_calibration", formats)


def fig_per_class(formats, n_worst: int = 35):
    """The weakest classes of run 2 on test, with run 1 for comparison."""
    rows = [r for r in read_csv(RESULTS / "per_class_metrics.csv") if r["dataset_id"] == "internal_test"]
    f1 = {run: {r["class_label"]: (float(r["f1"]), int(r["support"])) for r in rows if r["run_id"] == run} for run in (RUN1, RUN2)}
    worst = sorted(f1[RUN2], key=lambda c: f1[RUN2][c][0])[:n_worst][::-1]
    excl = set(excluded_crops())
    fig, ax = plt.subplots(figsize=(8.6, 0.27 * n_worst + 1.6), constrained_layout=True)
    y = np.arange(len(worst))
    for yi, c in zip(y, worst):
        ax.hlines(yi, f1[RUN1][c][0], f1[RUN2][c][0], color="0.7", lw=2, zorder=1)
    ax.scatter([f1[RUN1][c][0] for c in worst], y, color=COLOR[RUN1], s=36, label=LABEL[RUN1], zorder=3)
    ax.scatter([f1[RUN2][c][0] for c in worst], y, color=COLOR[RUN2], s=36, label=LABEL[RUN2], zorder=3)
    ax.set_yticks(y)
    ax.set_yticklabels([f"{pretty(c)}  (n={f1[RUN2][c][1]})" for c in worst], fontsize=8)
    for tick, c in zip(ax.get_yticklabels(), worst):
        if crop_of(c) in excl:
            tick.set_color(EXCLUDED_COLOR)
    ax.set_xlim(-0.02, 1.03)
    ax.set_xlabel("test F1 of the class")
    ax.set_title(f"The {n_worst} weakest classes of run 2 (25-crop test set)")
    ax.legend(handles=[*ax.get_legend_handles_labels()[0], Line2D([], [], color=EXCLUDED_COLOR, marker="s", ls="", label="crop not offered in the app")], loc="lower left", fontsize=8)
    save(fig, "fig04_weakest_classes", formats)


def fig_per_crop(formats):
    """Test accuracy per crop for run 1, run 2 and the served flip-averaged setup (25 crops)."""
    c12, ctta = comparison(RUN1, RUN2), comparison(RUN2, TTA)
    crops = sorted(c12["per_crop"], key=lambda c: c12["per_crop"][c]["accuracy_b"])
    excl = set(excluded_crops())
    fig, ax = plt.subplots(figsize=(8, 0.33 * len(crops) + 1.4), constrained_layout=True)
    y = np.arange(len(crops))
    ax.scatter([c12["per_crop"][c]["accuracy_a"] for c in crops], y, color=COLOR[RUN1], s=30, label=LABEL[RUN1], zorder=3)
    ax.scatter([c12["per_crop"][c]["accuracy_b"] for c in crops], y, color=COLOR[RUN2], s=30, label=LABEL[RUN2], zorder=3)
    ax.scatter([ctta["per_crop"][c]["accuracy_b"] for c in crops], y, color=COLOR[TTA], s=30, marker="D", label=LABEL[TTA], zorder=3)
    ax.set_yticks(y)
    ax.set_yticklabels([f"{c.replace('_', ' ')}  (n={c12['per_crop'][c]['images']})" for c in crops], fontsize=8.5)
    for tick, c in zip(ax.get_yticklabels(), crops):
        if c in excl:
            tick.set_color(EXCLUDED_COLOR)
    low = min(min(v["accuracy_a"], v["accuracy_b"]) for v in c12["per_crop"].values())
    ax.set_xlim(np.floor(low * 20) / 20 - 0.02, 1.005)  # always shows the lowest point
    ax.set_xlabel("test accuracy of the crop")
    ax.set_title("Accuracy per crop (red: crop not offered in the app)")
    ax.legend(loc="lower right", fontsize=8)
    save(fig, "fig05_per_crop", formats)


def fig_errors(formats):
    """Which confusions are most frequent, and how many errors stay inside the right crop."""
    labels, matrix = read_confusion(f"cnn_{TTA}_internal_test.csv")
    top = top_confusions(labels, matrix, 15)[::-1]
    excl = set(excluded_crops())
    fig, ax = plt.subplots(1, 2, figsize=(12, 5), constrained_layout=True, gridspec_kw={"width_ratios": [1.7, 1]})
    colors = [EXCLUDED_COLOR if crop_of(t) in excl else COLOR[TTA] for t, _, _ in top]
    ax[0].barh(range(len(top)), [n for *_, n in top], color=colors)
    ax[0].set_yticks(range(len(top)))
    ax[0].set_yticklabels([f"{pretty(t)}  →  {p.partition('__leaf__')[2].replace('_unspecified', '').replace('_', ' ')}" for t, p, _ in top], fontsize=8)
    for i, (*_, n) in enumerate(top):
        ax[0].text(n + 0.15, i, str(n), va="center", fontsize=8)
    ax[0].set_xlabel("test photos")
    ax[0].set_title("Most frequent confusions (true → predicted)")
    ax[0].legend(handles=[Line2D([], [], color=EXCLUDED_COLOR, marker="s", ls="", label="lemon, malabar spinach (not offered in the app)"),
                          Line2D([], [], color=COLOR[TTA], marker="s", ls="", label="other crops")], loc="lower right", fontsize=8)
    cmps = [(RUN1, comparison(RUN1, RUN2), "a"), (RUN2, comparison(RUN1, RUN2), "b"), (TTA, comparison(RUN2, TTA), "b"), (ENS, comparison(RUN2, ENS), "b")]
    same = np.array([c["same_crop_errors"][k] for _, c, k in cmps])
    total = np.array([c["errors"][k] for _, c, k in cmps])
    x = np.arange(len(cmps))
    ax[1].bar(x, same, color="#56B4E9", label="right crop, wrong problem")
    ax[1].bar(x, total - same, bottom=same, color="black", label="wrong crop")
    for xi, sm, t in zip(x, same, total):
        ax[1].text(xi, t + 6, f"{sm / t:.0%}", ha="center", fontsize=9)
    ax[1].set_xticks(x)
    ax[1].set_xticklabels(["Run 1", "Run 2", "Run 2\n+ flips", "Run 1+2"], fontsize=9)
    ax[1].set_ylabel("test errors")
    ax[1].set_ylim(0, total.max() * 1.18)
    ax[1].set_title("Almost every error stays inside the crop")
    ax[1].legend(loc="upper right", fontsize=8, title="% above a bar: errors in the right crop", title_fontsize=8)
    fig.suptitle("25 crops, 11,616 test photos. Left: run 2 + flip averaging (276 errors). Right: every setup.", fontsize=9.5)
    save(fig, "fig06_errors", formats)


def fig_confusion(formats, source: str, scope: str, name: str):
    """Off-diagonal confusion counts, classes grouped by crop (the diagonal, i.e. correct answers, is left out)."""
    labels, matrix = read_confusion(source)
    off = matrix.astype(float)
    np.fill_diagonal(off, 0)
    shown = np.ma.masked_less(off, 1)
    # start above white, so a single misclassified photo is still visible
    cmap = LinearSegmentedColormap.from_list("reds", plt.get_cmap("Reds")(np.linspace(0.22, 1.0, 256)))
    cmap.set_bad("white")
    blocks = crop_blocks(labels)
    n = len(labels)
    fig, ax = plt.subplots(figsize=(11, 10.2), constrained_layout=True)
    im = ax.imshow(shown, cmap=cmap, norm=LogNorm(vmin=1, vmax=max(2, off.max())), interpolation="nearest")
    for _, start, _ in blocks[1:]:
        ax.axhline(start - 0.5, color="0.75", lw=0.5)
        ax.axvline(start - 0.5, color="0.75", lw=0.5)
    centers = [(a + b - 1) / 2 for _, a, b in blocks]
    ax.set_xticks(centers)
    ax.set_xticklabels([c.replace("_", " ") for c, *_ in blocks], rotation=90, fontsize=8)
    ax.set_yticks(centers)
    ax.set_yticklabels([c.replace("_", " ") for c, *_ in blocks], fontsize=8)
    ax.grid(False)
    ax.set_xlabel("predicted class (grouped by crop)")
    ax.set_ylabel("true class (grouped by crop)")
    ax.set_title(f"Confusions, {scope}: {n} classes, off-diagonal test photos (darker = more; correct answers not shown)")
    ax.title.set_fontsize(10)
    bar = fig.colorbar(im, ax=ax, shrink=0.6, label="photos (log scale)")
    top = int(off.max())
    ticks = [t for t in (1, 2, 3, 5, 10, 20, 50) if t < top] + [top]
    bar.set_ticks(ticks)
    bar.set_ticklabels([str(t) for t in ticks])
    bar.ax.minorticks_off()
    save(fig, name, formats)


def fig_data(formats):
    """Training images per class (long tail) and the source datasets of the release."""
    release = "d053c9012200c857"
    counts = read_csv(ML / "data" / "processed" / "releases" / release / "class_counts.csv")
    summary = read_json(ML / "data" / "processed" / "releases" / release / "summary.json")
    excl = set(excluded_crops())
    rows = sorted(((r["label"], int(r["train"])) for r in counts), key=lambda x: -x[1])
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.2), constrained_layout=True, gridspec_kw={"width_ratios": [1.5, 1]})
    ax[0].bar(range(len(rows)), [n for _, n in rows], color=[EXCLUDED_COLOR if crop_of(c) in excl else "#0072B2" for c, _ in rows], width=0.85)
    ax[0].set_yscale("log")
    ax[0].set_xlabel("class (sorted by size)")
    ax[0].set_ylabel("training photos (log scale)")
    ax[0].set_title(f"Training photos per class: {rows[-1][1]} to {rows[0][1]}")
    ax[0].legend(handles=[Line2D([], [], color="#0072B2", marker="s", ls="", label="served crops"),
                          Line2D([], [], color=EXCLUDED_COLOR, marker="s", ls="", label="lemon, malabar spinach")], fontsize=8)
    src = sorted(summary["sources"].items(), key=lambda kv: kv[1])
    ax[1].barh([k for k, _ in src], [v for _, v in src], color="#56B4E9")
    for i, (_, v) in enumerate(src):
        ax[1].text(v + 300, i, f"{v:,}", va="center", fontsize=8)
    ax[1].set_xlim(0, max(v for _, v in src) * 1.18)
    ax[1].xaxis.set_major_locator(MaxNLocator(5))
    ax[1].xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{int(v):,}"))
    ax[1].set_xlabel("photos in the release (all splits)")
    ax[1].set_title(f"Source datasets ({sum(v for _, v in src):,} photos)")
    save(fig, "fig08_data", formats)


def fig_field(formats):
    """Run 2 and run 3 (both with the served flip averaging, crop given) on five test sets, with 95% intervals."""
    sets = [("internal_old_test", "Original internal\ntest (10,697 photos)"),
            ("rw_test_plantdoc", "PlantDoc held-out\n(498; same web sources\nas training)"),
            ("rw_test_plantwild", "PlantWild held-out\n(606; same web sources\nas training)"),
            ("tricrop_field_v5", "TriCrop-Field\n(2,976; independent,\nIndian fields)"),
            ("tomato_field_v1", "Tomato field set\n(1,966; independent,\ntomato only)")]
    runs = [("run2", "Run 2 (lab-style photos only)", COLOR[RUN2]), ("run3", "Run 3 (+ real-world photos, background swap)", COLOR[SERVED])]
    data = {}
    for key, _ in sets:
        for run, _, _ in runs:
            path = RESULTS / "field_test" / f"{run}_{key}_summary.json"
            if not path.exists():
                raise Missing(shown(path))
            data[run, key] = json.loads(path.read_text())
    fig, ax = plt.subplots(figsize=(10.4, 4.5), constrained_layout=True)
    width = 0.38
    for i, (run, label, color) in enumerate(runs):
        xs = np.arange(len(sets)) + (i - 0.5) * width
        acc = np.array([data[run, k]["accuracy_crop_given"] for k, _ in sets])
        ci = np.array([data[run, k]["accuracy_crop_given_95ci"] for k, _ in sets])
        ax.bar(xs, acc, width, color=color, label=label, zorder=3)
        ax.errorbar(xs, acc, yerr=[acc - ci[:, 0], ci[:, 1] - acc], fmt="none", ecolor="black", capsize=3, lw=1, zorder=4)
        for x, a in zip(xs, acc):
            ax.text(x, a + 0.035, f"{a:.1%}" if a >= 0.95 else f"{a:.0%}", ha="center", va="bottom", fontsize=8.5)
    ax.set_xticks(np.arange(len(sets)))
    ax.set_xticklabels([label for _, label in sets], fontsize=8.5)
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("accuracy, crop given (as in the app)")
    ax.set_title("Accuracy on lab-style and real-world photos")
    ax.legend(loc="upper right", fontsize=8.5, bbox_to_anchor=(1.0, 1.0))
    save(fig, "fig09_field_accuracy", formats)


FIGURES_TABLE = {
    "training": fig_training,
    "setups": fig_setups,
    "reliability": fig_reliability,
    "weakest": fig_per_class,
    "crops": fig_per_crop,
    "errors": fig_errors,
    "confusion25": lambda f: fig_confusion(f, f"cnn_{TTA}_internal_test.csv", "25 crops, run 2 + flip averaging", "fig07a_confusion_25_crops"),
    "confusion23": lambda f: fig_confusion(f, f"cnn_{SERVED}_internal_test_crop_given.csv", "23 served crops, answered within the given crop", "fig07b_confusion_23_crops"),
    "data": fig_data,
    "field": fig_field,
}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--only", nargs="*", choices=sorted(FIGURES_TABLE), help="draw only these figures")
    p.add_argument("--formats", nargs="+", default=["png", "pdf"], choices=["png", "pdf", "svg"])
    args = p.parse_args()
    skipped = 0
    for name, build in FIGURES_TABLE.items():
        if args.only and name not in args.only:
            continue
        try:
            build(args.formats)
        except Missing as exc:
            skipped += 1
            print(f"skipped {name}: missing {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
