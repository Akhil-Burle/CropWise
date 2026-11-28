"""Turn saved review decisions into image overrides for the next dataset release (nothing is changed here).

  python ml/src/data/apply_review.py --decisions ml/checkpoints/cnn/<run>/manual_review_decisions.csv

review_images.py saves one decision per image. Only two kinds change a release:
  propose_relabel   -> action relabel to the proposed label
  exclude_candidate -> action exclude
keep_label, uncertain and needs_expert change nothing (an unsure reviewer should never edit the data).
The rows are appended to ml/configs/image_overrides.csv, which prepare.py reads. Existing rows for the same image are
replaced, so running it again after more review is safe. Review VALIDATION or TRAIN images only; the test split must
stay unreviewed (this tool refuses images that are in the release's test.csv). Then build the next release with
  ml/.venv/bin/python ml/src/data/prepare.py --inherit-splits <previous release id>
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

ML = Path(__file__).resolve().parents[2]
FIELDS = ["relative_path", "action", "label", "reviewer", "reason"]
ACTIONS = {"propose_relabel": "relabel", "exclude_candidate": "exclude"}


def source_decisions(decisions, training, validation, test):
    """Resolve bundle paths to their original source paths and reject held-out IDs before conversion."""
    allowed = {r["image_id"]: r for r in [*training, *validation]}
    test_ids = {r["image_id"] for r in test}
    result = []
    for decision in decisions:
        image_id = decision.get("image_id")
        if image_id in test_ids:
            raise ValueError(f"{image_id}: is in the test split; test images are not reviewed or edited")
        original = allowed.get(image_id)
        if original is None:
            raise ValueError(f"{image_id}: not in this release's train/validation manifests")
        if decision["relative_path"] != original["relative_path"] or decision["label"] != original["label"]:
            raise ValueError(f"{image_id}: review path/label differs from this release")
        result.append({**decision, "relative_path": original.get("source_relative_path") or original["relative_path"]})
    return result


def convert(decisions: list[dict], test_paths: set[str], known_labels: set[str]) -> tuple[list[dict], list[str]]:
    out, problems = [], []
    for d in decisions:
        action = ACTIONS.get(d["decision"])
        if not action:
            continue
        path = d["relative_path"]
        if path in test_paths:
            problems.append(f"{path}: is in the test split; test images are not reviewed or edited")
        elif action == "relabel" and d["proposed_label"] not in known_labels:
            problems.append(f"{path}: proposed label {d['proposed_label']!r} is not in this release")
        elif action == "relabel" and d["proposed_label"] == d["label"]:
            problems.append(f"{path}: proposed label equals the current label")
        elif not d["reviewer"].strip() or not d["review_notes"].strip():
            problems.append(f"{path}: reviewer and notes are required")
        else:
            out.append({"relative_path": path, "action": action,
                        "label": d["proposed_label"] if action == "relabel" else "",
                        "reviewer": d["reviewer"].strip(), "reason": d["review_notes"].strip()})
    return out, problems


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--decisions", type=Path, required=True)
    p.add_argument("--release", help="release id (default: the latest)")
    p.add_argument("--dataset-dir", type=Path, help="prepared release or standalone bundle used during review")
    p.add_argument("--overrides", type=Path, default=ML / "configs/image_overrides.csv")
    args = p.parse_args()
    if args.dataset_dir:
        folder = args.dataset_dir.resolve()
        release = json.loads((folder / "summary.json").read_text())["release_id"]
        if args.release and args.release != release:
            raise SystemExit("--release and --dataset-dir identify different releases")
    else:
        release = args.release or json.loads((ML / "data/processed/latest.json").read_text())["release_id"]
        folder = ML / "data/processed/releases" / release
    with (folder / "test.csv").open(newline="") as f:
        test = list(csv.DictReader(f))
        test_paths = {p for r in test for p in (r["relative_path"], r.get("source_relative_path", "")) if p}
    known = set(json.loads((folder / "class_to_idx.json").read_text()))
    with args.decisions.open(newline="") as f:
        decisions = list(csv.DictReader(f))
    with (folder / "train.csv").open(newline="") as f:
        training = list(csv.DictReader(f))
    with (folder / "validation.csv").open(newline="") as f:
        validation = list(csv.DictReader(f))
    try:
        decisions = source_decisions(decisions, training, validation, test)
    except ValueError as error:
        raise SystemExit(f"Not applied: {error}") from error
    rows, problems = convert(decisions, test_paths, known)
    if problems:
        raise SystemExit("Not applied:\n- " + "\n- ".join(problems))
    existing = {}
    if args.overrides.exists():
        with args.overrides.open(newline="") as f:
            existing = {r["relative_path"]: r for r in csv.DictReader(f)}
    existing.update({r["relative_path"]: r for r in rows})
    args.overrides.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.overrides.with_suffix(args.overrides.suffix + ".tmp")
    with temporary.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(existing.values())
    temporary.replace(args.overrides)
    counts = {a: sum(r["action"] == a for r in rows) for a in ("relabel", "exclude")}
    print(f"{len(decisions)} decisions read; {counts['relabel']} relabels and {counts['exclude']} exclusions written to {args.overrides}")


if __name__ == "__main__":
    main()
