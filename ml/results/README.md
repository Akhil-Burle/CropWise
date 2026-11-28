# College review results

The CSVs contain two measured CNN runs. ViT scripts are implemented, but no ViT has been trained or exported
yet. Populate ViT rows only from actual evaluation runs; see the [ViT handoff guide](../src/models/vit/README.md).

- `comparison.csv`: one row per model/run/split/evaluation dataset. Scores are fractions in [0,1], parameter count is total parameters, checkpoint size is bytes, training time is seconds, and latency is milliseconds.
- `per_class_metrics.csv`: one row per class/model/run/dataset. Scores use [0,1]; support counts test images of that class.
- `predictions.csv`: one row per image/model/run/dataset. Export a CNN row and a ViT row for every evaluated image. `correct` and `rejected` are booleans. `predicted_score` is a model score, not a guarantee of correctness.
- `figures/`: generated curves, confusion matrices and comparisons.

Use `cnn`/`vit` for model IDs. `dataset_id` distinguishes controlled and field evaluations; `split_id` identifies immutable shared manifests; `run_id` identifies a training run.

Store run-specific JSON metadata beside exports: model variant, pretrained weights, checkpoint hash, seed, split checksums, labels, transforms, hyperparameters, software versions, hardware and calibration/rejection procedure. Record timing warm-up, repetitions and preprocessing inclusion. Do not use test results to retune models. Keep both models' results regardless of performance.

## Current contents

The full record of both CNN runs (settings, every epoch, what happened during training, paired statistics,
calibration, reliability, checksums, limits) is in **[CNN_TRAINING_LOG.md](CNN_TRAINING_LOG.md)**.

- CNN run `d053c9012200c857` (EfficientNet-B0, 7 Nov 2026), `internal_test` (11,616 images): accuracy 0.9696,
  macro-F1 0.9090, p95 latency 7.7 ms (Intel Arc iGPU, batch 1, forward pass only).
- CNN run `d053c9012200c857_convnext_tiny` (ConvNeXt-Tiny, 28 Nov 2026), same images: accuracy 0.9756,
  macro-F1 0.9281, p95 latency 11.8 ms. On test it is better than run 1 (paired bootstrap 95% CI of the macro-F1
  gain +0.008 to +0.030, McNemar p = 4 × 10⁻⁵); on validation the two runs are level (p = 0.85).
- Rejection threshold 0.70 for both, chosen on validation (`metadata/*_calibration_validation.json`).
- The scores were recomputed from `best.pt` in fp32, not copied from training, so they can differ from `run.json`
  by one image.
- These are internal source-split results. No field-photo set or ViT run has been exported yet.

Folders: `confusion/` (one class-by-class CSV per run), `metadata/` (export, calibration and reliability files),
`runs/` (each run's settings and test metrics), `history/` (epoch histories and saved console output),
`comparisons/` (paired run-vs-run reports from `ml/src/evaluation/compare_runs.py`). `figures/` is empty: no
plotting library is in the ML environment. Everything is written by `ml/src/evaluation/` (see its README).
The `batch_size` column of `comparison.csv` is the latency batch size.
