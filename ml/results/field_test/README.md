# External field test: PlantDoc (`plantdoc_v1`)

Real-world photos from outside the training data, scored once with the served setup (`run2_tta_23crops_v1`).
Nothing here was trained on or tuned on. Full discussion: section 15 of `../CNN_TRAINING_LOG.md`.

| File | Content |
|---|---|
| `plantdoc_v1_summary.json` | Every headline number, per-crop accuracy, notes |
| `plantdoc_v1_per_class.csv` | Support, correct, recall, precision, F1 for the 21 classes present |
| `plantdoc_v1_predictions.csv` | One row per photo: true, predicted, score, correct, answered at 0.70 |

Source: PlantDoc, Singh, Jain, Jain, Kayal, Kumawat and Batra, "PlantDoc: A Dataset for Visual Plant Disease
Detection", CoDS-COMAD 2020, https://doi.org/10.1145/3371158.3371196, licence CC BY 4.0
(https://github.com/pratikkayal/PlantDoc-Dataset). Images are internet-scraped by the PlantDoc authors; the
original photographers are not individually credited there. The images themselves are not copied into this
repository (`ml/data/raw/` is git-ignored).

Reproduce:
```
git clone --depth 1 https://github.com/pratikkayal/PlantDoc-Dataset.git ml/data/raw/plantdoc_v1
ml/.venv/bin/python ml/src/data/field_test.py --dataset-id plantdoc_v1 --root data/raw/plantdoc_v1 --license CC-BY-4.0
ml/.venv/bin/python ml/src/evaluation/logits.py --runs d053c9012200c857_convnext_tiny --split test \
    --manifest ml/data/processed/field_test/plantdoc_v1.csv --out ml/data/processed/field_test/plantdoc_v1_logits.npz \
    --sizes 224 --flips none h v
ml/.venv/bin/python ml/src/evaluation/field_test.py --dataset-id plantdoc_v1
```
