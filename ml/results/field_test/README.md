# External and real-world tests

Real-world photos scored with the frozen served setups, never tuned on. Every file uses the current crop rule: the
answer is always one of the picked crop's classes (log section 18). Discussion: sections 15 and 16 of
`../CNN_TRAINING_LOG.md`; figure `../figures/fig09_field_accuracy`.

| Files | What they are |
|---|---|
| `plantdoc_v1_*` | Run 2 on all 1,718 PlantDoc photos of served classes, before any real-world training (accuracy 0.513 with the current crop rule; 0.133 with the earlier one, log section 15). PlantDoc photos later became training data in release `6c350e9162d24f3a`, so this set is history, not a clean test of run 3. |
| `run{2,3}_internal_old_test_*` | The original internal test photos of the 23 served crops (10,697), scored by run 2 and run 3 with each one's served setup. |
| `run{2,3}_rw_test*` | The held-out 30% of PlantDoc and PlantWild photos (1,104; `_plantdoc` 498, `_plantwild` 606). Run 3 trained on the other 70% of those sources, so this measures web photos like its training photos. |
| `run{2,3}_tricrop_field_v5_*` | TriCrop-Field, 2,976 photos after removing fruit, unserved diseases and near-duplicates of training photos. Never used for training or tuning: the independent test. |
| `run3_rw_validation_*` | Run 3 on the 566 real-world validation photos (validation split, used for decisions such as section 17's). |
| `photo_conditions.json` | Run 3's accuracy split by the app's photo check, plain or busy background, and leaf size (log section 17). |
| `run3_*_attention.json` | Does where the model looks predict a wrong answer? AUC of three Grad-CAM statistics against confidence, on two real-world sets: no better than chance (log section 21, `ml/src/evaluation/attention_check.py`). |
| `run3_*_multi_photo.json` | Two or three photos per check, simulated by averaging the served probabilities over photos with the same label (log section 20, `ml/src/evaluation/multi_photo.py`). |
| `run2_vs_run3_paired.json` | Paired exact McNemar tests on each set: run 2 against run 3, and run 3 with the earlier crop rule against the current one. |
| `*_summary.json`, `*_per_class.csv`, `*_predictions.csv` | Headline numbers and per-crop accuracy, per-class recall/precision/F1, and one row per photo. |

Sources and licences. PlantDoc: Singh, Jain, Jain, Kayal, Kumawat, Batra, CoDS-COMAD 2020,
https://doi.org/10.1145/3371158.3371196, CC BY 4.0. PlantWild v2: Wei et al., "Benchmarking In-the-Wild Multimodal Plant
Disease Recognition and A Versatile Baseline", arXiv:2408.03120, CC BY-NC-ND 4.0 (non-commercial research and
education only). TriCrop-Field: Jain, Jain and Nain (MNIT Jaipur), Mendeley Data, https://doi.org/10.17632/m4m6j2tjfj.5,
CC BY 4.0. Images are not copied into this repository (`ml/data/raw/` is git-ignored).

Reproduce a field test (TriCrop-Field as the example; its mapping is in `ml/configs/field_test_mapping.csv`):
```
ml/.venv/bin/python ml/src/data/field_test.py --dataset-id tricrop_field_v5 --root data/raw/tricrop_field_v5 --license "CC BY 4.0"
ml/.venv/bin/python ml/src/evaluation/logits.py --runs 6c350e9162d24f3a_convnext_tiny --split test \
    --manifest ml/data/processed/field_test/tricrop_field_v5.csv --out ml/data/processed/field_test/tricrop_run3_logits.npz --sizes 288 --flips none h
ml/.venv/bin/python ml/src/evaluation/field_test.py --dataset-id tricrop_field_v5 --config ml/configs/cnn_serving.json \
    --logits ml/data/processed/field_test/tricrop_run3_logits.npz --out-name run3_tricrop_field_v5
```
`field_test.py` (data) removes photos that duplicate the training release, so run it again after every new release.
