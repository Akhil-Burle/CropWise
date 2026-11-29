"""Does photo guidance help? Accuracy of scored photos split by the conditions the app asks farmers to control.

  ml/.venv/bin/python ml/src/evaluation/photo_conditions.py \
      --set validation=/path/run3_rw_validation_predictions.csv \
      --set tricrop=ml/results/field_test/run3_tricrop_field_v5_predictions.csv

Each --set is a predictions file written by ml/src/evaluation/field_test.py (relative_path, correct). For every photo:
  * quality: the app's photo check (app/src/services/upload/quality.ts), same formulas and limits, on a copy shrunk to
    256 px. PIL's bilinear resize stands in for the browser canvas, so a value near a limit can come out differently.
  * background: "plain" when most of the border is one colour (the test ml/src/models/cnn/background.py uses before
    it swaps a background), otherwise "busy".
  * leaf size: share of the photo the leaf covers, from the same leaf mask; only for plain backgrounds.
The thresholds are fixed in advance (the app's, and background.py's); nothing is fitted here. Decide on a validation set
and only report test sets.
Writes ml/results/field_test/photo_conditions.json (or --out).
"""
from __future__ import annotations
import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path
import numpy as np
from PIL import Image, ImageOps

ML = Path(__file__).resolve().parents[2]
if str(ML) not in sys.path:
    sys.path.insert(0, str(ML))
from src.models.cnn.background import BAND, UNIFORM_DIST, UNIFORM_SHARE, _features, leaf_mask  # noqa: E402

# app/src/services/upload/quality.ts QUALITY_LIMITS
LIMITS = {"darkMean": 55, "brightMean": 235, "washedOutMean": 200, "washedOutStd": 12, "blurry": 15,
          "minShortSide": 224, "analysisSide": 256}
SMALL_LEAF = 0.25


def judge(s: dict) -> list[str]:
    """quality.ts judgePhoto: at most two issues, in the order the farmer should fix them."""
    issues = []
    if s["shortSide"] < LIMITS["minShortSide"]:
        issues.append("small")
    if s["mean"] < LIMITS["darkMean"]:
        issues.append("dark")
    elif s["mean"] > LIMITS["brightMean"] or (s["mean"] > LIMITS["washedOutMean"] and s["std"] < LIMITS["washedOutStd"]):
        issues.append("bright")
    if "dark" not in issues and s["sharpness"] < LIMITS["blurry"]:
        issues.append("blurry")
    return issues[:2]


def stats_from_rgb(rgb: np.ndarray, short_side: int) -> dict:
    """quality.ts statsFromPixels: luma mean, standard deviation and variance of the 4-neighbour Laplacian."""
    a = rgb.astype(np.float64)
    y = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    lap = y[:-2, 1:-1] + y[2:, 1:-1] + y[1:-1, :-2] + y[1:-1, 2:] - 4 * y[1:-1, 1:-1]
    return {"mean": float(y.mean()), "std": float(y.std()), "sharpness": float(lap.var()) if lap.size else 0.0,
            "shortSide": short_side}


def plain_border(rgb: np.ndarray) -> bool:
    feat = _features(rgb.astype(np.float32))
    h, w = feat.shape[:2]
    band = max(2, int(BAND * min(h, w)))
    border = np.concatenate([feat[:band].reshape(-1, 3), feat[-band:].reshape(-1, 3),
                             feat[band:-band, :band].reshape(-1, 3), feat[band:-band, -band:].reshape(-1, 3)])
    return bool((np.linalg.norm(border - np.median(border, axis=0), axis=1) < UNIFORM_DIST).mean() >= UNIFORM_SHARE)


def conditions(path: Path) -> dict:
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
    width, height = image.size
    scale = min(1.0, LIMITS["analysisSide"] / max(width, height))
    small = image.resize((max(3, round(width * scale)), max(3, round(height * scale))), Image.Resampling.BILINEAR)
    rgb = np.asarray(small)
    out = {"issues": judge(stats_from_rgb(rgb, min(width, height))), "background": "plain" if plain_border(rgb) else "busy"}
    mask = leaf_mask(small) if out["background"] == "plain" else None
    out["leaf"] = None if mask is None else ("small" if float(mask.mean()) < SMALL_LEAF else "large")
    return out


def summarise(rows: list[dict], root: Path = ML) -> dict:
    groups = defaultdict(list)
    for r in rows:
        c = conditions(root / r["relative_path"])
        ok = r["correct"] == "True"
        groups["all"].append(ok)
        groups["check: warns" if c["issues"] else "check: passes"].append(ok)
        for issue in c["issues"]:
            groups[f"check: {issue}"].append(ok)
        groups[f"background: {c['background']}"].append(ok)
        if c["leaf"]:
            groups[f"leaf fills {'under' if c['leaf'] == 'small' else 'at least'} {SMALL_LEAF:.0%}"].append(ok)
    return {k: {"photos": len(v), "accuracy": round(float(np.mean(v)), 4)} for k, v in sorted(groups.items())}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--set", action="append", required=True, metavar="NAME=PREDICTIONS_CSV")
    p.add_argument("--out", type=Path, default=ML / "results/field_test/photo_conditions.json")
    args = p.parse_args()
    report = {}
    for item in args.set:
        name, _, path = item.partition("=")
        with Path(path).open(newline="") as f:
            report[name] = summarise(list(csv.DictReader(f)))
        print(name)
        for key, v in report[name].items():
            print(f"  {key:26s} {v['photos']:5d} photos  accuracy {v['accuracy']:.3f}")
    args.out.write_text(json.dumps({"note": "Accuracy (crop given) of the served setup by photo condition; thresholds fixed in "
                                    "advance, see ml/src/evaluation/photo_conditions.py.", "sets": report}, indent=2) + "\n")
    print("wrote", args.out)


if __name__ == "__main__":
    main()
