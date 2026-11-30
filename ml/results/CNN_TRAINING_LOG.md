# CNN training log

**Status (30 Nov 2026): development reopened once, for real-world photos (sections 15 to 18).** The app serves run 3,
ConvNeXt-Tiny trained on the same recipe plus real-world photos (`6c350e9162d24f3a_convnext_tiny`), with flip averaging at
288 px for 23 crops (`run3_tta_23crops_v1`, `ml/configs/cnn_serving.json`). Since section 18 the answer is always one of
the crop the farmer picked. Accuracy, crop given: 0.9948 on the original internal test photos (run 2: 0.9950), 0.823 on
held-out web photos from the sources run 3 trained on (run 2: 0.484), and 0.429 on the independent TriCrop-Field set
(run 2: 0.391). Real-world accuracy is still low on photos unlike the training data. Run 2
(`run2_tta_23crops_v1`, `ml/configs/cnn_serving_run2_tta_23crops_v1.json`) remains reproducible. Lemon and malabar spinach
are still not offered (section 13).
The record of every CNN run on the CropWise dataset, for reports and papers. Each figure below is copied
from a file in this folder, named next to it. Nothing here was tuned on the test split.

| | Run 1 | Run 2 |
|---|---|---|
| Run id | `d053c9012200c857` | `d053c9012200c857_convnext_tiny` |
| Date | 7 Nov 2026 | 28 Nov 2026 |
| Backbone | EfficientNet-B0 (ImageNet) | ConvNeXt-Tiny (ImageNet) |
| **Test accuracy** | 0.9696 | **0.9756** |
| **Test macro-F1** | 0.9090 | **0.9281** |
| Test errors (of 11,616) | 353 | **284** |
| Validation accuracy / macro-F1 | 0.9662 / 0.9298 | 0.9666 / 0.9313 |
| Parameters / checkpoint | 4.14 M / 16.9 MB | 27.9 M / 111.7 MB |
| Inference, batch 1, Intel Arc (mean / p95) | 7.3 / 7.7 ms | 10.3 / 11.8 ms |
| Training time | 71.0 min (13 epochs) | 99.4 min (8 epochs) |

The app serves run 2 with flip averaging on 23 crops, without lemon and malabar spinach (`run2_tta_23crops_v1`:
test accuracy 0.9946, macro-F1 0.9748 on those crops; section 13). On all 25 crops the served model scores
0.9762 / 0.9302 (`run2_tta_v1`, section 12). Test metrics: `comparison.csv` (scored again in fp32 by `score.py`). Run 2 is better on the test split, and the
difference is statistically significant. On the validation split the two runs are level. Read section 6 before
quoting a single number.

## 1. Data (the same for both runs)

- Release `d053c9012200c857` (`ml/data/processed/releases/d053c9012200c857/summary.json`): 65,978 images,
  105 classes, 25 crops, 11 public sources. PlantVillage supplies 36,127 of them (55%).
- Split by capture group, so related photos never cross splits: train 45,279, validation 9,083, test 11,616.
  Both runs use the identical test images: `compare_runs.py` checks the image ids and the true labels.
- Training images per class range from 17 to 3,617 (median 331).
- 275 exact pixel duplicates were removed, and 22,022 images were held in quarantine (see the dataset report).
- Labels are the publishers' labels and were not independently verified. The test split is an internal
  source split, not a field test.

## 2. Hardware and software

Intel Core Ultra 5 225H (14 threads), Intel Arc integrated GPU (PyTorch XPU), 22 GB RAM, Ubuntu 26.04.1
(kernel 7.0.0-44). Python 3.14.4, PyTorch 2.15.0+xpu, torchvision 0.29.2+xpu, scikit-learn 1.9.1, Pillow 13.0.0.

## 3. Run 1: EfficientNet-B0 (`d053c9012200c857`)

**Settings** (`runs/cnn_d053c9012200c857_run.json`): ImageNet weights `EfficientNet_B0_Weights.DEFAULT`,
224 px, batch 64, AdamW (learning rate 1e-4, weight decay 1e-4), plain cross-entropy, standard augmentation
(random resized crop 0.75–1.0, horizontal flip, rotation ±15°, light colour jitter), and ReduceLROnPlateau
(×0.5 after 2 epochs without a validation macro-F1 gain). FP32, early-stopping patience 5, seed 42.

**Epochs** (`history/cnn_d053c9012200c857_history.csv`):

| Epoch | LR | Time (s) | Train loss | Train acc | Train mF1 | Val loss | Val acc | Val mF1 |
|---|---|---|---|---|---|---|---|---|
| 1 | 1e-4 | 339 | 1.0524 | 0.7888 | 0.6014 | 0.2790 | 0.9184 | 0.7715 |
| 2 | 1e-4 | 328 | 0.2040 | 0.9408 | 0.8479 | 0.1736 | 0.9439 | 0.8619 |
| 3 | 1e-4 | 321 | 0.1373 | 0.9572 | 0.9036 | 0.1274 | 0.9585 | 0.9052 |
| 4 | 1e-4 | 321 | 0.1086 | 0.9646 | 0.9260 | 0.1339 | 0.9565 | 0.9071 |
| 5 | 1e-4 | 320 | 0.0922 | 0.9688 | 0.9336 | 0.1261 | 0.9596 | 0.9137 |
| 6 | 1e-4 | 324 | 0.0811 | 0.9723 | 0.9426 | 0.1186 | 0.9619 | 0.9198 |
| 7 | 1e-4 | 325 | 0.0711 | 0.9759 | 0.9489 | 0.1117 | 0.9650 | 0.9263 |
| **8** | 1e-4 | 335 | 0.0606 | 0.9791 | 0.9558 | 0.1184 | 0.9659 | **0.9290** |
| 9 | 1e-4 | 327 | 0.0556 | 0.9811 | 0.9607 | 0.1159 | 0.9640 | 0.9241 |
| 10 | 1e-4 | 322 | 0.0492 | 0.9835 | 0.9666 | 0.1234 | 0.9638 | 0.9238 |
| 11 | 5e-5 | 323 | 0.0451 | 0.9845 | 0.9672 | 0.1306 | 0.9640 | 0.9201 |
| 12 | 5e-5 | 326 | 0.0287 | 0.9905 | 0.9809 | 0.1261 | 0.9655 | 0.9223 |
| 13 | 5e-5 | 322 | 0.0253 | 0.9915 | 0.9833 | 0.1219 | 0.9682 | 0.9278 |

The best epoch was 8, and training stopped early after epoch 13 (no gain in 5 epochs). The learning rate was
halved before epoch 11. Total time 4,259 s. The console output is kept in `history/cnn_d053c9012200c857_console.txt`.
`ml/checkpoints/cnn/run1_backup/best.pt` is a byte-identical copy (same SHA-256, section 9).

## 4. Run 2: ConvNeXt-Tiny (`d053c9012200c857_convnext_tiny`)

**Why these settings.** Pilot trials on the full train split, all scored on validation macro-F1 (the trial
checkpoints were temporary and are not kept):

| Trial (same recipe as run 2 unless stated) | Epochs | Val mF1 | Time per epoch |
|---|---|---|---|
| EfficientNet-B0 | 3 | 0.9170 | about 5.6 min |
| ConvNeXt-Tiny | 3 | 0.9285 | about 9.9 min |
| ConvNeXt-Tiny, at most 400 images per class per epoch | 5 | 0.9284 | about 6.1 min |

ConvNeXt-Tiny matched run 1's best validation score after 3 epochs. Capping images per class saved time per
epoch but not per unit of accuracy, so run 2 used every image. Measured training throughput on this GPU (bf16):
EfficientNet-B0 163 images/s, EfficientNet-B2 79, EfficientNet-V2-S 45, ConvNeXt-Tiny 78–92. `torch.compile`
does not work on this GPU (no Triton backend).

**Settings** (`runs/cnn_d053c9012200c857_convnext_tiny_run.json`): ImageNet weights
`ConvNeXt_Tiny_Weights.DEFAULT`, 224 px, batch 32, 8 epochs.
- Optimiser: AdamW, learning rate 1e-4 for the backbone and 1e-3 for the new output layer (×10), weight decay
  0.05. Biases, norm weights and ConvNeXt layer-scale parameters have no weight decay.
- Schedule: one linear warm-up epoch (×0.1 → ×1), then cosine decay to 1e-6. No early stop.
- Loss: cross-entropy with label smoothing 0.1 and class weights ∝ 1/√(training images per class), with a mean
  of 1. Validation and test loss are unweighted and unsmoothed.
- Augmentation (training only): random resized crop 0.4–1.0, horizontal and vertical flip, rotation ±30°
  (p 0.7), perspective (p 0.2), colour jitter (brightness and contrast 0.25, saturation 0.15, hue 0.01), Gaussian
  blur (p 0.2) and random erasing (p 0.25). Hue and tone-curve operations were left out on purpose, because
  yellowing and spot colour separate several lemon and malabar spinach classes. CutMix on 25% of batches.
- Exponential moving average of the weights (decay 0.999). Validation, checkpoint selection and testing use the
  averaged weights.
- bf16 autocast, `channels_last`, 8 data workers, seed 42.

**Epochs** (`history/cnn_d053c9012200c857_convnext_tiny_history.csv`):

| Epoch | LR | Time (s) | Train loss | Train acc | Train mF1 | Val loss | Val acc | Val mF1 |
|---|---|---|---|---|---|---|---|---|
| 1 | 1.0e-5 → 1e-4 | 1,297 | 2.2823 | 0.7078 | 0.6220 | 0.5202 | 0.9203 | 0.8458 |
| 2 | 1.00e-4 | 680 | 1.5015 | 0.8657 | 0.8025 | 0.2644 | 0.9608 | 0.9278 |
| 3 | 9.51e-5 | 655 | 1.3755 | 0.8852 | 0.8375 | 0.2591 | 0.9632 | 0.9264 |
| 4 | 8.14e-5 | 655 | 1.3263 | 0.8968 | 0.8581 | 0.2576 | 0.9655 | 0.9281 |
| 5 | 6.15e-5 | 651 | 1.2906 | 0.9059 | 0.8786 | 0.2588 | 0.9664 | 0.9280 |
| **6** | 3.95e-5 | 640 | 1.2589 | 0.9117 | 0.8921 | 0.2588 | 0.9665 | **0.9307** |
| 7 | 1.96e-5 | 627 | 1.2326 | 0.9176 | 0.9003 | 0.2607 | 0.9670 | 0.9253 |
| 8 | 5.90e-6 | 632 | 1.2223 | 0.9208 | 0.9088 | 0.2640 | 0.9673 | 0.9252 |

Notes for reading this table:
- The training columns are lower than validation, and lower than run 1's, because they are measured on
  augmented, CutMix-mixed batches with smoothed targets. They are not comparable to the validation columns.
- Validation loss is not comparable between runs: label smoothing keeps run 2's cross-entropy near 0.26 even
  where accuracy is higher.
- The best epoch was 6 (val mF1 0.9307), and that checkpoint was kept. Epochs 7 and 8 had slightly higher
  validation accuracy but lower macro-F1, so a few small classes got worse while large ones improved.

**What happened during the run** (28 Nov 2026, started 15:09, training finished 16:47, total 5,967 s):
- **Epoch 1 took 1,297 s, about twice as long as the others.** From 14:57 to 15:27, an unrelated 5-run experiment
  sweep (`/tmp/bench/px_all.sh`, ConvNeXt-Tiny on a 31-class subset in `/tmp/px`) trained on the same GPU. It
  was not part of this work, and its origin is unknown. It was stopped at 15:27, without touching the run's
  processes. No other run shared the GPU after that. The sweep did not change the data, the code or the
  settings, so it changes the timing figures only. A clean run would take about 89 minutes.
- **The laptop power profile was switched from Performance to Balanced before the run.** Clean epochs took
  627–680 s, against about 595 s in the pilot trial on Performance.
- After training, `train.py` fitted a softmax temperature on validation: T = 0.645 (validation NLL 0.259 →
  0.118). It is stored in `best.pt`, and every score below includes it. Temperature scaling never changes the
  predicted class.
- Then `ml/evaluate_run.py` ran: `score.py` on validation and test (fp32), `calibrate.py`, `reliability.py
  --backend --decisions` and `export.py`. The last step also replaced the API's class table and
  `ml/configs/class_decisions.csv`; see section 8.
- The console output was only partly saved: `history/cnn_d053c9012200c857_convnext_tiny_console_partial.txt`.
  The history CSV is the complete record.
- `run.json` reports test accuracy 0.97564 (scored during training in bf16); the fp32 re-scoring used
  everywhere else gives 0.97555, a one-image difference. Run 1 had the same kind of difference (0.96952 vs
  0.96961).

## 5. Test results (11,616 images, both runs on the same images)

From `comparisons/cnn_d053c9012200c857__vs__d053c9012200c857_convnext_tiny_internal_test.json`. The 95%
intervals come from 1,000 bootstrap resamples of the test images (seed 20261128). Each resample is shared by
both runs, so the interval of the difference is paired. Macro averages count all 105 classes.

| Metric | Run 1 | Run 2 | Run 2 − Run 1 (95% CI) |
|---|---|---|---|
| Accuracy | 0.9696 (0.9664–0.9729) | 0.9756 (0.9728–0.9781) | **+0.0059 (+0.0032 to +0.0087)** |
| Macro precision | 0.9238 (0.9127–0.9331) | 0.9293 (0.9170–0.9362) | +0.0055 (−0.0075 to +0.0166) |
| Macro recall | 0.9133 (0.9040–0.9228) | 0.9329 (0.9250–0.9409) | **+0.0196 (+0.0087 to +0.0287)** |
| Macro-F1 | 0.9090 (0.8971–0.9182) | 0.9281 (0.9184–0.9352) | **+0.0191 (+0.0082 to +0.0302)** |

- **Errors.** Errors fell from 353 to 284 (−19.5%). Run 2 alone got 173 images right, and run 1 alone got 104
  right. McNemar's exact test gives p = 4.0 × 10⁻⁵. Both runs got 180 images wrong.
- **Same-crop errors.** Errors within the right crop fell from 326 to 276. In both runs more than 92% of
  errors name the right crop and the wrong problem.
- **Per crop** (test accuracy, run 1 → run 2): papaya 0.865 → 0.955 (245 images), lemon 0.711 → 0.749 (470),
  yardlong bean 0.595 → 0.676 (37), eggplant 0.975 → 0.996, chilli 0.986 → 1.000, snake gourd 0.947 → 1.000
  (19), bottle gourd 1.000 → 0.983 (237). Other crops changed by less than 0.01.
- **Largest per-class F1 gains** (test images in brackets): papaya ringspot 0.797 → 0.952 (74), papaya
  bacterial spot 0.725 → 0.899 (35), lemon black spot 0.421 → 0.769 (14), lemon bacterial blight
  0.174 → 0.353 (17), malabar spinach anthracnose 0.632 → 0.839 (15), eggplant early blight 0.667 → 0.933 (14),
  eggplant leaf curl 0.647 → 0.900 (11).
- **Largest drops:** yardlong bean yellow mosaic 0.545 → 0.000 (8 images), malabar spinach healthy
  0.876 → 0.837 (209), lemon greening 0.768 → 0.733 (86), bottle gourd anthracnose 1.000 → 0.962 (50).
- **Most frequent run 2 confusions:** malabar spinach healthy → bacterial spot (20), pest damage → bacterial
  spot (13), healthy → pest damage (13), bacterial spot → healthy (12); lemon greening → healthy (9).
- Per-class tables: `per_class_metrics.csv`. Confusion matrices: `confusion/`. Every prediction: `predictions.csv`.

## 6. Validation results (9,083 images): no significant difference

From `comparisons/…_internal_validation.json` (same method as section 5):

| Metric | Run 1 | Run 2 | Run 2 − Run 1 (95% CI) |
|---|---|---|---|
| Accuracy | 0.9662 | 0.9666 | +0.0004 (−0.0031 to +0.0039) |
| Macro-F1 | 0.9298 | 0.9313 | +0.0015 (−0.0078 to +0.0106) |

Errors: 307 vs 303. McNemar: only run 2 right 127, only run 1 right 123, p = 0.85. Per crop, run 2 is better on
papaya (0.886 → 0.955) and lemon (0.701 → 0.724), and worse on cucumber (0.996 → 0.948, 250 images: healthy and
downy mildew) and yardlong bean (0.933 → 0.800, 45 images).

**How to report the two splits together.** Both runs chose their checkpoint by validation macro-F1, so both
validation scores are slightly optimistic. The test split played no part in any choice, which makes it the
fair comparison. The gain on test is significant, and the absence of a gain on validation shows it is modest
and not uniform across crops. A paper should report both, and should not call run 2 better on every crop.
The changes in classes with fewer than 20 test images are within a few photos and should not be quoted as findings.

## 7. Calibration and the app's thresholds (validation)

From `metadata/cnn_<run>_calibration_validation.json`. The app answers "ask an expert" below 0.70 and "sure" from 0.85.

| | Run 1 | Run 2 (T = 0.645) |
|---|---|---|
| Expected calibration error (10 bins) | 0.0090 | 0.0099 |
| Answered at ≥ 0.70 (coverage / accuracy of those) | 96.6% / 98.2% | 97.6% / 98.0% |
| Called "sure" at ≥ 0.85 (coverage / accuracy) | 94.1% / 98.9% | 96.2% / 98.6% |
| Wrong answers still accepted at 0.70 | 159 | 176 |

Run 2 answers more photos at both thresholds, at about the same accuracy. In absolute terms it accepts 17
more wrong answers at 0.70 on validation. The lowest threshold reaching 98% accepted accuracy is 0.70 for both
runs, which the export used.

## 8. Per-class reliability tiers (validation; what the app shows)

From `metadata/cnn_<run>_class_reliability.json`. A low class makes the advice engine say "not sure"; a moderate
class is never called "sure".

| | Reliable | Moderate | Low |
|---|---|---|---|
| Run 1 | 70 | 25 | 10 |
| Run 2 | 71 | 27 | 7 |

Changes: 4 classes went low → moderate, 3 moderate → reliable, 2 reliable → moderate and 1 moderate → low.
Still low in run 2: lemon anthracnose, bacterial blight, black spot, healthy, leafminer and melanose, and
malabar spinach downy mildew. These are the classes the label review in `docs/CLASS_REVIEW.md` targets.

**Serving state (superseded on 29 Nov 2026, see section 12:** the app now serves run 2 with flip averaging,
`run2_tta_v1`, and its table is installed). `evaluate_run.py` installed run 2's table in
`backend/cropwise_api/advisory/data/class_reliability.json` and rewrote `ml/configs/class_decisions.csv` with run
2's numbers. Since 28 Nov 2026 the app serves run 2 by default (`DEFAULT_RUN_ID` in
`backend/cropwise_api/ml/cnn.py` and the default of `predict.py`), so the table is active. This was checked
by starting the API with no settings: `/api/health` reports `convnext_tiny`, run `d053c9012200c857_convnext_tiny`.
A lemon "healthy" test photo predicted at 0.94 came back as "We are not sure if your lemon is healthy",
because run 2 is right only about 60 times in 100 when it names that class. Run 1 is kept for comparison and
is not served. Its table is in `metadata/cnn_d053c9012200c857_class_reliability.json`.

## 9. Files and checksums

| What | Where |
|---|---|
| Summary of both runs (tracked) | `comparison.csv`, `per_class_metrics.csv`, `predictions.csv`, `confusion/` |
| Settings and test metrics of each run | `runs/cnn_<run>_run.json` (`run.json` without the class map) |
| Epoch histories | `history/cnn_<run>_history.csv` |
| Calibration, reliability, export metadata | `metadata/` |
| Paired test and validation comparison | `comparisons/` |
| Checkpoints (not in Git) | `ml/checkpoints/cnn/<run>/best.pt`; run 2 also has `last.pt` (optimiser state, 447 MB, for `--resume` only) |

SHA-256 of `best.pt`:
- run 1 (and `run1_backup`): `d5cdc313a24a6cdb52b9a1a8ba3cfc0d46ba2ef4d47e93bcfcd6a1f082ef5f48`
- run 2: `f5d1eead41041b97206e799d062416ed7b4de6243d012af20ecd3bb50cef1870` (after the temperature was written in)

## 10. Reproducing

```
# Run 2 (the trainer's defaults are this recipe)
ml/.venv/bin/python ml/src/models/cnn/train.py --release d053c9012200c857 --dataset-dir ml/data/processed/releases/d053c9012200c857
ml/.venv/bin/python ml/evaluate_run.py --run-dir ml/checkpoints/cnn/d053c9012200c857_convnext_tiny

# Run 1 (approximately: the current loader also drops the last incomplete training batch)
ml/.venv/bin/python ml/src/models/cnn/train.py --release d053c9012200c857 --dataset-dir ml/data/processed/releases/d053c9012200c857 \
  --arch efficientnet_b0 --scheduler plateau --augment standard --class-weights none --label-smoothing 0 --ema 0 \
  --mix-prob 0 --head-lr-mult 1 --weight-decay 1e-4 --batch-size 64 --epochs 20 --patience 5 --amp off --no-channels-last \
  --output-dir ml/checkpoints/cnn/<new folder>

# The paired comparison
python3 ml/src/evaluation/compare_runs.py --a d053c9012200c857 --b d053c9012200c857_convnext_tiny
python3 ml/src/evaluation/compare_runs.py --a d053c9012200c857 --b d053c9012200c857_convnext_tiny --split validation
```

Training on the XPU is not bit-exact: a rerun with the same seed gives slightly different numbers.

## 11. Limits to state in any report

- One seed per run, so the run-to-run spread is unknown. The bootstrap intervals cover the choice of test
  images, not training randomness.
- The test split comes from the same 11 public sources as training, so these are not field accuracies. The one
  external check (section 15, PlantDoc web photos) scored 13%.
- Labels are publisher labels. `docs/CLASS_REVIEW.md` documents likely wrong labels in lemon,
  malabar spinach and papaya.
- PlantVillage makes up 55% of the images and is close to saturated (run 1's mean test F1 over the crops PlantVillage covers is 0.995). Overall
  accuracy is therefore dominated by easy, lab-style photos. Macro-F1 and the per-crop figures say more about
  the hard classes.

## 12. Test-time improvements without training (29 Nov 2026)

No model was retrained. Both checkpoints were scored again under several test-time views, and the choice was
made on validation only (`ml/src/evaluation/ensemble.py select`). The frozen choice was then scored once on
test. Tools: `logits.py` (saves logits for every view), `ensemble.py` (select / apply) and `ml/tune_serving.py`
(the whole procedure for a future run).

**Candidates** (fixed in `ensemble.py`): per model, views at 224, 256 and 288 px, each with and without
left-right ("h") and up-down ("v") flips, averaged as probabilities; for the pair, weights 0.5–0.8 on run 2.
That makes 6 candidates for run 2 alone and 60 with both runs.

**Validation, single models** (9,083 images): flip averaging helps run 2 (errors 303 → 276, macro-F1 0.9313 →
0.9361) and does not help run 1 (307 → 311). Larger views hurt both models alone, for example run 2 at 288 px
with flips gets macro-F1 0.9340, but they help in the pair.

**Chosen setups**

| Setup (run id) | Members and views | Temperature |
|---|---|---|
| `run2_tta_v1` (**served**) | run 2 at 224 px, plain + left-right flip | 0.988 |
| `ensemble_v1` (measured, not served) | 0.5 × run 1 at 224 px plain + flip, 0.5 × run 2 at 288 px plain + flip | 0.907 |

Configs: `ml/configs/cnn_serving.json` (served) and `ml/configs/cnn_serving_ensemble.json`.

**Results against run 2 alone** (`comparisons/cnn_d053c9012200c857_convnext_tiny__vs__<setup>_internal_<split>.json`,
paired bootstrap as in section 5):

| | Split | Accuracy | Macro-F1 | Errors | Δ macro-F1 (95% CI) | McNemar (only new right / only run 2 right, p) |
|---|---|---|---|---|---|---|
| Run 2 | validation | 0.9666 | 0.9313 | 303 | | |
| `run2_tta_v1` | validation | 0.9698 | 0.9375 | 274 | +0.0062 (+0.0031 to +0.0101) | 37 / 8, p = 1.5 × 10⁻⁵ |
| `ensemble_v1` | validation | 0.9730 | 0.9462 | 245 | +0.0150 (+0.0082 to +0.0225) | 100 / 42, p = 1.2 × 10⁻⁶ |
| Run 2 | test | 0.9756 | 0.9281 | 284 | | |
| `run2_tta_v1` | test | 0.9762 | 0.9302 | 276 | +0.0021 (−0.0036 to +0.0086) | 27 / 19, p = 0.30 |
| `ensemble_v1` | test | 0.9773 | 0.9326 | 264 | +0.0044 (−0.0038 to +0.0128) | 73 / 53, p = 0.09 |

**How to read this.** Both setups were chosen on validation, so their validation gains are partly selection.
On test, the independent check, both move in the same direction but neither gain is statistically
significant. Report the test row and the confidence interval, not the validation gain. Flip averaging is a
symmetry the model was trained with, and it is almost free (two passes instead of one), which is why it is served.

**Crop-given scoring.** The app already picks the answer among the classes of the crop the farmer names
(`backend/cropwise_api/diagnosis.py`). Scored that way (`dataset_id internal_test_crop_given`), test accuracy is
0.9763 for `run2_tta_v1` and 0.9776 for `ensemble_v1`, one and four fewer errors. Almost every error is already
within the right crop, so this rule adds little on this test set. It matters more for real photos.

**Calibration** (validation, `metadata/cnn_<setup>_calibration_validation.json`):

| | ECE | Answered at ≥ 0.70 (coverage / accuracy) | Wrong answers accepted at 0.70 | "Sure" at ≥ 0.85 (coverage / accuracy) |
|---|---|---|---|---|
| Run 2 | 0.0099 | 97.6% / 98.0% | 176 | 96.2% / 98.6% |
| `run2_tta_v1` | 0.0138 | 97.8% / 98.1% | 171 | 96.2% / 98.6% |
| `ensemble_v1` | 0.0042 | 96.4% / 98.8% | 105 | 94.3% / 99.3% |

**Reliability tiers of the served setup** (`metadata/cnn_run2_tta_v1_class_reliability.json`, now installed in
the API): 73 reliable, 24 moderate, 8 low (run 2 alone: 71 / 27 / 7). Chilli cercospora leaf spot and cucumber
downy mildew moved up to reliable. Yardlong bean leaf curl (14 validation photos) moved down to low.

**Cost** (forward passes only, Intel Arc, estimated as member latency × views): run 2 10.3 ms, `run2_tta_v1` about
21 ms, `ensemble_v1` about 35 ms (two models, 32.0 M parameters). On the API's CPU default, each answer still
takes well under a second.

**Serving now.** With no settings, the API loads `ml/configs/cnn_serving.json`: `/api/health` reports model
`convnext_tiny`, run `run2_tta_v1`. The backend computes exactly what `ensemble.py` evaluated: on 40 validation
photos the largest probability difference was 0.0001, with the same top answer on all 40. `ensemble_v1` uses run 1
as well, so it is not served, at your request to use the second model only. To serve it, copy
`cnn_serving_ensemble.json` over `cnn_serving.json` and install its reliability table.

**Label-error candidates.** `label_review/validation_candidates_ensemble_v1.csv` lists 105 validation photos where
both runs together confidently disagree with the label, by the confident-learning rule. None of the runs trained
on validation. 59 are lemon and 42 malabar spinach, and 46 overlap with the earlier 98-image list. For the
training split, `ml/src/data/oof.py` produces the same list from out-of-fold models, which needs 5 short trainings.

## 13. Validation label review and the served scope: 23 crops (29 Nov 2026)

**Manual review.** The 105 validation photos from section 12 were reviewed by hand (reviewer: Akhil) with
`ml/src/data/review_images.py`: 47 labels kept, 31 corrected, 27 marked uncertain. Decisions:
`label_review/manual_review_decisions.csv`. The corrections went through `apply_review.py` into release
`57b84ac26435c2a8`, built with `prepare.py --inherit-splits d053c9012200c857`. It contains the same 65,978 photos
in the same splits, with only those 31 validation labels changed; the test split is identical. That is 30% of
the flagged photos, mostly malabar spinach "healthy" leaves showing bacterial spot or downy mildew, and lemon
"greening" leaves that look healthy. Training labels were not reviewed, so no model was retrained on it.

**Scope decision.** The app no longer offers lemon and malabar spinach. Reasons:
1. The models were unreliable on them: test accuracy 0.749 (lemon, 470 photos) and 0.780 (malabar spinach, 449
   photos), against 0.995 on the other 23 crops. The two crops caused 217 of the 275 test errors.
2. The manual audit above found wrong labels in 31 of the 105 flagged photos (30%), mostly the "healthy" vs
   disease and "greening" vs healthy confusions. Because the photos were flagged by the models' disagreement, this is
   not an error rate for the whole datasets, which is unknown.
3. Several classes in these datasets look alike, so the labels are hard to apply consistently.
The model and its training data are unchanged (105 classes). At serving time, the 18 classes of those two crops are
removed and the other probabilities renormalised (`excluded_crops` in `ml/configs/cnn_serving.json`). `/api/crops`
lists 23 crops. Dropping them narrows the task; it does not make the model better on the remaining crops, which
already scored 0.995 before the change and were never answered as lemon or malabar spinach. State it that way.

**Wording for a report or slide.** "Scope: 23 crops. Lemon and malabar spinach were excluded after a label audit and
weak results: test accuracy 75% and 78% against 99.5% on the other crops, and 31 of the 105 photos the models
disagreed with had wrong labels. We report both scopes: 97.6% accuracy on all 25 crops, 99.5% on the 23 served crops."

Measured on the test split with the served model before the change (crop-given, `run2_tta_v1`):

| Scope | Test photos | Accuracy | Macro-F1 | Errors |
|---|---|---|---|---|
| All 25 crops | 11,616 | 0.9763 | 0.9305 | 275 |
| Lemon and malabar spinach only | 919 | 0.749 / 0.780 | | 217 |
| The other 23 crops | 10,697 | 0.9946 | 0.9745 | 58 |

No photo of the other 23 crops was ever answered as lemon or malabar spinach, so removing the two crops changes
no answer for any other crop.

**Served setup `run2_tta_23crops_v1`.** Run 2 only, chosen on validation among the same 6 view sets, with the
corrected labels and the 23 crops: 224 px plain + left-right + up-down flip, temperature 0.881.

| Split (23 crops) | Photos | Accuracy | Macro-F1 (87 classes) | Errors |
|---|---|---|---|---|
| Validation, corrected labels | 8,162 | 0.9926 | 0.9838 | 60 |
| Test, all 87 classes | 10,697 | 0.9944 | 0.9741 | 60 |
| Test, crop-given (as the app answers) | 10,697 | **0.9946** | **0.9748** | **58** |

For comparison, run 2 alone (no flips, scored over all 105 classes) gets 0.9938 accuracy and 66 errors on the
same 10,697 test photos. Calibration (validation):
ECE 0.0037. Every threshold keeps accepted answers above 98% accurate, so the export uses the app's own 0.70.
Reliability tiers (installed in the API): 72 reliable, 14 moderate, 1 low (yardlong bean leaf curl, 14 validation
photos). The API was checked with no settings: `/api/health` reports run `run2_tta_23crops_v1` with 87 classes,
`/api/crops` lists 23 crops without lemon or malabar spinach, and its probabilities match `ensemble.py` within
0.0005, with the same top answer on 40 of 40 validation photos.

The previous served setup, all 25 crops, is kept as `ml/configs/cnn_serving_run2_tta_v1.json`. To offer lemon
and malabar spinach again, run `ml/tune_serving.py --run d053c9012200c857_convnext_tiny --name <name>
--exclude-crops` (with no crops listed).

## 14. Figures (29 Nov 2026)

`ml/results/figures/` holds ten report figures (PNG and PDF) drawn from the files cited in this log by
`ml/src/evaluation/figures.py`, with a caption and source for each in `figures/README.md`: training curves
(`fig01`), the four setups with paired-test p-values (`fig02`), calibration and the app's thresholds (`fig03`), the
35 weakest classes (`fig04`), accuracy per crop (`fig05`), error analysis (`fig06`), the two confusion matrices
(`fig07a`, `fig07b`) and the data overview (`fig08`). Two points the figures make that are easy to overstate:
the confidence threshold alone catches only a minority of errors (for the served setup, 15 of 60 validation errors
fall below 0.70 and 28 have confidence of 0.95 or more), and the confusions concentrate in lemon and malabar
spinach, which the 23-crop scope excludes.

## 15. External field test on PlantDoc (30 Nov 2026)
*Numbers in this section use the earlier crop rule (all classes when the given crop gets under 20%); section 18 has
them under the current rule.*
**Question.** Does the 99.5% on the internal test set carry over to photos taken outside the training sources?
**Data.** PlantDoc (Singh et al., CoDS-COMAD 2020, CC BY 4.0): 2,579 internet-scraped photos in 27 folders, many
with whole plants, soil, hands, collages and watermarks. Folders were mapped to served classes by
`ml/configs/field_test_mapping.csv` (reason per folder). Kept 1,718 photos in 21 classes of 8 crops (apple, bell
pepper, cherry, grape, peach, potato, strawberry, tomato). Removed: 677 of crops the app does not serve, 130 squash
(not pumpkin), 53 repeats inside PlantDoc (its train and test folders overlap), 1 file outside any class folder. No photo was
a duplicate of a train, validation or test photo of release 57b84ac26435c2a8 (same pixels, or perceptual hash within
Hamming distance 2 under rotation and flip; the nearest kept photo is at distance 4, and a re-saved, rotated training
photo is caught at distance 2). Tool: `ml/src/data/field_test.py`.
**Protocol.** The served setup was applied frozen (three views, serving temperature, 23 crops, crop given as in the
app) once, by `ml/src/evaluation/field_test.py`. The same code on 1,000 random internal test photos gives 0.995, so the
result is not a pipeline fault. No threshold, view or rule was changed afterwards.
| | Internal test (23 crops) | PlantDoc field test |
|---|---|---|
| Photos | 10,697 | 1,718 |
| Accuracy, crop given (as in the app) | 0.9946 | **0.1333** (95% CI 0.117 to 0.150, photo resampling) |
| Accuracy, no crop given | | 0.1217 |
| Macro-F1 over classes present | 0.9748 | 0.1612 |
| Answered at the 0.70 threshold | | 55.9% |
| Accuracy when answered / when "not sure" | | 0.228 / 0.013 |
| Healthy vs diseased (right side) | | 0.831 |
Per crop (accuracy): tomato 0.158 (710 photos), apple 0.155, grape 0.167, strawberry 0.156, potato 0.127, bell pepper
0.062, peach 0.027, cherry 0.000. Per class: `ml/results/field_test/plantdoc_v1_per_class.csv`. Best class is tomato late blight (recall
0.50); tomato healthy, bacterial spot and mosaic virus and cherry healthy score 0.
**What the numbers show.**
- The model does not recognise the crop on these photos. In 78% of them the crop the farmer gives holds under 20%
  of the probability, and the app then falls back to all 87 classes. Predictions pile up in a few classes
  (chilli cercospora leaf spot 243, papaya leaf curl 200, bitter gourd healthy 107). Forced inside the given crop,
  accuracy is 0.513. That figure was added after the first look and is secondary; the app does not do this, and the
  serving rule was not changed on this set.
- The "not sure" threshold does not protect here. 699 photos score 0.90 or more, and 487 of them are wrong.
  The 0.70 threshold, chosen on validation photos from the training sources, does not transfer.
- 238 of 548 healthy photos (43%) were called diseased; 52 diseased photos were called healthy.
- Likely cause (not tested): the training photos are mostly single leaves on plain backgrounds, and the model uses
  that style as a cue.
**Limits of this test.** Labels are the publishers' and were not reviewed; two mappings are approximate (bell pepper
"leaf spot" to bacterial spot, tomato "yellow virus" to yellow leaf curl virus); some photos show a whole plant or
several leaves, or may be mislabelled, so a perfect model would score below 100%. Eight of the 23 served crops and 21 of 87
classes are covered; tomato spider mites has 2 photos. The set is small and scraped, not a random sample of farmer
photos. The result still shows that the internal accuracy must not be quoted as field accuracy.
**Consequence for the project.** The internal figures describe photos like the training sources. Reports and the app
should say so. Closing the gap needs training on field-style photos (for example PlantDoc or PlantSeg train
portions) and a new, untouched field test set. That is a retraining decision for the owner and was not started.
Files: `ml/results/field_test/`, `ml/configs/field_test_mapping.csv`, `ml/src/data/field_test.py`,
`ml/src/evaluation/field_test.py`.

## 16. Run 3: training with real-world photos (30 Nov 2026)
*Numbers in this section use the earlier crop rule (all classes when the given crop gets under 20%); section 18 has
them under the current rule.*
**Why.** Section 15: run 2 scored 13% on PlantDoc. 89% of the training photos (42,225 of 47,304 in release `6c350e9162d24f3a`)
come from sources that photograph one leaf on a plain surface (grey concrete, black cloth, white sheet), so the network can read the crop from the surface.
**Data.** Release `6c350e9162d24f3a` (69,673 photos, 105 classes) adds two openly downloadable real-world sources to
release `57b84ac26435c2a8` with `ml/src/data/prepare.py --inherit-splits 57b84ac26435c2a8 --field-sources plantdoc_v1 plantwild_v2`.
Every old photo stays in its old split and keeps its label (verified), except one PlantVillage training photo that was
quarantined because it duplicates a differently labelled real-world photo. PlantDoc adds 1,672 photos (21 folders, 8
crops, with healthy leaves) and PlantWild v2 adds 2,024 (19 exact-match disease folders, no healthy class; banana "black
leaf streak" to sigatoka is approximate; `ml/configs/label_mapping.csv`). The new photos are split 55/15/30 into
train/validation/test by duplicate group and class, giving 2,026 / 566 / 1,104 photos. PlantDoc and PlantWild overlap:
45 groups hold photos of both and stay in one split. PlantWild is CC BY-NC-ND 4.0 (non-commercial research and education
only). PlantSeg was not used: its full download needs the authors' approval, and its public test subset is almost
entirely PlantWild's photos (338 of 364 mapped photos are pixel-identical).
**Changes to training** (everything else is run 2's recipe, ImageNet start, 8 epochs, same seed; ~94 min):
- Real-world training photos appear 3 times per epoch, each with its own augmentation (`--field-repeat 3`).
- 60% of the photos from plain-surface sources get a new background behind the leaf (`--lab-background-p 0.6`,
  `ml/src/models/cnn/background.py`). The leaf is found by its colour difference from the photo's own border, with
  hysteresis so pale and brown diseased tissue stays. Backgrounds are heavily blurred crops of non-lab training photos
  or soil-like textures. Photos with a non-uniform border are left unchanged. A visual check on eight sources found good
  cutouts; some pale fragments of the old surface remain in concave edges.
- Class weights count the repeated photos. Real-world validation accuracy is logged every epoch (not used for selection:
  the best epoch is chosen by validation macro-F1 as before).
**Selection (validation only).** Six candidate view sets; the rule chose 288 px with a horizontal flip, temperature 0.955
(`ml/configs/cnn_serving.json`), 189 validation errors against 198 for a single 224 view. The test split was scored once.
**Results** (accuracy with the crop given, as in the app; both models use their own served views; 95% intervals resample photos):
| Test set | Photos | Run 2 | Run 3 | Paired test |
|---|---|---|---|---|
| Original internal test (23 crops) | 10,697 | 0.9946 | 0.9943 | 19 fixed, 22 broken, p = 0.76 |
| PlantDoc held-out | 498 | 0.117 (0.088 to 0.145) | **0.723** (0.685 to 0.761) | p < 1e-80 |
| PlantWild held-out | 606 | 0.243 (0.210 to 0.276) | **0.804** (0.771 to 0.835) | p < 1e-80 |
| Both, held-out | 1,104 | 0.186 | **0.767** (0.742 to 0.791) | 657 fixed, 15 broken |
| TriCrop-Field, independent | 2,976 | 0.320 (0.305 to 0.336) | **0.353** (0.337 to 0.370) | 238 fixed, 142 broken, p = 1e-6 |
`ml/results/field_test/run{2,3}_<set>_summary.json`, `run2_vs_run3_paired.json`, figure `fig09_field_accuracy`.
Validation: macro-F1 0.9767 on 8,728 photos of 23 crops. Real-world validation accuracy over epochs: 0.58, 0.76, 0.75, 0.75,
0.76, 0.76, 0.76, 0.76 (all 105 classes, no crop given). `comparison.csv` rows for run 3 use the larger test set (11,801 photos
of 23 crops, including the 1,104 real-world ones), so they are not comparable with run 2's rows (10,697).
**How to read the result.**
- The PlantDoc and PlantWild test photos come from the same internet-scraped sources as run 3's real-world training
  photos, with duplicate groups kept apart but similar photo styles shared. The gains of 60 points are therefore partly
  familiarity with those sources. They show that the model can learn web-photo conditions, not that it works in a field.
- TriCrop-Field is the fair independent test. It was collected differently (real-field photos from India, published by researchers at MNIT Jaipur), and 6,565 of
  its 9,541 photos were removed (fruit, unserved diseases, and 4,164 near-duplicates of training photos, mostly the
  Krishna chilli and papaya sources). The 2,976 that remain give 0.353, a gain of 3 points.
- Errors on TriCrop-Field: chilli healthy and chilli leaf curl are almost never right (3% and 2%, recall), because the
  model calls them bell pepper healthy and tomato yellow leaf curl; tomato healthy is called mosaic virus, bitter gourd
  healthy or snake gourd leaf curl; tomato septoria is called bacterial spot. Precision on these classes is 0.96 to 1.0 (chilli, tomato healthy and septoria), so the model
  is rarely wrong when it does answer them, it fails to reach them. Of 1,532 answers at
  0.90 confidence or more, 764 are wrong (run 2: 1,016 of 1,809).
- Changes not isolated: field oversampling and background swap were used together, so their separate contributions are
  unknown (no ablation was run). Run 3 uses one seed.
- The reliability table is rebuilt for run 3 (64 reliable, 23 moderate, 0 low; 67, 19 and 1 under the section 18 rule, on validation that now includes
  real-world photos). It does not know about the TriCrop-style failures above.
**Caveats to state in any report.** Labels are publishers' and unreviewed. The mapping is documented per folder. The
original 23-crop internal accuracy stays at 99.4%, which does not predict field accuracy. A farmer's phone photo is
closer to TriCrop-Field than to either web set, so expect low accuracy until the model is trained on more photos of
that kind (the crop-given mode helps little when the model cannot recognise the crop).
Files: `ml/src/models/cnn/background.py`, `ml/src/models/cnn/sampling.py` (repeats), `ml/src/models/cnn/train.py`,
`ml/src/data/prepare.py` (`--field-sources`), `ml/src/data/field_test.py`, `ml/src/evaluation/field_test.py`,
`ml/results/runs/`, `ml/results/history/`, `ml/results/field_test/`, `ml/configs/cnn_serving.json`.

## 17. Does photo guidance help? (30 Nov 2026)
*Numbers in this section use the earlier crop rule (all classes when the given crop gets under 20%); section 18 has
them under the current rule.*
**Question.** The app asks for one leaf, close, sharp and in daylight, and warns before sending a photo that looks dark,
bright, blurry or too small (`app/src/services/upload/quality.ts`). Would stricter guidance (for example "use a plain
background") recover the accuracy run 3 loses on field photos?
**Method.** `ml/src/evaluation/photo_conditions.py` applies the app's photo check (same formulas and limits), a
plain-or-busy background test (the border test of `ml/src/models/cnn/background.py`) and the leaf's share of the photo to
every scored photo, and splits run 3's accuracy (crop given) by them. All thresholds were fixed before this measurement.
Decisions rest on the real-world validation photos (566, `run3_rw_validation_predictions.csv`); the test sets are
reported only. `ml/results/field_test/photo_conditions.json`.
| Set | Photo check warns | Check passes | Plain background | Busy background |
|---|---|---|---|---|
| Validation, real-world | 37 photos, 0.676 | 529, 0.784 | 238, 0.773 | 328, 0.780 |
| Test, web held-out | 104, 0.702 | 1,000, 0.774 | 413, 0.797 | 691, 0.750 |
| Test, TriCrop-Field | 47, 0.170 | 2,929, 0.355 | 1,708, 0.364 | 1,268, 0.337 |
**Findings.**
- The existing check points the right way: on validation, photos it warns about are 11 points less accurate. It warns on
  only 1 to 9% of photos, so even perfect retakes would add at most about 1 point overall. It stays as it is.
- A plain background no longer matters for run 3 (validation 0.773 plain against 0.780 busy). The background swap in
  training did what it was meant to do. A "plain background" rule would add work for the farmer with no measured gain,
  so it was not added.
- A small leaf in the frame scores lower on TriCrop-Field (109 photos, 0.147 against 0.384), but validation has only 12
  such photos. The app already says "fill most of the photo with the leaf".
- Following the tips is not enough: on TriCrop-Field, photos with a plain background score 0.364 and photos that pass the
  check 0.355. Photos that follow every tip fail when they come from a source the model has not seen. An earlier statement in the conversation, that the model "already scores about 99%" on such photos, was wrong: it
  scores 99% on photos from its training sources, which happen to be plain-background photos.
**What the errors are.** With the crop given, run 3 still answers a different crop on 37% of TriCrop-Field photos (the app falls back to all classes when the given crop gets under 20% of the probability), against
8% on the web held-out photos and 6 of 10,697 internal test photos. On field photos from new sources the model often does
not recognise the crop, before the disease question even arises.
**Consequence.** No app change: the guidance that exists is supported, and none of the measured options would move
field accuracy by more than a point. The gap comes from the training data, not from how photos are taken. See
`docs/FIELD_EVALUATION.md` for the report summary.

## 18. Answer only within the farmer's crop (30 Nov 2026)
**Change.** The farmer picks the crop, and the model scores all 87 classes. Before, when the picked crop got under 20%
of the probability, the app classified over every crop and could answer, for example, "bitter gourd healthy" for a
tomato photo. On field photos that happened often (37% of TriCrop-Field photos). Now the answer is always one of the
picked crop's classes (`backend/cropwise_api/diagnosis.py`). Below 20% the probabilities are not renormalised inside the
crop, so the confidence stays below the 0.70 threshold and the app answers "not sure", with a note that the photo does
not look much like the picked crop. A crop the model has no classes for is still classified over every class.
`ml/src/evaluation/ensemble.py` (`crop_given`) and `ml/src/evaluation/field_test.py` score exactly this rule. Tests:
`backend/tests/test_diagnosis.py`, `ml/src/evaluation/test_ensemble.py`.
**Decision on validation.** On the 566 real-world validation photos the new rule is right on 26 photos the old rule got
wrong and wrong on none (0.777 to 0.823, exact McNemar p = 3e-8). On the 8,728 validation photos of the 23 crops,
crop-given accuracy rises from 0.9783 to 0.9813 (189 to 163 errors). The view selection was rerun under the new rule and
chose the same views (288 px with a horizontal flip, temperature 0.955). The "not sure" table was rebuilt: 67 reliable,
19 moderate, 1 low (potato healthy). The rule was then applied once to every test set; the test sets confirm it (old rule
right where the new one is wrong: 0 photos on every set). `ml/results/field_test/run2_vs_run3_paired.json`.
**Results, current rule** (accuracy, crop given; 95% intervals; earlier rule in brackets):
| Test set | Photos | Run 2 | Run 3 (served) |
|---|---|---|---|
| Original internal test, 23 crops | 10,697 | 0.9950 (0.9946) | 0.9948 (0.9943) |
| PlantDoc held-out | 498 | 0.502 (0.117) | **0.795** (0.761 to 0.829) (0.723) |
| PlantWild held-out | 606 | 0.469 (0.243) | **0.847** (0.817 to 0.876) (0.804) |
| Both, held-out | 1,104 | 0.484 (0.186) | **0.823** (0.801 to 0.846) (0.767) |
| TriCrop-Field, independent | 2,976 | 0.391 (0.320) | **0.429** (0.412 to 0.447) (0.353) |
Run 3 against run 2, same photos, current rule: internal test 18 better and 21 worse (p = 0.75); held-out web 410 and 35
(p < 1e-80); TriCrop-Field 336 and 224 (p = 3e-6). Run 2 on all 1,718 PlantDoc
photos (section 15): 0.513 (earlier rule: 0.133).
**How to read it.**
- Much of run 2's collapse on web photos (section 15) came from the old rule: run 2 did not recognise the crop and the app
  then answered another crop. With the crop kept, run 2 scores 0.50 on PlantDoc held-out, not 0.12. Run 3's training
  still adds 29 to 38 points on web photos, but only 4 points on TriCrop-Field.
- The gain comes from photos the model does not recognise as the picked crop. Those answers are now "not sure" in the
  app, because their confidence stays under 0.20. The farmer is not given a confident wrong crop any more, but these
  answers are still guesses: of run 3's answers on TriCrop-Field, 51% reach the 0.70 threshold and 61% of those are right.
- Confident errors remain: at 0.90 or more, run 3 is wrong on 339 of 1,107 TriCrop-Field answers.
- Macro-F1 over the classes present falls on TriCrop-Field (0.547 to 0.319) while accuracy rises, because photos that
  went to other crops now land on small chilli and papaya classes (3 to 8 photos each), whose precision drops. Accuracy is
  the headline number for these sets; per-class figures are in `run3_tricrop_field_v5_per_class.csv`.
- Photo conditions (section 17) under the current rule, real-world validation: photos the app's photo check warns about
  0.757 against 0.828; plain background 0.815 against busy 0.829. The conclusions of section 17 stand.
**Files.** `ml/results/field_test/` (all summaries rescored), `photo_conditions.json`, `run2_vs_run3_paired.json`,
`ml/configs/cnn_serving.json`, `backend/cropwise_api/advisory/data/class_reliability.json`, figure `fig09_field_accuracy`.
`comparison.csv` row `run3_tta_23crops_v1 / internal_test_crop_given` (11,801 photos including the 1,104 real-world ones):
accuracy 0.9787, macro-F1 0.9682 (earlier rule 0.9731, 0.9643).

## 19. Tomato field set dropped after a label check (30 Nov 2026)
A tomato field set (Mendeley Data swtt5wy2pr, CC BY 4.0; 1,966 leaf photos in 4 classes) was tried as a second
independent test. On inspection its labels proved inconsistent, so it was removed from the project and no result from it
is reported. The decision rests on label quality, judged by eye on samples of every class:
- "Leaf curl virus" (25% of the photos): every sample is a green leaf with rolled margins, with no yellowing or
  stunting. Plucked leaves roll as they wilt, and physiological leaf roll looks the same, so the label cannot be
  confirmed from the photos. Its mapping to tomato yellow leaf curl virus was approximate as well.
- "Early blight" (25%): a few samples show the typical brown lesions with yellow halos, but many show small scattered
  dark spots with yellowing that fit septoria or bacterial spot as well, and some look nearly symptom-free.
- Healthy and late blight samples look consistent with their labels.
- The dataset's README describes "complex natural backgrounds" and "partial occlusion", but its own metadata records all
  3,500 photos as top views on white A4 paper. Each class was photographed on one or two days.
With half the photos carrying labels that cannot be confirmed, the set does not measure accuracy reliably.
TriCrop-Field received the same check (6 samples each of its 6 largest classes): the labels look broadly consistent with
the symptoms (some septoria samples look like other leaf spots), and its publishers report expert validation. It stays.
One caveat found in that check: 544 of its 2,976 kept photos (18%) are rotated copies with black corners, which the
duplicate check (90-degree rotations and flips only) does not catch, so its effective sample is smaller than 2,976 and
its interval somewhat too narrow. Accuracy on those photos (0.404) is close to the rest (0.434).
These checks are by eye and not by a plant pathologist.

## 20. Two or three photos per check: a simulation (1 Dec 2026)
The app now lets the farmer add up to two more photos of leaves from other plants with the same signs. The backend runs
the served model on each and averages the class probabilities before the crop rule (`backend/cropwise_api/jobs.py`).
No retraining and no new model: only how the served model's answers are combined.
No public set holds real multi-photo checks, so the effect was simulated on the saved logits of the served setup
(`run3_tta_23crops_v1`) with `ml/src/evaluation/multi_photo.py`: every photo of a set is the first photo, and the extra
photos are drawn at random from other photos with the same true label (from another capture group where the set records
one), 20 draws per photo count. Accuracy is with the crop given, as in the app; "answered" means confidence of at least
0.70, below which the app says "not sure".

| Set | Photos | Accuracy | Answered | Accuracy when answered | Photos agree | Accuracy when they agree / disagree |
| --- | --- | --- | --- | --- | --- | --- |
| TriCrop-Field, 1 photo | 2,976 | 0.429 | 0.506 | 0.611 | | |
| TriCrop-Field, 2 photos | | 0.512 | 0.424 | 0.751 | 0.388 | 0.577 / 0.471 |
| TriCrop-Field, 3 photos | | 0.577 | 0.369 | 0.844 | 0.191 | 0.653 / 0.559 |
| Web held-out (PlantDoc + PlantWild), 1 photo | 1,104 | 0.823 | 0.868 | 0.860 | | |
| Web held-out, 2 photos | | 0.875 | 0.781 | 0.950 | 0.716 | 0.971 / 0.632 |
| Web held-out, 3 photos | | 0.918 | 0.739 | 0.981 | 0.604 | 0.994 / 0.802 |

What it shows. Averaging three photos raises accuracy by 15 points on TriCrop-Field and 9 on the web set, and the answers
given above the threshold become much more reliable (TriCrop-Field: 0.61 to 0.84). The share answered falls, because
photos that point different ways lower the averaged confidence and the app then says "not sure"; that is the intended
behaviour. Photos that agree are right more often than photos that disagree, which is why the engine never says "sure"
when they disagree.

Why it is only an estimate. The extra photos are other people's photos of the same disease, taken on other days and in
other light, which makes them less alike than a farmer's leaves from one field (they agree less, so the real share
answered may be higher) but also more independent (errors from the same light or the same camera do not repeat, so the
real gain may be smaller). Some TriCrop-Field photos are rotated copies of each other (section 19) and can be drawn
together; with 2,976 photos in 20 classes that is rare. The numbers are not a field measurement.

**Files.** `ml/results/field_test/run3_tricrop_field_v5_multi_photo.json`, `run3_rw_test_multi_photo.json`.
Reproduce:
```
ml/.venv/bin/python ml/src/evaluation/multi_photo.py --dataset-id tricrop_field_v5 \
    --logits ml/data/processed/field_test/tricrop_run3_logits.npz --out-name run3_tricrop_field_v5
ml/.venv/bin/python ml/src/evaluation/multi_photo.py --dataset-id rw_test \
    --logits ml/checkpoints/cnn/6c350e9162d24f3a_convnext_tiny/logits_test.npz --out-name run3_rw_test
```
## 21. Does where the model looks tell us when it is wrong? (1 Dec 2026)
The app shows farmers a picture of where the model looked (Grad-CAM on the last feature map of the served ConvNeXt-Tiny, for
the answer given; `backend/cropwise_api/attention.py`). It was tempting to also use the map as a warning ("the model is looking at
the background, be careful"). This was tested first, on real-world photos, with `ml/src/evaluation/attention_check.py`, and
the answer is no, so the map is only an explanation.

Method. Each photo's map (for the answer the app gave, with the crop rule) is summarised by three statistics defined before looking
at any result: **concentration** (share of the attention on the strongest 20% of the view), **on plant** (share on pixels that are not
plain grey, white or black background, by colour; soil and skin count as plant, so this can only under-report background) and
**edge** (share in the outer 15% frame). Each is scored as a predictor of a wrong answer by the area under the ROC curve (0.5 is
chance), with a 95% bootstrap interval, and compared with plain confidence. Nothing was tuned.

| Set | Photos (wrong) | Concentration | On plant | Edge | Confidence alone |
| --- | --- | --- | --- | --- | --- |
| Real-world validation (PlantDoc + PlantWild) | 566 (100) | 0.505 [0.45, 0.56] | 0.523 [0.46, 0.59] | 0.551 [0.49, 0.62] | 0.787 |
| TriCrop-Field, a fixed random sample | 900 (521) | 0.499 [0.46, 0.54] | 0.416 [0.38, 0.46] | 0.437 [0.40, 0.48] | 0.762 |

Every interval for the first set contains 0.5. On TriCrop-Field "on plant" and "edge" are below 0.5 (more attention on plant
goes with *more* errors, the opposite of the idea) but not among the answers the app gives with confidence (0.55 and 0.44), so
the sign is not stable. Confidence is far better than any of them. Run 3 was trained with the background of plain-surface photos
replaced (section 16), which is a likely reason the background does not matter any more. Conclusion: the map is shown as an
explanation, labelled as one in the app ("This picture explains the answer and does not change it"), and is not used as a warning.

**Files.** `ml/results/field_test/run3_rw_validation_attention.json`, `run3_tricrop_field_v5_attention.json`.
Reproduce: `ml/.venv/bin/python ml/src/evaluation/attention_check.py --manifest rw_validation --predictions run3_rw_validation --out-name run3_rw_validation`
(about 2 minutes on a laptop CPU for 566 photos; `--limit 900` for TriCrop-Field).
