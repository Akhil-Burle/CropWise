"""Build the external field-test manifest from a public real-world dataset (never trained or tuned on).

  ml/.venv/bin/python ml/src/data/field_test.py --dataset-id plantdoc_v1 --root data/raw/plantdoc_v1 \
      --license CC-BY-4.0

Reads ml/configs/field_test_mapping.csv (source folder name -> served class label, admit yes/no), walks every
image under <root>/**/<source folder>/, and keeps an image only if
  * its source folder maps to a served class (`label` is in the release's class list; excluded crops never are),
  * it decodes and is at least 64 px on the short side,
  * it is not a duplicate of any train, validation or test photo of the labels release (same pixels, or perceptual
    hash within Hamming distance 2 under rotations/flips, the radius prepare.py groups with),
  * it is not a duplicate of an earlier field-test photo.
Writes ml/data/processed/field_test/<dataset_id>.csv (same columns as the release manifests, split = field_test)
and <dataset_id>_removed.csv (every dropped photo with its reason), and prints the counts.
"""
from __future__ import annotations
import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path
import numpy as np

ML = Path(__file__).resolve().parents[2]
if str(ML) not in sys.path:
    sys.path.insert(0, str(ML))
from src.data.prepare import EXTENSIONS, fingerprint  # noqa: E402

RADIUS = 2
FIELDS = ["image_id", "relative_path", "label", "crop_id", "organ", "condition_type", "dataset_id", "source_version",
          "source_label", "license", "width", "height", "sha256", "pixel_sha256", "phash", "split"]


def popcount64(x: np.ndarray) -> np.ndarray:
    return np.unpackbits(x.view(np.uint8).reshape(len(x), 8), axis=1).sum(axis=1)


def nearest_distance(value: int, known: np.ndarray) -> int:
    return int(popcount64(np.bitwise_xor(known, np.uint64(value))).min()) if len(known) else 64


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dataset-id", required=True)
    p.add_argument("--root", type=Path, required=True, help="dataset folder, relative to ml/")
    p.add_argument("--license", required=True)
    p.add_argument("--mapping", type=Path, default=ML / "configs/field_test_mapping.csv")
    p.add_argument("--release", help="labels release to deduplicate against (default: latest)")
    args = p.parse_args()

    latest = json.loads((ML / "data/processed/latest.json").read_text())
    release = args.release or latest.get("release_id") or latest.get("latest")
    folder = ML / "data/processed/releases" / release
    known_pixels, known_hashes = set(), []
    for split in ("train", "validation", "test"):
        with (folder / f"{split}.csv").open(newline="") as f:
            for r in csv.DictReader(f):
                known_pixels.add(r["pixel_sha256"])
                known_hashes.append(int(r["phash"], 16))
    known = np.array(known_hashes, dtype=np.uint64)
    classes = set(json.loads((ML / "checkpoints/cnn/d053c9012200c857_convnext_tiny/run.json").read_text())["class_to_idx"])
    excluded = set(json.loads((ML / "configs/cnn_serving.json").read_text()).get("excluded_crops") or [])

    with args.mapping.open(newline="") as f:
        mapping = {r["source_label"]: r for r in csv.DictReader(f) if r["dataset_id"] == args.dataset_id}
    for name, r in mapping.items():
        if r["admit"] == "yes" and (r["label"] not in classes or r["label"].split("__")[0] in excluded):
            raise SystemExit(f"mapping sends '{name}' to {r['label']}, which the served model does not have")

    root = ML / args.root
    paths = sorted(q for q in root.rglob("*") if q.suffix.lower() in EXTENSIONS and ".git" not in q.parts)
    kept, removed, seen_pixels, seen_hashes = [], [], set(), []
    for path in paths:
        rel = path.relative_to(ML).as_posix()
        source = path.parent.name
        if source not in mapping:
            removed.append({"relative_path": rel, "source_label": source, "reason": "folder_not_in_mapping"})
            continue
        if mapping[source]["admit"] != "yes":
            removed.append({"relative_path": rel, "source_label": source, "reason": mapping[source]["reason"]})
            continue
        fp = fingerprint(path)
        if fp.get("error"):
            removed.append({"relative_path": rel, "source_label": source, "reason": fp["error"]})
            continue
        value = int(fp["phash"], 16)
        if fp["pixel_sha256"] in known_pixels:
            reason = "same_pixels_as_training_data"
        elif nearest_distance(value, known) <= RADIUS:
            reason = "near_duplicate_of_training_data"
        elif fp["pixel_sha256"] in seen_pixels:
            reason = "same_pixels_as_earlier_field_photo"
        elif nearest_distance(value, np.array(seen_hashes, dtype=np.uint64)) <= RADIUS:
            reason = "near_duplicate_of_earlier_field_photo"
        else:
            reason = ""
        if reason:
            removed.append({"relative_path": rel, "source_label": source, "reason": reason})
            continue
        seen_pixels.add(fp["pixel_sha256"])
        seen_hashes.append(value)
        label = mapping[source]["label"]
        kept.append({"image_id": f"{args.dataset_id}-{fp['sha256'][:16]}", "relative_path": rel, "label": label,
                     "crop_id": label.split("__")[0], "organ": "leaf", "condition_type": label.split("__")[2],
                     "dataset_id": args.dataset_id, "source_version": "", "source_label": source, "license": args.license,
                     "width": fp["width"], "height": fp["height"], "sha256": fp["sha256"],
                     "pixel_sha256": fp["pixel_sha256"], "phash": fp["phash"], "split": "field_test"})
    out = ML / "data/processed/field_test"
    out.mkdir(parents=True, exist_ok=True)
    with (out / f"{args.dataset_id}.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(kept)
    with (out / f"{args.dataset_id}_removed.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["relative_path", "source_label", "reason"])
        w.writeheader()
        w.writerows(removed)
    print(f"release {release}: {len(paths)} images found, {len(kept)} kept, {len(removed)} removed")
    for reason, n in Counter(r["reason"] for r in removed).most_common():
        print(f"  removed {n:5d}  {reason}")
    for label, n in sorted(Counter(r["label"] for r in kept).items()):
        print(f"  kept {n:4d}  {label}")


if __name__ == "__main__":
    main()
