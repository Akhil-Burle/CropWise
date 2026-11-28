"""Measure a finished CNN or ViT run: score, calibrate, rate classes, export test results.

  ml/.venv/bin/python ml/evaluate_run.py --run-dir ml/checkpoints/cnn/<run>

Runs, in order (each is also usable on its own, see ml/RETRAIN.md):
  1. score.py       validation and test splits -> scored_<split>.csv, timing_<split>.json
  2. calibrate.py   confidence thresholds from VALIDATION only
  3. reliability.py per-class tiers from validation; with the default --backend this installs the class table the API
                    reads and rewrites ml/configs/class_decisions.csv
  4. export.py      test results -> ml/results/ (comparison.csv, per_class_metrics.csv, predictions.csv, ...), rejecting
                    scores below the threshold from step 2
Use --no-backend for a variant you will not serve: it skips the API table and class_decisions.csv.
"""
from __future__ import annotations
import argparse
import json
import subprocess
import sys
from pathlib import Path

ML = Path(__file__).resolve().parent


def run(*args) -> None:
    command = [str(a) for a in args]
    print("\n$ " + " ".join(command), flush=True)
    subprocess.run(command, check=True)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run-dir", type=Path, required=True, help="checkpoint folder holding best.pt and run.json")
    parser.add_argument("--device", default="auto", help="auto, cpu, cuda or xpu (for scoring)")
    parser.add_argument("--no-backend", action="store_true", help="do not install the class table for the API")
    parser.add_argument("--model", choices=["cnn", "vit"], help="default: infer from run.json")
    parser.add_argument("--dataset-dir", type=Path, help="dataset location on this machine (optional)")
    parser.add_argument("--batch-size", type=int, default=None, help="scoring batch size; default: run batch size")
    parser.add_argument("--workers", type=int, default=4, help="scoring data-loader workers")
    args = parser.parse_args(argv)
    if (args.batch_size is not None and args.batch_size < 1) or args.workers < 0:
        parser.error("batch-size must be positive and workers nonnegative")
    run_dir = args.run_dir.resolve()
    if not (run_dir / "best.pt").is_file() or not (run_dir / "run.json").is_file():
        raise SystemExit(f"{run_dir} has no best.pt and run.json; has training finished?")
    metadata = json.loads((run_dir / "run.json").read_text())
    family = metadata.get("model_family") or ("vit" if "vit_" in metadata.get("architecture", "") else "cnn")
    if args.model and args.model != family:
        raise SystemExit(f"--model {args.model} disagrees with run.json ({family})")
    batch_size = args.batch_size or metadata.get("batch_size", 32)
    python = sys.executable
    for split in ("validation", "test"):
        score_args = [python, ML / f"src/models/{family}/score.py", "--run-dir", run_dir,
                      "--split", split, "--device", args.device, "--batch-size", batch_size, "--workers", args.workers]
        if args.dataset_dir:
            score_args += ["--dataset-dir", args.dataset_dir]
        run(*score_args)
    run(python, ML / "src/evaluation/calibrate.py", "--run-dir", run_dir)
    chosen = json.loads((run_dir / "calibration_validation.json").read_text()).get("lowest_threshold_reaching_target")
    if chosen:
        threshold = chosen["threshold"]
    else:
        threshold = 0.70
        print("\nNo threshold reaches the target accuracy on validation; exporting with the app's 0.70.")
    reliability = [python, ML / "src/evaluation/reliability.py", "--run-dir", run_dir, "--model", family]
    if args.dataset_dir:
        reliability += ["--dataset-dir", args.dataset_dir]
    if not args.no_backend:
        reliability += ["--backend", "--decisions"]
    run(*reliability)
    run(python, ML / "src/evaluation/export.py", "--model", family, "--run-dir", run_dir, "--split", "test",
        "--dataset-id", "internal_test", "--reject-below", threshold)
    print(f"\nDone. Compare ml/results/comparison.csv. Serve it with: "
          f"CROPWISE_LEAF_MODEL={family} CROPWISE_LEAF_CHECKPOINT={run_dir}/best.pt backend/start.sh")


if __name__ == "__main__":
    main()
