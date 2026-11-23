# Retraining checklist (CNN)

Run from the repository root. Nothing below has been run for a new model yet.

1. **Optional label review** (see `docs/CLASS_REVIEW.md`): `review_images.py` on `high_confidence_errors_validation.csv`,
   then `apply_review.py`.
2. **Build the release with the same test set as before:**
   `ml/.venv/bin/python ml/src/data/prepare.py --inherit-splits d053c9012200c857`
   Then `ml/.venv/bin/python ml/src/data/validate.py` and
   `ml/.venv/bin/python -m unittest discover -s ml/src/data -p 'test_*.py'`.
   `prepare.py` prints the new release id and writes it to `data/processed/latest.json`. Put it back to the id you want
   to review against if you run the review tools afterwards. With an empty `image_overrides.csv` the new release has the
   same content as the old one under a new id.
3. **Train.** The first run used batch size 64, XPU, 13 epochs completed (see its `run.json`). A variant:
   `ml/.venv/bin/python ml/src/models/cnn/train.py --release <new id> --dataset-dir ml/data/processed/releases/<new id> --device xpu --amp bf16 --batch-size 64 --epochs 20 --class-weights sqrt_inverse`
   `--label-smoothing 0.1` and `--image-size 288` are the other options. Give each variant its own `--output-dir`, so no
   checkpoint is overwritten.
4. **Score and measure** (`<run>` is the checkpoint folder):
   ```
   ml/.venv/bin/python ml/src/models/cnn/score.py --run-dir <run> --split validation
   ml/.venv/bin/python ml/src/models/cnn/score.py --run-dir <run> --split test
   python3 ml/src/evaluation/calibrate.py --run-dir <run>
   python3 ml/src/evaluation/reliability.py --run-dir <run> --backend --decisions
   python3 ml/src/evaluation/export.py --model cnn --run-dir <run> --split test --dataset-id internal_test --reject-below <threshold from calibrate.py>
   ```
   `reliability.py --backend` installs the class table the API uses. Leave `--backend` out for a variant you will not serve.
   `--decisions` rewrites `ml/configs/class_decisions.csv`.
5. **Serve it:** `CROPWISE_LEAF_CHECKPOINT=<run>/best.pt backend/start.sh`. Until step 4 has installed a table for the new
   run, the API ignores the old table and judges the new model by confidence only.
6. **Check:** `cd backend && ../.venv/bin/python -m pytest tests`. If the class list changed (a class fell below 30
   images), the knowledge-base coverage test names the classes that need an entry.
7. **Compare** with the first run on the same test set: `ml/results/comparison.csv` keeps both. Judge variants on
   validation first.
