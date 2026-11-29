# College review results

The CSVs currently contain headers only. Populate them from actual evaluation runs; the CNN has one training run (metrics in its `run.json`) but nothing has been exported here yet, and the ViT has not been trained.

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
- Served setup `run2_tta_v1` (run 2 with left-right flip averaging, no retraining): accuracy 0.9762, macro-F1 0.9302,
  276 errors. Measured but not served: `ensemble_v1` (runs 1 and 2 averaged), accuracy 0.9773, macro-F1 0.9326.
  Neither gain over run 2 is significant on test (section 12 of the log). `internal_test_crop_given` rows score
  them the way the app answers, among the classes of the crop the farmer names.
- Run 2 on 23 crops (`run2_tta_23crops_v1`, lemon and malabar spinach not offered; 10,697 test photos): accuracy 0.9946,
  macro-F1 0.9748, 58 errors. A narrower task, not a better model (section 13).
- Served now: `run3_tta_23crops_v1` (run 3, trained with real-world photos; log section 16). Its `internal_test*` rows use the
  larger test set of release `6c350e9162d24f3a` (11,801 photos of 23 crops, including 1,104 real-world ones), so they are
  not comparable with run 2's rows. On the original 10,697 photos it scores 0.9948; real-world and independent results are
  in `field_test/` (log sections 16 to 18).
- `label_review/`: photos whose labels are likely wrong, and the manual decisions on them (31 of 105 corrected).
- Rejection threshold 0.70 for both, chosen on validation (`metadata/*_calibration_validation.json`).
- The scores were recomputed from `best.pt` in fp32, not copied from training, so they can differ from `run.json`
  by one image.
- The numbers above are internal source-split results. On independent field photos the served setup scores 0.43 (TriCrop-Field) and 0.34 (tomato field set); see `field_test/` and log sections 15 to 18. No ViT run has been exported.

Folders: `field_test/` (external PlantDoc test, with attribution), `confusion/` (one class-by-class CSV per run), `metadata/` (export, calibration and reliability files),
`runs/` (each run's settings and test metrics), `history/` (epoch histories and saved console output),
`comparisons/` (paired run-vs-run reports from `ml/src/evaluation/compare_runs.py`), `figures/` (ten report figures as
PNG and PDF with captions and sources, drawn by `ml/src/evaluation/figures.py`). Everything is written by
`ml/src/evaluation/` (see its README).
The `batch_size` column of `comparison.csv` is the latency batch size.
