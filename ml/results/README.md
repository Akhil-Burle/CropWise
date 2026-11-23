# College review results

The CSVs currently contain headers only. Populate them from actual evaluation runs; the CNN has one training run (metrics in its `run.json`) but nothing has been exported here yet, and the ViT has not been trained.

- `comparison.csv`: one row per model/run/split/evaluation dataset. Scores are fractions in [0,1], parameter count is total parameters, checkpoint size is bytes, training time is seconds, and latency is milliseconds.
- `per_class_metrics.csv`: one row per class/model/run/dataset. Scores use [0,1]; support counts test images of that class.
- `predictions.csv`: one row per image/model/run/dataset. Export a CNN row and a ViT row for every evaluated image. `correct` and `rejected` are booleans. `predicted_score` is a model score, not a guarantee of correctness.
- `figures/`: generated curves, confusion matrices and comparisons.

Use `cnn`/`vit` for model IDs. `dataset_id` distinguishes controlled and field evaluations; `split_id` identifies immutable shared manifests; `run_id` identifies a training run.

Store run-specific JSON metadata beside exports: model variant, pretrained weights, checkpoint hash, seed, split checksums, labels, transforms, hyperparameters, software versions, hardware and calibration/rejection procedure. Record timing warm-up, repetitions and preprocessing inclusion. Do not use test results to retune models. Keep both models' results regardless of performance.

## Current contents
- CNN run `d053c9012200c857`, `internal_test` (11,616 images): accuracy 0.9696, macro-F1 0.9090, p95 latency 7.7 ms (Intel Arc iGPU, batch 1, forward pass only). Rejection threshold 0.70, chosen on validation (`metadata/*_calibration_validation.json`: ECE 0.009; accepted validation predictions are 98.2% correct at 0.70 and 98.9% at 0.85).
- The scores were recomputed from `best.pt` in fp32, not copied from training. They differ from `run.json` by one image (0.9696 vs 0.9695) because 23 low-confidence predictions flipped between the training-time and later runs on the XPU. Both files are kept.
- These are internal source-split results. No field-photo set or ViT run has been exported yet.
- `confusion/` has one class-by-class CSV per run. `figures/` is empty; no plotting library is in the ML environment.
- Written by `ml/src/evaluation/export.py` (see `ml/src/evaluation/README.md`). The `batch_size` column is the latency batch size.
