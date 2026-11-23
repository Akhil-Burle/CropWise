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
    p.add_argument("--overrides", type=Path, default=ML / "configs/image_overrides.csv")
    args = p.parse_args()
    release = args.release or json.loads((ML / "data/processed/latest.json").read_text())["release_id"]
    folder = ML / "data/processed/releases" / release
    with (folder / "test.csv").open(newline="") as f:
        test_paths = {r["relative_path"] for r in csv.DictReader(f)}
    known = set(json.loads((folder / "class_to_idx.json").read_text()))
    with args.decisions.open(newline="") as f:
        decisions = list(csv.DictReader(f))
    rows, problems = convert(decisions, test_paths, known)
    if problems:
        raise SystemExit("Not applied:\n- " + "\n- ".join(problems))
    existing = {}
    if args.overrides.exists():
        with args.overrides.open(newline="") as f:
            existing = {r["relative_path"]: r for r in csv.DictReader(f)}
    existing.update({r["relative_path"]: r for r in rows})
    with args.overrides.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(existing.values())
    counts = {a: sum(r["action"] == a for r in rows) for a in ("relabel", "exclude")}
    print(f"{len(decisions)} decisions read; {counts['relabel']} relabels and {counts['exclude']} exclusions written to {args.overrides}")


if __name__ == "__main__":
    main()
