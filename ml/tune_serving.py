"""Pick the test-time setup the app serves for a trained CNN, measure it, and install it. No training.

  ml/.venv/bin/python ml/tune_serving.py --run d053c9012200c857_convnext_tiny --name run2_tta_v1
  # also measure a two-model average (not served unless --serve-ensemble):
  ml/.venv/bin/python ml/tune_serving.py --run <new run> --name <name> --with d053c9012200c857

Steps (validation decides everything; the test split is scored once, at the end):
  1. logits.py   validation logits at 224/256/288 px, with and without flips
  2. ensemble.py select   choose the views (and, with --with, the weights) on validation
                          → ml/configs/cnn_serving.json (the API serves this file)
  3. logits.py   test logits for the chosen views only
  4. ensemble.py apply    scored_<split>.csv for validation and test (all classes, and crop-given as in the app)
  5. calibrate.py, reliability.py (--backend: installs the "not sure" table for the served name), export.py,
     compare_runs.py against the bare run
Run ml/evaluate_run.py on the new run first, so the bare run is exported for the comparison.
"""
from __future__ import annotations
import argparse
import json
import subprocess
import sys
from pathlib import Path

ML = Path(__file__).resolve().parent
PY = sys.executable
SIZES, FLIPS = ["224", "256", "288"], ["none", "h", "v"]


def run(*cmd) -> None:
    cmd = [str(c) for c in cmd]
    print("\n$ " + " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def publish(config: Path, serve: bool, base_run: str) -> None:
    cfg = json.loads(config.read_text())
    name, members = cfg["name"], list(cfg["weights"])
    run_dir = ML / "checkpoints/cnn" / name
    views = [v for vs in cfg["views"].values() for v in vs]
    sizes = sorted({v.split(":")[0] for v in views}, key=int)
    flips = sorted({v.split(":")[1] for v in views})
    run(PY, ML / "src/evaluation/logits.py", "--runs", *members, "--split", "test", "--sizes", *sizes, "--flips", *flips)
    run(PY, ML / "src/evaluation/ensemble.py", "apply", "--config", config, "--split", "validation")
    run(PY, ML / "src/evaluation/calibrate.py", "--run-dir", run_dir)
    calib = json.loads((run_dir / "calibration_validation.json").read_text())
    # the app's own threshold unless validation needs a stricter one; 0.0 would mean "never reject"
    threshold = max(0.70, (calib.get("lowest_threshold_reaching_target") or {}).get("threshold", 0.70))
    (ML / "results/metadata" / f"cnn_{name}_calibration_validation.json").write_text(json.dumps(calib, indent=2))
    run(PY, ML / "src/evaluation/reliability.py", "--run-dir", run_dir, *(["--backend", "--decisions"] if serve else []))
    for crop_flag, dataset in (["--all-classes"], "internal_test"), ([], "internal_test_crop_given"):
        run(PY, ML / "src/evaluation/ensemble.py", "apply", "--config", config, "--split", "test", *crop_flag)
        run(PY, ML / "src/evaluation/export.py", "--model", "cnn", "--run-dir", run_dir, "--split", "test",
            "--dataset-id", dataset, "--reject-below", threshold)
    if not cfg.get("excluded_crops"):  # with crops excluded the image sets differ, so the paired test does not apply
        for split in ("test", "validation"):
            run(PY, ML / "src/evaluation/compare_runs.py", "--a", base_run, "--b", name, "--split", split)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", required=True, help="the trained run to serve (folder under ml/checkpoints/cnn/)")
    p.add_argument("--name", required=True, help="id of the served setup, e.g. run3_tta_v1 (shown in /api/health)")
    p.add_argument("--with", dest="partner", help="also measure a two-model average with this run")
    p.add_argument("--serve-ensemble", action="store_true", help="serve the two-model average instead of --run alone")
    p.add_argument("--exclude-crops", nargs="*", default=["lemon", "malabar_spinach"],
                   help="crops the app does not offer (default: lemon malabar_spinach; pass nothing to offer all)")
    p.add_argument("--labels-release", help="validation labels from this release (default: data/processed/latest.json)")
    args = p.parse_args()
    args.labels_release = args.labels_release or json.loads((ML / "data/processed/latest.json").read_text())["release_id"]
    scope = ["--labels-release", args.labels_release, "--exclude-crops", *args.exclude_crops]
    members = [args.run] + ([args.partner] if args.partner else [])
    run(PY, ML / "src/evaluation/logits.py", "--runs", *members, "--split", "validation", "--sizes", *SIZES, "--flips", *FLIPS)

    single = ML / "configs/cnn_serving.json"
    pair = ML / "configs/cnn_serving_ensemble.json"
    if args.partner and args.serve_ensemble:
        single = ML / "configs/cnn_serving_single.json"
        pair = ML / "configs/cnn_serving.json"
    run(PY, ML / "src/evaluation/ensemble.py", "select", "--runs", args.run, "--name", args.name, "--config", single, *scope)
    if args.partner:
        run(PY, ML / "src/evaluation/ensemble.py", "select", "--runs", args.partner, args.run,
            "--name", f"{args.name}_ensemble", "--config", pair, *scope)
    publish(single, serve=not args.serve_ensemble, base_run=args.run)
    if args.partner:
        publish(pair, serve=args.serve_ensemble, base_run=args.run)
    print("\nDone. Restart the API (backend/start.sh); /api/health shows the served name.")


if __name__ == "__main__":
    main()
