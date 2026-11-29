# Report figures

Drawn by `ml/src/evaluation/figures.py` from the saved results, with no training and no randomness. Redraw with
`ml/.venv/bin/python ml/src/evaluation/figures.py` (needs matplotlib, see `ml/requirements-train.txt`). Each figure
is saved as PNG (200 dpi) and PDF (vector, for a paper). Colours are colour-blind safe; crops the app does not
offer (lemon, malabar spinach) are red wherever they appear. All numbers come from files in `ml/results/` and can be
traced there; the same values are tabulated in `CNN_TRAINING_LOG.md`.

| Figure | What it shows | Source files | Read it like this |
|---|---|---|---|
| `fig01_training_curves` | Validation macro-F1 and accuracy per epoch, the learning-rate schedules, and the loss, for run 1 and run 2 | `history/cnn_<run>_history.csv` | After 2 epochs run 2 is within 0.001 of run 1's best validation macro-F1 (0.9278 against 0.9290). ★ marks the epoch whose checkpoint was kept. Loss is not comparable between runs: run 2 trains with mixed images and smoothed targets. |
| `fig02_setups_test` | Test accuracy, macro-F1 (each with a 95% bootstrap interval) and error count of run 1, run 2, run 2 + flip averaging and the run 1 + run 2 average | `comparisons/*_internal_test.json` | Only run 1 → run 2 is a significant gain in the paired test. The later gains are small and not significant. The served 23-crop setup is on a different, smaller test set and is only noted below the plot. |
| `fig03_calibration` | Reliability diagram, accuracy against coverage with the app's 0.70 and 0.85 thresholds, and the confidence histogram of correct and wrong answers | `metadata/cnn_<run>_calibration_validation.json`, `ml/checkpoints/cnn/<run>/scored_validation.csv` (not in Git) | Points near the diagonal mean the confidence can be trusted. The confidence threshold alone catches few errors: of the 60 wrong validation answers of the served setup, 28 have confidence of 0.95 or more and only 15 fall below 0.70. The per-class "not sure" table (`ml/results/metadata/cnn_<run>_class_reliability.json`) covers the rest. The 23-crop curve uses the corrected validation labels. Bins with fewer than 20 photos are left out. |
| `fig04_weakest_classes` | The 35 lowest-scoring classes of run 2 on test, with run 1's score for each | `per_class_metrics.csv` | Most weak classes belong to lemon and malabar spinach (red), plus a few small yardlong bean and papaya classes. Several of these classes have only 5 to 20 test photos, which makes single points noisy. |
| `fig05_per_crop` | Test accuracy per crop for run 1, run 2 and run 2 + flip averaging | `comparisons/*_internal_test.json` | 22 of the 25 crops score 0.95 or higher with run 2; lemon, malabar spinach and yardlong bean (only 37 test photos) are the exceptions. |
| `fig06_errors` | The 15 most frequent confusions, and how many errors of each setup stay inside the right crop | `confusion/cnn_run2_tta_v1_internal_test.csv`, `comparisons/*.json` | Almost every error (92 to 97%) names the right crop and the wrong problem. |
| `fig07a_confusion_25_crops` | Full class-by-class confusion of run 2 + flip averaging, 105 classes grouped by crop (off-diagonal counts only) | `confusion/cnn_run2_tta_v1_internal_test.csv` | Errors cluster in blocks on the diagonal, which means confusions between problems of the same crop. The two large blocks are lemon and malabar spinach. |
| `fig07b_confusion_23_crops` | The same for the 23 served crops, answered within the crop the farmer names (87 classes) | `confusion/cnn_run2_tta_23crops_v1_internal_test_crop_given.csv` | The block structure is nearly gone: at most 8 photos in any cell. |
| `fig08_data` | Training photos per class (17 to 3,617) and photos per source dataset | `ml/data/processed/releases/d053c9012200c857/class_counts.csv`, `summary.json` | PlantVillage is 55% of the photos and the long tail of small classes explains much of the weak-class behaviour. Needs the local data release, so it is skipped on a fresh clone. |

**Scopes.** Figures 2, 4, 5, 6 and 7a use all 25 crops of the dataset. Figures 3 and 7b include the served 23-crop
setup. When a caption quotes the 23-crop numbers, the test set is different (10,697 photos, 87 classes) and the
figures are not directly comparable with the 25-crop ones.

**Limits.** Every number is an internal source-split result, one seed per run. The intervals cover the choice of test
photos, not training randomness. See section 11 of `CNN_TRAINING_LOG.md`.
| `fig09_field_accuracy` | Accuracy of run 2 and run 3 (both with their served views, crop given) on the original internal test, the held-out PlantDoc and PlantWild photos, and two independent field sets (TriCrop-Field, tomato field set), with 95% intervals | `ml/results/field_test/run{2,3}_*_summary.json` | Scored with the current crop rule (log section 18). Run 3 gains 29 to 38 points on web photos from the sources it trained on, 4 points on TriCrop-Field and 22 points on the tomato field set, which is still only 34%. Internal accuracy is unchanged. |
