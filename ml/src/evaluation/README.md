# Shared evaluation
Model-independent (standard library only), so every run is measured by the same code on the same manifests.
For a finished CNN run, `ml/.venv/bin/python ml/evaluate_run.py --run-dir ml/checkpoints/cnn/<run>` performs steps 1 to 4 in order and passes the validation threshold to the export for you (`--no-backend` skips the API table). The steps below are the same commands run by hand.

1. Score a split with the model's own script. CNN: `ml/.venv/bin/python ml/src/models/cnn/score.py --run-dir ml/checkpoints/cnn/<run> --split validation|test`. It writes `scored_<split>.csv` (one row per image with the top-class probability) and `timing_<split>.json` (batch-size-1 latency, device, parameter count).
2. Choose confidence thresholds on **validation** only: `python ml/src/evaluation/calibrate.py --run-dir ml/checkpoints/cnn/<run>`.
3. Rate each class from validation: `python ml/src/evaluation/reliability.py --run-dir ml/checkpoints/cnn/<run> --backend --decisions`. This writes the table the advice engine uses to answer "not sure" for classes the model often gets wrong (see `docs/ADVICE_ENGINE.md`) and `ml/configs/class_decisions.csv`.
4. Export test results: `python ml/src/evaluation/export.py --model cnn --run-dir ml/checkpoints/cnn/<run> --split test --dataset-id internal_test --reject-below 0.70`. This fills `ml/results/comparison.csv`, `per_class_metrics.csv`, `predictions.csv`, `confusion/` and `metadata/`. Re-running replaces the same run's rows.
5. An external real-world set (never trained on): build the manifest with `ml/src/data/field_test.py` (maps folders by `ml/configs/field_test_mapping.csv`, removes duplicates of training data), save logits with `logits.py --manifest ... --out ...`, then `ml/.venv/bin/python ml/src/evaluation/field_test.py --dataset-id <id>`. It applies the frozen served config and writes `ml/results/field_test/`. It does not write `comparison.csv`, whose macro averages assume every class is present.

Compare two exported runs on the same images: `python3 ml/src/evaluation/compare_runs.py --a <run> --b <run>` (add `--split validation` for validation). It writes `ml/results/comparisons/`: both runs' metrics with paired bootstrap 95% intervals, McNemar's exact test, and per-class and per-crop changes. Tests: `python -m unittest ml/src/evaluation/test_compare_runs.py`.

Test-time setups without training: `logits.py` saves logits for several views (sizes, flips), and `ensemble.py select` chooses views and model weights on validation and writes `ml/configs/cnn_serving.json` (what the API serves). `ensemble.py apply` scores the frozen choice for calibrate/reliability/export. `ml/tune_serving.py` runs the whole sequence. Tests: `ml/.venv/bin/python -m unittest ml/src/evaluation/test_ensemble.py`.

Report figures: `ml/.venv/bin/python ml/src/evaluation/figures.py` draws training curves, the setup comparison with paired-test p-values, calibration, weakest classes, per-crop accuracy, error analysis, both confusion matrices and the data overview into `ml/results/figures/` (PNG and PDF; captions in that folder's README). It reads only saved results, so it needs no GPU and no model. Tests: `ml/.venv/bin/python -m unittest ml/src/evaluation/test_figures.py`.

Tests: `python -m unittest ml/src/evaluation/test_export.py`. Retraining steps: `ml/RETRAIN.md`.
