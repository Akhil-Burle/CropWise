# Retraining checklist (CNN)
The served model is run 3 (`run3_tta_23crops_v1`): ConvNeXt-Tiny trained with real-world photos (sections 15 and 16 of
`ml/results/CNN_TRAINING_LOG.md`). Run 2 (`run2_tta_23crops_v1`, lab-style photos only) is kept and reproducible. Use this checklist only for a future retrain, or as the template for the ViT.

Run from the repository root. `train.py` defaults are the final recipe, so one short command trains the model, and
`evaluate_run.py` measures and publishes it. Steps 1 and 2 are optional and need a person.
## 1. Optional: review the labels (the one step that can still move the weak classes)
The weakest classes (lemon, malabar spinach, papaya ringspot) are limited by noisy labels and few photos, which no
training setting fixes. The 105-photo validation list (`ml/results/label_review/validation_candidates_ensemble_v1.csv`)
has been reviewed (31 corrected, release `57b84ac26435c2a8`). Older lists from the first run
(`ml/checkpoints/cnn/d053c9012200c857/`):
- `high_confidence_errors_validation.csv`: 98 validation images the model got wrong at 85%+ confidence.
- `high_confidence_errors_train.csv`: 77 training images the model fits almost everywhere else but still calls another
  class at 90%+ (mostly papaya ringspot and malabar spinach). Rebuild it with
  `ml/.venv/bin/python ml/src/data/confident_errors.py --run-dir ml/checkpoints/cnn/d053c9012200c857 --split train --min-score 0.9`
  (needs `scored_train.csv` from `score.py --split train`).

Open a list with `ml/.venv/bin/python ml/src/data/review_images.py --csv <list>`, choose keep / uncertain / needs expert /
relabel / exclude for each image, then `ml/.venv/bin/python ml/src/data/apply_review.py --decisions <manual_review_decisions.csv>`.
Only relabel and exclude decisions change anything, and test images are refused. See `docs/CLASS_REVIEW.md`.
## 2. Rebuild the release (only if you reviewed labels)
`ml/.venv/bin/python ml/src/data/prepare.py --inherit-splits d053c9012200c857` keeps every image in the split it had, so the
new model is tested on the same photos as the first one. Then run `ml/.venv/bin/python ml/src/data/validate.py` and
`ml/.venv/bin/python -m unittest discover -s ml/src/data -p 'test_*.py'`. `prepare.py` prints the new release id and writes it
to `data/processed/latest.json`. Use that id as `<id>` below. The latest release is `57b84ac26435c2a8` (the reviewed
validation labels; training labels and all splits are the same as `d053c9012200c857`).
## 3. Train
Run 3 (the served model) was trained with the real-world options below. Add them to the command to reproduce it:
```
ml/.venv/bin/python ml/src/models/cnn/train.py --release 6c350e9162d24f3a --dataset-dir ml/data/processed/releases/6c350e9162d24f3a \
  --field-sources plantdoc_v1 plantwild_v2 --field-repeat 3 --lab-background-p 0.6 \
  --lab-sources plantvillage vegetables_bd_v3 vegetables_seven_v1 gourds_okra_v2 guava_v1 watermelon_v1 lemon_v6 malabar_spinach
```
Without those options the command trains the run 2 recipe. Real-world sets are scored with `ml/src/data/field_test.py` and
`ml/src/evaluation/field_test.py`; never train on a set you intend to report as a field test.
```
ml/.venv/bin/python ml/src/models/cnn/train.py --release <id> --dataset-dir ml/data/processed/releases/<id>
```
The output goes to `ml/checkpoints/cnn/<id>_convnext_tiny/`. The command refuses to start if that folder already holds a
run, so nothing is overwritten. If it is interrupted, rerun the same command with `--resume` (it continues from the last
finished epoch, from `last.pt`).

**What the defaults are** (each is recorded in `run.json`):
| Setting | Default | Why |
|---|---|---|
| `--arch` | `convnext_tiny`, 224 px | Same-recipe 3-epoch trial, validation macro-F1: 0.9285 against 0.917 for `efficientnet_b0`. |
| `--epochs` | 8, cosine schedule | One warm-up epoch, then a smooth decay to the end. The run never stops early, so the decay always completes. |
| `--learning-rate` / `--head-lr-mult` | 1e-4 / 10 | The new output layer learns 10 times faster than the pretrained body. |
| `--weight-decay` | 0.05 | No decay on biases, norm scales and ConvNeXt layer scales. |
| `--augment strong` | on | Vertical flips, wider crops and rotation, perspective, light blur, small colour jitter, random erasing. No hue or tone-curve operations, because yellowing and spot colour separate several lemon and malabar spinach classes. |
| `--mix-prob` | 0.25 | A quarter of the batches use CutMix. |
| `--class-weights sqrt_inverse` | on | Small classes count more in the loss. |
| `--label-smoothing` | 0.1 | Softer targets. |
| `--ema` | 0.999 | Validation and the saved checkpoint use a moving average of the weights. |
| `--batch-size` | 32 | Batch 64 was only 6% faster on this GPU. |
| `--amp`, `--channels-last`, `--num-workers` | automatic | bf16 on Intel XPU, `channels_last` on GPUs, up to 8 loader processes. |

**Temperature.** Label smoothing and CutMix make the top score flatter than the accuracy deserves, and the app judges
answers by fixed score thresholds (0.70 "ask an expert", 0.85 "sure"). On a 3-epoch trial checkpoint only 48% of
validation images reached 0.85, against about 94% for the first run. At the end of training, `train.py` fits one number
T on the validation split (`TEMPERATURE` line in the log, `temperature` in `run.json`) and stores it in `best.pt`.
Scoring, `predict.py` and the backend divide the logits by T. On the same trial checkpoint (checked on a 2,000-image validation sample) T = 0.64 gave back 94.7% of
images above 0.85, 98.6% of them correct. It never changes which class is predicted.

**Time and accuracy.** On this machine (Intel Arc, batch 32) an epoch takes about 10 minutes, so 8 epochs is about 80
minutes (the first run took 71). Measured on the full train split with the same recipe: 3 epochs of `convnext_tiny`
reached 0.9285 validation macro-F1, matching the first run's 0.930 after 13 epochs. The 8-epoch run (run 2) reached
0.9307 at epoch 6 and took 99 minutes, including a 20-minute slowdown from another job sharing the GPU (log, section 4).
Judge any run on validation macro-F1, not on the test split.

**If you want it faster**, at some cost in accuracy:
- `--max-per-class 400` shows at most 400 random images per class each epoch (redrawn every epoch, so every image is
  still used). Epochs take about 37% less time. In trials, 5 capped epochs (about 31 min) and 3 full epochs (about 30 min) reached the
  same validation macro-F1 (0.9284 against 0.9285), so it saves time per epoch but not per unit of accuracy.
- `--arch efficientnet_b0` takes about 5.6 minutes per epoch against about 10 for `convnext_tiny`, and scored lower in the
  same-epoch trial (0.917 against 0.9285). `efficientnet_b2` and `efficientnet_v2_s` are available but were not trialled.
- `torch.compile` does not work on the Intel GPU here (no Triton backend), so there is no flag for it.
## 3b. Optional: find wrong training labels first (5 short trainings, about 2 hours)
`ml/.venv/bin/python ml/src/data/oof.py prepare`, then `oof.py train --run`, then `oof.py collect`. Each training
photo is scored by a small model that never saw it, and photos confidently seen as another class are listed in
`ml/results/label_review/train_candidates_oof_<release>.csv` for `review_images.py`. The validation list
(`validation_candidates_ensemble_v1.csv`, 105 photos) needs no training. Review both, apply with `apply_review.py`,
rebuild the release (step 2), then train (step 3).

## 4. Score, calibrate and publish
```
ml/.venv/bin/python ml/evaluate_run.py --run-dir ml/checkpoints/cnn/<id>_convnext_tiny
```
This runs, in order: `score.py` on validation and test, `calibrate.py` (thresholds from validation only),
`reliability.py --backend --decisions` (installs the class table the API reads and rewrites `ml/configs/class_decisions.csv`),
and `export.py` (fills `ml/results/`, rejecting scores below the threshold chosen on validation). Add `--no-backend`
for a variant you will not serve. The individual commands are listed in `ml/src/evaluation/README.md`.
Until the class table is installed for the new run, the API ignores the old table and judges the new model by confidence only.
## 5. Choose test-time views, serve and check
`ml/.venv/bin/python ml/tune_serving.py --run <id>_convnext_tiny --name <short name, e.g. run3_tta_v1>` (lemon and
malabar spinach stay excluded unless you pass `--exclude-crops` with nothing after it) chooses the
test-time views (flips, sizes) on validation, scores test once, installs the "not sure" table and writes
`ml/configs/cnn_serving.json`, which the API serves. Add `--with d053c9012200c857_convnext_tiny` to also measure a
two-model average. No training is involved. The API serves `ml/configs/cnn_serving.json` (currently `run3_tta_23crops_v1`:
run 3 with a horizontal flip at 288 px, 23 crops; the run 2 setup is `ml/configs/cnn_serving_run2_tta_23crops_v1.json`). `DEFAULT_RUN_ID` in `backend/cropwise_api/ml/cnn.py` is used only when that file is
missing. Try a new run first with
`CROPWISE_LEAF_CHECKPOINT=ml/checkpoints/cnn/<id>_convnext_tiny/best.pt backend/start.sh`. Change `DEFAULT_RUN_ID`
(and the `predict.py` default) only once its `evaluate_run.py` table is installed, because a table applies only to its own run. Then
`cd backend && ../.venv/bin/python -m pytest tests`. If the class list changed (a class fell below 30 images), the
knowledge-base coverage test names the classes that need an entry.
## 6. Compare
`ml/results/comparison.csv` keeps every run on the same test set. For a paired test of two runs, run
`python3 ml/src/evaluation/compare_runs.py --a <old run> --b <new run>` (and again with `--split validation`), then add
the run to `ml/results/CNN_TRAINING_LOG.md`. Recorded so far: run 1 (EfficientNet-B0) accuracy 0.9696, macro-F1 0.9090;
run 2 (ConvNeXt-Tiny) accuracy 0.9756, macro-F1 0.9281.
