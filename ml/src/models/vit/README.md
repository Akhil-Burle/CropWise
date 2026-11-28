# ViT-B/16 training and handoff

The scripts are implemented; **no CropWise ViT has been trained yet**. Train this as a separate model alongside
the CNN, using the same release `d053c9012200c857`, 105 class IDs and train/validation/test manifests. This is
a ViT comparison experiment, not a CNN/ViT ensemble. The website continues to use the trained CNN by default.

## Pull and train

Run from the repository root, using Python 3.11 or newer:

```bash
git switch backend
git pull --ff-only origin backend
python ml/run_vit.py
```

The runner creates/reuses `ml/.venv`, installs the same dependencies as the CNN and prepares/reuses the pinned
dataset. A fresh setup downloads about 8.5 GB and needs roughly 35–40 GB of disk space for data, plus room for
PyTorch, weights and checkpoints. The pretrained ViT download is about 330 MB. If the CNN dataset is already
prepared on this machine, it is validated and reused; no new split is generated for ViT. Read
[data setup](../../../data/README.md) before changing data or labels. Do not run the dataset review/apply scripts
between the two experiments; any changed manifests require rerunning both models.

For a GPU, install the matching PyTorch build from the [official installer](https://pytorch.org/get-started/locally/)
first, or pass its wheel index via `--torch-index-url`. Device auto-selection is CUDA, then Intel XPU, then CPU.
CPU works for checks but a full run can take a long time. The trainer prints the actual selected device.

```bash
# Existing environment and prepared local release (no dependency install or dataset setup):
python ml/run_vit.py --skip-install --skip-data-setup

# Existing standalone dataset bundle, including on Windows:
python ml/run_vit.py --dataset-dir /path/to/extracted/cropwise-d053c9012200c857

# Lower memory use; start a fresh output folder if changing an interrupted run's settings:
python ml/run_vit.py --skip-install --skip-data-setup -- --batch-size 4 --eval-batch-size 4

# Continue after an interruption with the SAME training flags, including epochs/batch size:
python ml/run_vit.py --skip-install --skip-data-setup -- --resume

# All trainer flags (no training or download):
ml/.venv/bin/python ml/src/models/vit/train.py --help
```

`--archive`, `--dataset-url`, `--part-url-template` and SHA-256 verification work as in
[CNN setup](../cnn/README.md). Windows's environment Python is `ml\.venv\Scripts\python.exe` instead of
`ml/.venv/bin/python`. Use `--num-workers 0` if multiprocessing is unavailable.

## Initial recipe

| Setting | Value |
| --- | --- |
| Architecture | torchvision ViT-B/16; full backbone fine-tuning |
| Pretrained weights | `ViT_B_16_Weights.IMAGENET1K_V1` (explicit version) |
| Input | RGB, 224 × 224; 16 × 16 patches; fixed position embeddings |
| Evaluation preprocessing | resize short side to 256, center crop 224, ImageNet mean/std |
| Epochs / seed | 8 / 42 |
| Training / evaluation batch | 16 / 16; reduce both if memory is insufficient |
| Optimizer | AdamW; body LR 3e-5, head LR 3e-4, weight decay 0.05 |
| Decay exclusions | biases, normalization scales, class token, position embeddings |
| Scheduler | one warm-up epoch, then cosine; configurable plateau/early stopping |
| Training augmentation | same `strong` recipe as CNN; CutMix probability 0.25 |
| Loss | sqrt-inverse class weights; label smoothing 0.1; plain validation/test loss |
| EMA / channels-last | disabled for ViT to reduce memory and use contiguous tensors |
| Model selection / calibration | validation macro F1 / validation-only temperature fitting |

This is an initial recipe, not an accuracy claim. Tune on validation only and record the tuning budget. Batch
and learning-rate defaults differ from the CNN and must be reported. `--no-pretrained` is for offline code
checks or an explicitly documented from-scratch experiment, not the intended pretrained comparison.
Image sizes other than 224 are rejected; positional-embedding interpolation is outside this implementation.
PyTorch/torchvision provide the model, so there is no Hugging Face or timm dependency. See
[the torchvision model and preprocessing reference](https://docs.pytorch.org/vision/stable/models/generated/torchvision.models.vit_b_16.html)
and [torchvision's license](https://github.com/pytorch/vision/blob/main/LICENSE); follow the upstream weight
and dataset terms if redistributing assets.

`train.py` calls the same engine as the CNN, with a transformer head and separate defaults. Shared changes belong
in `ml/src/models/cnn/train.py`; model construction is in `ml/src/models/arch.py`. This keeps sampling, checkpoint
selection, calibration and metrics consistent between experiments.

## Evaluate, predict and compare

The default run folder is `ml/checkpoints/vit/d053c9012200c857_vit_b_16/`. It contains `best.pt`, `last.pt`,
`run.json`, history and per-image/per-class validation/test results. Metadata records weight ID, preprocessing
size, seed, settings, software, manifest/class-map hashes and dataset location. Do not overwrite the CNN folder.

```bash
# Score validation/test, calibrate, rate classes and export real ViT results without changing the served CNN table:
ml/.venv/bin/python ml/evaluate_run.py \
  --run-dir ml/checkpoints/vit/d053c9012200c857_vit_b_16 --no-backend

# Classify one photo (or give a folder of photos):
ml/.venv/bin/python ml/src/models/vit/predict.py /path/to/leaf.jpg

# Paired comparison against the exported ConvNeXt-Tiny run on identical test images:
ml/.venv/bin/python ml/src/evaluation/compare_runs.py \
  --model-a cnn --a d053c9012200c857_convnext_tiny \
  --model-b vit --b d053c9012200c857_vit_b_16
```

For a moved dataset, pass `--dataset-dir /path/to/bundle` to `evaluate_run.py`; for limited GPU memory, pass
`--batch-size 4`. For standalone bundles, give `compare_runs.py --class-map /path/to/bundle/class_to_idx.json`.
Comparison refuses different image IDs, labels or split releases. Internal test accuracy is not field accuracy.
Keep the original CNN results even if ViT performs worse. Do not retune on the test comparison.

## Optional serving after training

```bash
# Deliberately install the ViT validation reliability table before serving it:
ml/.venv/bin/python ml/evaluate_run.py --run-dir ml/checkpoints/vit/d053c9012200c857_vit_b_16
CROPWISE_LEAF_MODEL=vit backend/start.sh
```

`VitLeafClassifier` implements the existing backend protocol; no frontend change is needed. A missing checkpoint
is reported as an error. No random or CNN fallback is served. `CROPWISE_LEAF_CHECKPOINT=/path/to/best.pt` overrides
the ViT checkpoint location. After switching back to CNN, reinstall its reliability table by evaluating the CNN
run without `--no-backend`. Reliability tables apply only when their run ID matches the diagnosis.

## What your friend should return

1. Train on the pinned release; preserve the full command and console log. Report hardware and any changed defaults.
2. Evaluate with `--no-backend`, review history, per-class failures and calibration, then run the paired comparison.
3. Commit the measured `ml/results/` exports, a training log and run metadata; keep large checkpoints, source images,
   archives and the virtualenv out of Git. Transfer weights separately if another machine needs to serve the model.
4. Record limitations and decide which model to serve based on measured quality, latency and memory.

Code checks, without dataset or pretrained downloads:

```bash
ml/.venv/bin/python -m unittest discover -s ml/src/models/vit -p 'test_*.py'
ml/.venv/bin/python -m unittest discover -s ml/src/models/cnn -p 'test_*.py'
ml/.venv/bin/python -m unittest discover -s ml/src/evaluation -p 'test_*.py'
```
