"""Choose and check confidence thresholds on the VALIDATION split (standard library only).

  python ml/src/evaluation/calibrate.py --run-dir ml/checkpoints/cnn/d053c9012200c857 [--target-accuracy 0.98]

Reads scored_validation.csv (from ml/src/models/cnn/score.py) and writes calibration_validation.json beside it:
accuracy and coverage at a range of thresholds, expected calibration error (ECE, 10 bins), and the lowest
threshold whose accepted predictions reach the target accuracy. The app currently uses 0.70 as "ask an expert"
and 0.85 as "sure" (backend/cropwise_api/config.py, advisory/engine.py); the report shows how those perform.
Never choose thresholds on the test split.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run-dir", type=Path, required=True)
    p.add_argument("--target-accuracy", type=float, default=0.98)
    args = p.parse_args()
    with (args.run_dir / "scored_validation.csv").open(newline="") as f:
        rows = [(float(r["predicted_score"]), r["true_label"] == r["predicted_label"]) for r in csv.DictReader(f)]
    n = len(rows)

    def at(t: float) -> dict:
        kept = [ok for s, ok in rows if s >= t]
        return {"threshold": round(t, 2), "coverage": len(kept) / n,
                "accuracy_of_accepted": sum(kept) / len(kept) if kept else None,
                "rejected_wrong": sum(1 for s, ok in rows if s < t and not ok),
                "rejected_right": sum(1 for s, ok in rows if s < t and ok),
                "accepted_wrong": sum(1 for s, ok in rows if s >= t and not ok)}

    curve = [at(t / 100) for t in range(0, 100, 5)] + [at(0.97), at(0.99)]
    curve.sort(key=lambda r: r["threshold"])
    ece = 0.0
    for b in range(10):
        lo, hi = b / 10, (b + 1) / 10
        sel = [(s, ok) for s, ok in rows if lo <= s < hi or (b == 9 and s == 1.0)]
        if sel:
            ece += len(sel) / n * abs(sum(ok for _, ok in sel) / len(sel) - sum(s for s, _ in sel) / len(sel))
    chosen = next((r for r in curve if r["accuracy_of_accepted"] is not None
                   and r["accuracy_of_accepted"] >= args.target_accuracy), None)
    report = {"validation_images": n, "overall_accuracy": sum(ok for _, ok in rows) / n,
              "expected_calibration_error": ece, "target_accuracy": args.target_accuracy,
              "lowest_threshold_reaching_target": chosen, "app_reject_threshold_0.70": at(0.70),
              "app_sure_threshold_0.85": at(0.85), "curve": curve}
    (args.run_dir / "calibration_validation.json").write_text(json.dumps(report, indent=2))
    print(f"validation images {n}  accuracy {report['overall_accuracy']:.4f}  ECE {ece:.4f}")
    print("threshold coverage accuracy_of_accepted")
    for r in curve:
        acc = "n/a" if r["accuracy_of_accepted"] is None else f"{r['accuracy_of_accepted']:.4f}"
        print(f"  {r['threshold']:.2f}   {r['coverage']:.4f}   {acc}")
    print("target", args.target_accuracy, "->", chosen["threshold"] if chosen else "not reachable")


if __name__ == "__main__":
    main()
