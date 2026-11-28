# Assisted review of the flagged images

`ml/review_labels.py` prepares suggestions and opens the existing local review tool. It scores train or validation
photos with a saved CNN/ViT checkpoint, selects confident disagreements (or your existing image list), orders them
by score and shows source-labeled training examples for the current and suggested labels. A reviewer makes the
final decision. Model disagreement is not proof of a bad label; the script never auto-relabels or deletes images.

## Run on the training laptop

The checkpoint, prepared dataset and images must be on this computer; they are not included in Git. Use the
environment already used for CNN training. From the repo root:

```bash
git switch backend
git pull --ff-only origin backend
ml/.venv/bin/python ml/review_labels.py \
  --run-dir ml/checkpoints/cnn/d053c9012200c857_convnext_tiny
```

Open **http://127.0.0.1:8765** in the laptop's browser. The terminal prints the exact queue and decisions paths.
The script reuses `scored_validation.csv` if present; otherwise it scores validation with the checkpoint first.
Use `--rescore` after deliberately replacing a checkpoint. Training examples are only visual comparisons with
publisher labels, not independently verified diagnoses. The model prediction and alternative-label examples stay
hidden until **Show model prediction** is checked, to reduce anchoring on the model's answer.

If the 106 images are already in a CSV, review exactly that list:

```bash
ml/.venv/bin/python ml/review_labels.py \
  --run-dir ml/checkpoints/cnn/d053c9012200c857_convnext_tiny \
  --csv /path/to/106-images.csv
```

The CSV needs an `image_id` column matching this release's validation IDs. Existing
`high_confidence_errors_validation.csv` and `misclassified_validation.csv` work directly. For a training-image
list, add `--split train`; test images are refused. The existing list includes every requested image, even if its
score is low; without a list, `--min-score 0.85` selects confident disagreements automatically. The script does
not assume that the number of images is exactly 106.

For a standalone dataset bundle or a moved dataset, add `--dataset-dir /path/to/extracted/bundle`. On Windows,
use `ml\.venv\Scripts\python.exe` instead of `ml/.venv/bin/python`. Reduce `--batch-size` if GPU memory is limited;
workers default to 0 for compatibility. `--prepare-only` writes the queue without starting the local server.

## Faster decisions

- Review each source label and its image, then optionally reveal the model suggestion and training examples.
- Outside text fields, **1** selects keep, **2** selects the suggested label for correction, **3** uncertain,
  **4** expert review and **5** exclusion. **Ctrl+Enter** saves and advances. Corrections/exclusions require notes.
- The proposed label can be changed to any class in the release. If the model is wrong, choose keep; if symptoms
  are ambiguous, choose uncertain or expert review.
- Each click saves immediately; restarting resumes saved decisions. Changing the score filter regenerates only
  the queue, preserving decisions. Keep/expert/uncertain decisions do not change data.

Optional comparison with a second trained run:

```bash
ml/.venv/bin/python ml/review_labels.py \
  --run-dir ml/checkpoints/cnn/d053c9012200c857_convnext_tiny \
  --compare-run-dir ml/checkpoints/cnn/d053c9012200c857
```

The second run must already contain `scored_validation.csv` for the same release, class map and image IDs.
It can also be a trained ViT run. Both agreeing at the selected score threshold is shown as supporting evidence;
it does not automatically approve a new label. Related models may share the same mistakes.

## Apply reviewed corrections

For the default validation queue, saved decisions are in
`ml/checkpoints/cnn/d053c9012200c857_convnext_tiny/assisted_review_validation/decisions.csv`.
After checking the proposals:

```bash
ml/.venv/bin/python ml/src/data/apply_review.py \
  --decisions ml/checkpoints/cnn/d053c9012200c857_convnext_tiny/assisted_review_validation/decisions.csv \
  --release d053c9012200c857

ml/.venv/bin/python ml/src/data/prepare.py --inherit-splits d053c9012200c857
ml/.venv/bin/python ml/src/data/validate.py
```

For a standalone bundle, give `apply_review.py --dataset-dir /path/to/bundle` instead of `--release`. The tool
maps bundle image paths back to their source paths before writing `ml/configs/image_overrides.csv`. Rebuilding
still needs the original source data and preparation configuration on the training machine.

The apply step checks image IDs, original labels and paths, records reviewer/notes, and refuses held-out test
images. It writes overrides atomically, not the images themselves. The rebuild creates a new dataset release
and preserves split assignments. Retrain both models on the same new release for a comparable experiment;
corrected labels may help, but an accuracy gain is not guaranteed. See [the retraining checklist](../ml/RETRAIN.md).
