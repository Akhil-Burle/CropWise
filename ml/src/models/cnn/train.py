"""Fine-tune EfficientNet-B0 on the versioned CropWise shared dataset release.

The data archive is deliberately not checked into Git. It may be supplied locally, fetched
from a regular URL, or downloaded as multiple release assets (for example GitHub Release
assets below GitHub's per-file size limit). The complete archive is SHA-256 verified before
safe extraction.
"""
from __future__ import annotations

import argparse
import copy
import csv
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import random
import shutil
import sys
import tarfile
import time

import requests
import torch
from sklearn.metrics import accuracy_score, precision_recall_fscore_support
from torch import nn
from torch.utils.data import DataLoader
from torchvision import models, transforms


ML = Path(__file__).resolve().parents[3]
if str(ML) not in sys.path:
    sys.path.insert(0, str(ML))
from src.data.dataset import CropWiseDataset
from src.models.cnn.arch import ARCHS, build_model, classifier_out_features
from src.models.cnn.sampling import ClassCappedSampler
from src.models.cnn.temperature import collect_logits, temperature_from_logits
from src.models.cnn.weights import class_weights

DEFAULT_RELEASE = "d053c9012200c857"
DEFAULT_SHA256 = "9d5d535aa6482c7c3522dc7bc77f0ea885429244da261a959fa75ace73d7a106"
DEFAULT_BYTES = 5517452986
DEFAULT_PART_COUNT = 3
EPOCHS = 8  # with the cosine schedule the run always ends at the lowest learning rate; see ml/RETRAIN.md
PART_BYTES = 1800 * 1024 * 1024


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", default=DEFAULT_RELEASE)
    parser.add_argument("--dataset-dir", type=Path, help="Existing extracted bundle directory")
    parser.add_argument("--archive", type=Path, help="Existing complete .tar.gz bundle")
    parser.add_argument("--dataset-url", help="URL of a complete dataset .tar.gz")
    parser.add_argument(
        "--part-url-template",
        help="URL template for split archive assets; include {part}, formatted as 00, 01, ...",
    )
    parser.add_argument("--part-count", type=int, default=DEFAULT_PART_COUNT)
    parser.add_argument("--sha256", default=DEFAULT_SHA256, help="Expected SHA-256 of joined archive")
    parser.add_argument("--archive-bytes", type=int, default=DEFAULT_BYTES)
    parser.add_argument("--data-root", type=Path, default=ML / "data" / "training")
    parser.add_argument("--output-dir", type=Path, help="default: ml/checkpoints/cnn/<release>_<arch>")
    parser.add_argument("--epochs", type=int, default=EPOCHS)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--num-workers", type=int, default=None,
                        help="data-loading processes (default: the CPU count, at most 8)")
    parser.add_argument("--arch", choices=sorted(ARCHS), default="convnext_tiny",
                        help="backbone; the first run used efficientnet_b0")
    parser.add_argument("--image-size", type=int, default=None,
                        help="training/eval resolution (default: the backbone's recommended size)")
    parser.add_argument("--ema", type=float, default=0.999,
                        help="keep an exponential moving average of the weights (e.g. 0.999) and use it for "
                             "validation, checkpointing and testing; 0 = off (default 0.999)")
    parser.add_argument("--mix-prob", type=float, default=0.25,
                        help="chance per training batch of applying CutMix; 0 = off (default 0.25)")
    parser.add_argument("--learning-rate", type=float, default=1e-4)
    parser.add_argument("--weight-decay", type=float, default=0.05)
    parser.add_argument("--patience", type=int, default=None,
                        help="stop after this many epochs without a validation macro-F1 gain. Default: 5 with "
                             "--scheduler plateau; never with cosine, so the learning rate can finish decaying")
    parser.add_argument("--max-per-class", type=int, default=0,
                        help="show at most this many randomly chosen images of each class per epoch (redrawn every "
                             "epoch, so all images are still used); shortens epochs and favours small classes. "
                             "0 = off (default); 400 makes epochs about 37%% shorter at about the same accuracy "
                             "per GPU-minute")
    parser.add_argument("--class-weights", choices=["none", "sqrt_inverse"], default="sqrt_inverse",
                        help="weight the training loss by 1/sqrt(class size); validation loss stays unweighted")
    parser.add_argument("--label-smoothing", type=float, default=0.1,
                        help="0 to 0.2 (default 0.1); softens targets. Scores come out flatter, which the "
                             "temperature fitted at the end of training corrects")
    parser.add_argument("--augment", choices=["standard", "strong"], default="strong",
                        help="strong: vertical flip, wider crops and rotation, small colour jitter, blur, perspective "
                             "and random erasing (train only; no hue/colour-destroying operations)")
    parser.add_argument("--head-lr-mult", type=float, default=10.0,
                        help="learning-rate multiplier for the new output layer (default 10); the pretrained body "
                             "keeps --learning-rate")
    parser.add_argument("--resume", action="store_true",
                        help="continue from <output-dir>/last.pt (same arguments as the interrupted run)")
    parser.add_argument("--scheduler", choices=["plateau", "cosine"], default="cosine",
                        help="cosine: 1 warm-up epoch, then cosine decay to 1%% of the learning rate over --epochs")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", choices=["auto", "cpu", "cuda", "xpu"], default="auto")
    parser.add_argument("--amp", choices=["off", "bf16"], default=None,
                        help="bf16 autocast on xpu/cuda. Default: bf16 on Intel XPU, otherwise off (CUDA already "
                             "uses fp16 autocast)")
    parser.add_argument("--channels-last", action=argparse.BooleanOptionalAction, default=None,
                        help="channels_last memory format. Default: on for GPUs (about 20-30%% faster for "
                             "EfficientNet), off on CPU")
    parser.add_argument("--field-sources", nargs="*", default=[],
                        help="dataset_ids of real-world sources (e.g. plantdoc_v1 plantwild_v2). Their validation accuracy is "
                             "logged every epoch and, with --field-repeat, their training photos are oversampled")
    parser.add_argument("--field-repeat", type=int, default=1,
                        help="each training photo of --field-sources appears this many times per epoch, each time with its own "
                             "random augmentation (the real-world sets are small next to the lab-style ones)")
    parser.add_argument("--lab-sources", nargs="*", default=[],
                        help="dataset_ids photographed on a plain surface; with --lab-background-p their background is swapped")
    parser.add_argument("--lab-background-p", type=float, default=0.0,
                        help="probability that a training photo from --lab-sources gets a random natural background behind "
                             "the leaf (ml/src/models/cnn/background.py); backgrounds come from non-lab training photos only")
    parser.add_argument("--no-pretrained", action="store_true", help="Do not download ImageNet weights")
    parser.add_argument("--force-extract", action="store_true", help="Replace the extracted release directory")
    args = parser.parse_args()
    if args.max_per_class < 0 or args.head_lr_mult <= 0 or not 0.0 <= args.ema < 1.0 or not 0.0 <= args.mix_prob <= 1.0:
        parser.error("max-per-class >= 0, head-lr-mult > 0, 0 <= ema < 1 and 0 <= mix-prob <= 1 are required")
    if args.field_repeat < 1 or not 0.0 <= args.lab_background_p <= 1.0:
        parser.error("field-repeat >= 1 and 0 <= lab-background-p <= 1 are required")
    if args.patience is None:
        args.patience = args.epochs + 1 if args.scheduler == "cosine" else 5
    if args.num_workers is None:
        args.num_workers = min(8, os.cpu_count() or 2)
    if not 0.0 <= args.label_smoothing < 0.5:
        parser.error("label-smoothing must be in [0, 0.5)")
    if args.epochs < 1 or args.batch_size < 1 or args.num_workers < 0:
        parser.error("epochs/batch-size must be positive and num-workers cannot be negative")
    if args.part_count < 1 or args.archive_bytes < 1:
        parser.error("part-count and archive-bytes must be positive")
    if len(args.sha256) != 64 or any(ch not in "0123456789abcdefABCDEF" for ch in args.sha256):
        parser.error("sha256 must be a 64-character hexadecimal digest")
    if sum(bool(value) for value in (args.dataset_dir, args.archive, args.dataset_url, args.part_url_template)) > 1:
        parser.error("choose only one of --dataset-dir, --archive, --dataset-url or --part-url-template")
    if args.dataset_url and "{" in args.dataset_url:
        parser.error("--dataset-url is one complete file URL; use --part-url-template for split assets")
    return args


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(4 * 1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def download_file(url: str, target: Path, expected_bytes: int | None = None) -> None:
    """Stream and resume a download where the server supports HTTP Range."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".partial")
    offset = temporary.stat().st_size if temporary.exists() else 0
    headers = {"Range": f"bytes={offset}-"} if offset else {}
    with requests.get(url, headers=headers, stream=True, timeout=(30, 180), allow_redirects=True) as response:
        response.raise_for_status()
        append = offset > 0 and response.status_code == 206
        if offset and not append:
            offset = 0
        mode = "ab" if append else "wb"
        total = expected_bytes or 0
        if append and response.headers.get("Content-Range"):
            try:
                total = int(response.headers["Content-Range"].rsplit("/", 1)[1])
            except ValueError:
                pass
        received = offset
        last_log = time.monotonic()
        with temporary.open(mode) as stream:
            for block in response.iter_content(chunk_size=2 * 1024 * 1024):
                if not block:
                    continue
                stream.write(block)
                received += len(block)
                if time.monotonic() - last_log >= 10:
                    suffix = f"/{total:,}" if total else ""
                    print(f"DOWNLOAD {target.name}: {received:,}{suffix} bytes", flush=True)
                    last_log = time.monotonic()
    if expected_bytes and temporary.stat().st_size != expected_bytes:
        raise RuntimeError(f"Incomplete download {target}: {temporary.stat().st_size} bytes, expected {expected_bytes}")
    temporary.replace(target)


def obtain_archive(args) -> Path | None:
    if args.archive:
        archive = args.archive.resolve()
    elif args.dataset_url:
        archive = (args.data_root / f"cropwise-{args.release}.tar.gz").resolve()
        if not archive.exists() or (args.archive_bytes and archive.stat().st_size != args.archive_bytes):
            download_file(args.dataset_url, archive, args.archive_bytes)
    elif args.part_url_template:
        archive = (args.data_root / f"cropwise-{args.release}.tar.gz").resolve()
        if not archive.exists() or archive.stat().st_size != args.archive_bytes:
            parts_dir = args.data_root / f"cropwise-{args.release}.parts"
            parts_dir.mkdir(parents=True, exist_ok=True)
            pieces = []
            for index in range(args.part_count):
                piece = parts_dir / f"part-{index:02d}"
                url = args.part_url_template.format(part=f"{index:02d}")
                expected_piece_bytes = min(PART_BYTES, args.archive_bytes - index * PART_BYTES)
                if expected_piece_bytes <= 0:
                    raise ValueError("part-count exceeds the number of expected archive parts")
                if not piece.exists() or piece.stat().st_size != expected_piece_bytes:
                    print(f"Fetching dataset archive part {index + 1}/{args.part_count}", flush=True)
                    download_file(url, piece, expected_piece_bytes)
                pieces.append(piece)
            temporary = archive.with_name(archive.name + ".joining")
            with temporary.open("wb") as output:
                for piece in pieces:
                    with piece.open("rb") as source:
                        shutil.copyfileobj(source, output, length=8 * 1024 * 1024)
            if temporary.stat().st_size != args.archive_bytes:
                raise RuntimeError(f"Joined archive has {temporary.stat().st_size} bytes; expected {args.archive_bytes}")
            temporary.replace(archive)
    else:
        return None

    if not archive.is_file():
        raise FileNotFoundError(f"Dataset archive not found: {archive}")
    if archive.stat().st_size != args.archive_bytes:
        raise RuntimeError(f"Archive has {archive.stat().st_size} bytes; expected {args.archive_bytes}")
    actual = sha256_file(archive)
    if actual.lower() != args.sha256.lower():
        raise RuntimeError(f"Archive SHA-256 mismatch: expected {args.sha256}, got {actual}")
    print(f"VERIFIED archive SHA-256 {actual}", flush=True)
    return archive


def safe_extract(archive_path: Path, destination: Path, force: bool = False) -> Path:
    """Extract only regular files beneath a fresh destination; reject links/traversal."""
    if destination.exists():
        if not force and is_prepared_bundle(destination):
            print(f"Using existing prepared bundle: {destination}", flush=True)
            return destination
        if not force:
            raise FileExistsError(f"Dataset destination exists but is incomplete: {destination}; use --force-extract")
        shutil.rmtree(destination)
    staging = destination.with_name(destination.name + ".extracting")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    root = staging.resolve()
    try:
        with tarfile.open(archive_path, mode="r:gz") as bundle:
            members = bundle.getmembers()
            for member in members:
                name = PurePosixPath(member.name)
                if name.is_absolute() or ".." in name.parts or not member.isfile():
                    raise ValueError(f"Unsafe or unsupported archive member: {member.name}")
                target = (staging / Path(*name.parts)).resolve()
                if target != root and root not in target.parents:
                    raise ValueError(f"Archive member escapes dataset directory: {member.name}")
            for member in members:
                if member.isfile():
                    bundle.extract(member, staging)
        if not is_prepared_bundle(staging):
            raise ValueError("Extracted archive is missing expected manifests, class map, or image folders")
        destination.parent.mkdir(parents=True, exist_ok=True)
        staging.replace(destination)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    print(f"EXTRACTED dataset to {destination}", flush=True)
    return destination


def is_prepared_bundle(path: Path) -> bool:
    expected = ["train.csv", "validation.csv", "test.csv", "class_to_idx.json", "summary.json", "imagefolder"]
    return all((path / name).exists() for name in expected)


class SwapLabBackground:
    """Dataset pre-transform: lab-style photos (by dataset_id) get a random natural background behind the leaf."""

    def __init__(self, swap, lab_sources):
        self.swap, self.lab_sources = swap, set(lab_sources)

    def __call__(self, image, row):
        return self.swap(image) if row["dataset_id"] in self.lab_sources else image


def loaders(data_dir: Path, image_size: int, batch_size: int, workers: int, device, augment: str = "standard",
            max_per_class: int = 0, seed: int = 0, field_sources=(), field_repeat: int = 1, lab_sources=(),
            lab_background_p: float = 0.0):
    normalization = transforms.Normalize(mean=(0.485, 0.456, 0.406), std=(0.229, 0.224, 0.225))
    if augment == "strong":
        # Geometry, light brightness/contrast/saturation changes, blur and occlusion. Hue and tone-curve operations
        # (TrivialAugment's Solarize/Posterize/Equalize) are left out on purpose: yellowing and spot colour are what
        # separates several lemon, malabar spinach and papaya classes.
        train_transform = transforms.Compose([
            transforms.RandomResizedCrop(image_size, scale=(0.4, 1.0)),
            transforms.RandomHorizontalFlip(),
            transforms.RandomVerticalFlip(),
            transforms.RandomApply([transforms.RandomRotation(30)], p=0.7),
            transforms.RandomPerspective(distortion_scale=0.2, p=0.2),
            transforms.ColorJitter(brightness=0.25, contrast=0.25, saturation=0.15, hue=0.01),
            transforms.RandomApply([transforms.GaussianBlur(5, sigma=(0.1, 1.5))], p=0.2),
            transforms.ToTensor(), normalization,
            transforms.RandomErasing(p=0.25, scale=(0.02, 0.12)),
        ])
    else:
        train_transform = transforms.Compose([
            transforms.RandomResizedCrop(image_size, scale=(0.75, 1.0)),
            transforms.RandomHorizontalFlip(),
            transforms.RandomRotation(15),
            transforms.ColorJitter(brightness=0.15, contrast=0.15, saturation=0.12),
            transforms.ToTensor(), normalization,
        ])
    eval_transform = transforms.Compose([
        transforms.Resize(image_size + 32), transforms.CenterCrop(image_size),
        transforms.ToTensor(), normalization,
    ])
    pre_transform = None
    if lab_background_p > 0:
        from src.models.cnn.background import BackgroundBank, LabBackgroundSwap
        with (data_dir / "train.csv").open(newline="") as stream:
            train_rows = list(csv.DictReader(stream))
        root = data_dir if train_rows and train_rows[0]["relative_path"].startswith("imagefolder/") else ML
        pool = [str(root / r["relative_path"]) for r in train_rows if r["dataset_id"] not in set(lab_sources)]
        pre_transform = SwapLabBackground(LabBackgroundSwap(BackgroundBank(pool, seed=seed), lab_background_p), lab_sources)
        print(f"BACKGROUNDS {len(pool)} non-lab training photos feed the swap for {sorted(set(lab_sources))}", flush=True)
    datasets = {
        # Only training images may be decoded at reduced scale (huge phone photos): evaluation reads full images so
        # validation/test numbers match what the API sees.
        "train": CropWiseDataset(data_dir / "train.csv", transform=train_transform, draft_size=int(image_size * 1.8),
                                 pre_transform=pre_transform),
        "validation": CropWiseDataset(data_dir / "validation.csv", transform=eval_transform),
        "test": CropWiseDataset(data_dir / "test.csv", transform=eval_transform),
    }
    result = {}
    for split, dataset in datasets.items():
        n = workers if split == "train" else max(1, workers // 2) if workers else 0
        kwargs = {"batch_size": batch_size if split == "train" else max(batch_size, 64), "num_workers": n,
                  "pin_memory": device.type == "cuda"}
        if n:
            kwargs["persistent_workers"] = split != "test"
            kwargs["prefetch_factor"] = 4
        if split == "train":
            repeats = [field_repeat if r["dataset_id"] in set(field_sources) else 1 for r in dataset.rows] if field_repeat > 1 else None
            sampler = ClassCappedSampler([r["label"] for r in dataset.rows], max_per_class, seed, repeats)
            result[split] = DataLoader(dataset, sampler=sampler, drop_last=True, **kwargs)
        else:
            result[split] = DataLoader(dataset, shuffle=False, **kwargs)
    return result, datasets["train"].class_to_idx
class Ema:
    """Exponential moving average of the weights and BatchNorm statistics (evaluated instead of the raw model)."""
    def __init__(self, model, decay):
        self.module = copy.deepcopy(model).eval()
        self.decay, self.steps = decay, 0
        for p in self.module.parameters():
            p.requires_grad_(False)
        self._pairs = None
    def _bind(self, model):
        ema_state, model_state = self.module.state_dict(), model.state_dict()
        floats = [k for k, v in ema_state.items() if v.dtype.is_floating_point]
        others = [k for k, v in ema_state.items() if not v.dtype.is_floating_point]
        self._pairs = ([ema_state[k] for k in floats], [model_state[k] for k in floats],
                       [ema_state[k] for k in others], [model_state[k] for k in others])
    @torch.no_grad()
    def update(self, model):
        if self._pairs is None:
            self._bind(model)
        self.steps += 1
        d = min(self.decay, (1 + self.steps) / (10 + self.steps))  # short warm-up so early weights are not stuck
        e_f, m_f, e_o, m_o = self._pairs
        torch._foreach_mul_(e_f, d)                  # one fused pass instead of a Python loop over every tensor
        torch._foreach_add_(e_f, m_f, alpha=1 - d)
        for e, m in zip(e_o, m_o):
            e.copy_(m)
    def state_dict(self):
        return {"module": self.module.state_dict(), "steps": self.steps}
    def load_state_dict(self, state):
        self.module.load_state_dict(state["module"])
        self.steps = state["steps"]
        self._pairs = None
def make_amp_context(device, amp):
    if amp == "bf16" and device.type in ("xpu", "cuda"):
        return torch.autocast(device_type=device.type, dtype=torch.bfloat16)
    if device.type == "cuda":
        return torch.autocast(device_type="cuda", dtype=torch.float16)
    return nullcontext()


def run_epoch(model, loader, loss_fn, device, optimizer=None, scaler=None, amp="off", channels_last=False,
              ema=None, mixer=None, mix_prob=0.0):
    training = optimizer is not None
    model.train(training)
    total_loss = torch.zeros((), device=device)  # accumulated on the device: no host sync every step
    seen = 0
    y_true, y_pred = [], []
    context = torch.enable_grad if training else torch.inference_mode
    with context():
        for step, (images, labels) in enumerate(loader, start=1):
            images = images.to(device, non_blocking=True)
            labels = labels.to(device, non_blocking=True)
            if channels_last:
                images = images.contiguous(memory_format=torch.channels_last)
            targets = labels
            if training and mixer is not None and random.random() < mix_prob:
                images, targets = mixer(images, labels)  # soft labels; metrics below still use the hard labels
            if training:
                optimizer.zero_grad(set_to_none=True)
            with make_amp_context(device, amp):
                logits = model(images)
                loss = loss_fn(logits, targets)
            if training:
                if scaler is not None:
                    scaler.scale(loss).backward()
                    scaler.step(optimizer)
                    scaler.update()
                else:
                    loss.backward()
                    optimizer.step()
                if ema is not None:
                    ema.update(model)
            total_loss += loss.detach().float() * labels.size(0)
            seen += labels.size(0)
            y_true.append(labels.detach())
            y_pred.append(logits.argmax(1).detach())
            if training and step % 100 == 0:
                print(f"  batch {step}/{len(loader)} loss={loss.item():.4f}", flush=True)
    y_true = torch.cat(y_true).cpu().tolist()
    y_pred = torch.cat(y_pred).cpu().tolist()
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, labels=list(range(classifier_out_features(model))),
        average="macro", zero_division=0,
    )
    return {
        "loss": total_loss.item() / seen,
        "accuracy": accuracy_score(y_true, y_pred),
        "macro_precision": precision,
        "macro_recall": recall,
        "macro_f1": f1,
        "y_true": y_true,
        "y_pred": y_pred,
    }


def main():
    args = parse_args()
    if args.output_dir is None:
        args.output_dir = ML / "checkpoints" / "cnn" / f"{args.release}_{args.arch}"
    if args.device == "auto":
        selected_device = ("cuda" if torch.cuda.is_available() else
                           "xpu" if hasattr(torch, "xpu") and torch.xpu.is_available() else "cpu")
    else:
        selected_device = args.device
    device = torch.device(selected_device)
    if device.type == "cuda" and not torch.cuda.is_available():
        raise SystemExit("CUDA was requested but PyTorch cannot access a CUDA device")
    if device.type == "xpu" and (not hasattr(torch, "xpu") or not torch.xpu.is_available()):
        raise SystemExit("XPU was requested but PyTorch cannot access an Intel GPU; install the XPU build and driver")
    if args.image_size is None:
        args.image_size = ARCHS[args.arch][2]
    if args.amp is None:
        args.amp = "bf16" if device.type == "xpu" else "off"
    if args.channels_last is None:
        args.channels_last = device.type in ("xpu", "cuda")
    seed_everything(args.seed)
    data_dir = args.dataset_dir.resolve() if args.dataset_dir else None
    if data_dir is not None:
        if not is_prepared_bundle(data_dir):
            raise SystemExit(f"Not a prepared CropWise bundle: {data_dir}")
    else:
        archive = obtain_archive(args)
        if archive is None:
            candidate = args.data_root / args.release
            if not is_prepared_bundle(candidate):
                raise SystemExit(
                    "No dataset found. Supply --dataset-dir, --archive, --dataset-url, or "
                    "--part-url-template; see ml/src/models/cnn/README.md."
                )
            data_dir = candidate
        else:
            data_dir = safe_extract(archive, args.data_root / args.release, args.force_extract)

    summary = json.loads((data_dir / "summary.json").read_text())
    if summary.get("release_id") != args.release:
        raise SystemExit(f"Dataset release {summary.get('release_id')} does not match requested {args.release}")
    loaders_by_split, class_to_idx = loaders(data_dir, args.image_size, args.batch_size, args.num_workers, device,
                                             args.augment, args.max_per_class, args.seed, args.field_sources,
                                             args.field_repeat, args.lab_sources, args.lab_background_p)
    if len(class_to_idx) != 105:
        print(f"NOTE: this release contains {len(class_to_idx)} classes", flush=True)
    model = build_model(args.arch, len(class_to_idx), pretrained=not args.no_pretrained).to(device)
    if args.channels_last:
        model = model.to(memory_format=torch.channels_last)
    optimizer = torch.optim.AdamW(param_groups(model, args.learning_rate, args.weight_decay, args.head_lr_mult))
    if args.scheduler == "cosine":
        warmup = torch.optim.lr_scheduler.LinearLR(optimizer, start_factor=0.1, total_iters=1)
        decay = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, args.epochs - 1),
                                                           eta_min=args.learning_rate * 0.01)
        scheduler = torch.optim.lr_scheduler.SequentialLR(optimizer, [warmup, decay], milestones=[1])
    else:
        scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, mode="max", factor=0.5, patience=2)
    ema = Ema(model, args.ema) if args.ema > 0 else None
    mixer = None
    if args.mix_prob > 0:
        from torchvision.transforms import v2
        # CutMix only: it keeps local colour and texture intact, which MixUp's blending would wash out
        mixer = v2.CutMix(num_classes=len(class_to_idx))
    # Keep Intel Arc on FP32 initially; GradScaler has hardware limitations on some Arc GPUs.
    scaler = torch.amp.GradScaler("cuda") if device.type == "cuda" else None
    loss_fn = nn.CrossEntropyLoss()  # validation and test: always plain, so runs stay comparable
    class_names_in_order = [name for name, _ in sorted(class_to_idx.items(), key=lambda item: item[1])]
    shown = [row["label"] for row in loaders_by_split["train"].dataset.rows
             for _ in range(args.field_repeat if row["dataset_id"] in set(args.field_sources) else 1)]
    weight_list = class_weights(shown,
                                class_names_in_order, args.class_weights, args.max_per_class)
    train_loss_fn = nn.CrossEntropyLoss(
        weight=None if weight_list is None else torch.tensor(weight_list, dtype=torch.float32, device=device),
        label_smoothing=args.label_smoothing)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    history, best_f1, stale_epochs, first_epoch = [], -1.0, 0, 1
    last_path = args.output_dir / "last.pt"
    if args.resume:
        if not last_path.exists():
            raise SystemExit(f"--resume given but {last_path} does not exist")
        state = torch.load(last_path, map_location="cpu", weights_only=False)
        if state["args"] != resume_signature(args):
            raise SystemExit("--resume needs the same training arguments as the interrupted run")
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        scheduler.load_state_dict(state["scheduler"])
        if ema is not None:
            ema.load_state_dict(state["ema"])
        history, best_f1, stale_epochs = state["history"], state["best_f1"], state["stale_epochs"]
        first_epoch = state["epoch"] + 1
        random.setstate(state["python_rng"])
        torch.set_rng_state(state["torch_rng"])
        print(f"RESUMED after epoch {state['epoch']} (best validation macro-F1 {best_f1:.4f})", flush=True)
    elif last_path.exists() or (args.output_dir / "best.pt").exists():
        raise SystemExit(f"{args.output_dir} already holds a run; use another --output-dir or --resume")
    start = time.time() - sum(r["seconds"] for r in history)
    print(f"TRAIN release={args.release} train={len(loaders_by_split['train'].dataset)} "
          f"validation={len(loaders_by_split['validation'].dataset)} test={len(loaders_by_split['test'].dataset)} "
          f"classes={len(class_to_idx)} arch={args.arch} size={args.image_size} device={device}", flush=True)
    for epoch in range(first_epoch, args.epochs + 1):
        epoch_start = time.time()
        loaders_by_split["train"].sampler.epoch = epoch  # a fresh class-capped draw, the same one after --resume
        train_metrics = run_epoch(model, loaders_by_split["train"], train_loss_fn, device, optimizer, scaler,
                                  args.amp, args.channels_last, ema=ema, mixer=mixer, mix_prob=args.mix_prob)
        eval_model = ema.module if ema is not None else model
        val_metrics = run_epoch(eval_model, loaders_by_split["validation"], loss_fn, device,
                                amp=args.amp, channels_last=args.channels_last)
        if args.field_sources:
            field_idx = [i for i, r in enumerate(loaders_by_split["validation"].dataset.rows) if r["dataset_id"] in set(args.field_sources)]
            val_metrics["field_accuracy"] = sum(val_metrics["y_true"][i] == val_metrics["y_pred"][i] for i in field_idx) / max(1, len(field_idx))
            val_metrics["lab_accuracy"] = (sum(t == p for t, p in zip(val_metrics["y_true"], val_metrics["y_pred"])) -
                                           sum(val_metrics["y_true"][i] == val_metrics["y_pred"][i] for i in field_idx)) / max(1, len(val_metrics["y_true"]) - len(field_idx))
        epoch_lr = optimizer.param_groups[0]["lr"]  # the rate this epoch trained with
        if args.scheduler == "cosine":
            scheduler.step()
        else:
            scheduler.step(val_metrics["macro_f1"])
        row = {"epoch": epoch, "learning_rate": epoch_lr,
               "seconds": time.time() - epoch_start,
               **{f"train_{k}": v for k, v in train_metrics.items() if k not in ("y_true", "y_pred")},
               **{f"validation_{k}": v for k, v in val_metrics.items() if k not in ("y_true", "y_pred")}}
        history.append(row)
        print("EPOCH " + json.dumps(row), flush=True)
        stop = False
        if val_metrics["macro_f1"] > best_f1:
            best_f1, stale_epochs = val_metrics["macro_f1"], 0
            torch.save({"state_dict": eval_model.state_dict(), "class_to_idx": class_to_idx,
                        "architecture": f"torchvision.{args.arch}", "image_size": args.image_size,
                        "release_id": args.release,
                        "epoch": epoch, "validation_macro_f1": best_f1}, args.output_dir / "best.pt")
        else:
            stale_epochs += 1
            if stale_epochs >= args.patience:
                print(f"EARLY_STOP epoch={epoch} patience={args.patience}", flush=True)
                stop = True
        torch.save({"model": model.state_dict(), "optimizer": optimizer.state_dict(),
                    "scheduler": scheduler.state_dict(), "ema": ema.state_dict() if ema is not None else None,
                    "history": history, "best_f1": best_f1, "stale_epochs": stale_epochs, "epoch": epoch,
                    "python_rng": random.getstate(), "torch_rng": torch.get_rng_state(),
                    "args": resume_signature(args)}, last_path)
        if stop:
            break

    checkpoint = torch.load(args.output_dir / "best.pt", map_location=device, weights_only=True)
    model.load_state_dict(checkpoint["state_dict"])  # the EMA weights when --ema is on
    # Fit the score temperature on validation only and store it in the checkpoint (see temperature.py).
    val_logits, val_labels = collect_logits(model, loaders_by_split["validation"], device, args.channels_last)
    calibration = temperature_from_logits(val_logits, val_labels)
    checkpoint["temperature"] = calibration["temperature"]
    torch.save(checkpoint, args.output_dir / "best.pt")
    print("TEMPERATURE " + json.dumps(calibration), flush=True)
    validation_metrics = run_epoch(model, loaders_by_split["validation"], loss_fn, device,
                                   amp=args.amp, channels_last=args.channels_last)
    test_metrics = run_epoch(model, loaders_by_split["test"], loss_fn, device,
                             amp=args.amp, channels_last=args.channels_last)
    class_names = [name for name, _ in sorted(class_to_idx.items(), key=lambda item: item[1])]
    write_class_metrics(args.output_dir / "per_class_metrics.csv", test_metrics, class_names)
    write_class_metrics(args.output_dir / "validation_per_class_metrics.csv", validation_metrics, class_names)
    with (args.output_dir / "history.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=history[0].keys())
        writer.writeheader()
        writer.writerows(history)
    write_predictions(args.output_dir / "predictions.csv", loaders_by_split["test"].dataset.rows,
                      test_metrics, class_names)
    write_predictions(args.output_dir / "validation_predictions.csv",
                      loaders_by_split["validation"].dataset.rows, validation_metrics, class_names)
    metadata = {
        "model": f"torchvision.{args.arch}", "architecture": f"torchvision.{args.arch}", "ema": args.ema,
        "mix_prob": args.mix_prob, "pretrained": not args.no_pretrained,
        "weights": None if args.no_pretrained else f"{ARCHS[args.arch][1]}.DEFAULT",
        "release_id": args.release, "dataset_summary": summary,
        "seed": args.seed, "epochs_completed": len(history), "best_epoch": checkpoint["epoch"],
        "batch_size": args.batch_size, "image_size": args.image_size,
        "learning_rate": args.learning_rate, "weight_decay": args.weight_decay,
        "amp": args.amp, "channels_last": args.channels_last,
        "temperature": calibration["temperature"], "calibration_nll": calibration,
        "augment": args.augment, "scheduler": args.scheduler, "head_lr_mult": args.head_lr_mult,
        "class_weights": args.class_weights, "max_per_class": args.max_per_class,
        "label_smoothing": args.label_smoothing,
        "field_sources": args.field_sources, "field_repeat": args.field_repeat,
        "lab_sources": args.lab_sources, "lab_background_p": args.lab_background_p,
        "device": str(device), "torch_version": torch.__version__,
        "torchvision_version": __import__("torchvision").__version__,
        "class_to_idx": class_to_idx, "test_metrics": {k: v for k, v in test_metrics.items() if k not in ("y_true", "y_pred")},
        "training_seconds": time.time() - start,
        "warning": "Publisher labels are experimental; test metrics are internal source-split metrics, not field accuracy.",
    }
    (args.output_dir / "run.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print("TEST " + json.dumps(metadata["test_metrics"], sort_keys=True), flush=True)
    print(f"SAVED {args.output_dir / 'best.pt'}", flush=True)
    print(f"RUN_METADATA {args.output_dir / 'run.json'}", flush=True)


def param_groups(model, lr, weight_decay, head_lr_mult=1.0):
    """AdamW groups: no weight decay on biases, norm scales and ConvNeXt layer scales; optional higher rate for the
    new output layer."""
    head = {id(p) for p in model.classifier[-1].parameters()}
    groups = {}
    for name, p in model.named_parameters():
        if not p.requires_grad:
            continue
        is_head = id(p) in head
        decay = p.ndim > 1 and "layer_scale" not in name  # layer_scale is (C,1,1) and starts near zero
        groups.setdefault((is_head, decay), []).append(p)
    result = []
    for (is_head, decay), params in sorted(groups.items()):
        result.append({"params": params, "lr": lr * (head_lr_mult if is_head else 1.0),
                       "weight_decay": weight_decay if decay else 0.0})
    return sorted(result, key=lambda g: (g["lr"] != lr, g["weight_decay"] == 0.0))  # group 0: body with decay


def resume_signature(args) -> dict:
    keys = ("arch", "image_size", "batch_size", "learning_rate", "weight_decay", "head_lr_mult", "epochs", "scheduler",
            "augment", "class_weights", "max_per_class", "label_smoothing", "ema", "mix_prob", "seed", "release",
            "field_sources", "field_repeat", "lab_sources", "lab_background_p")
    return {k: getattr(args, k) for k in keys}


def seed_everything(seed: int):
    random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    if hasattr(torch, "xpu") and torch.xpu.is_available():
        torch.xpu.manual_seed_all(seed)
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True


def write_class_metrics(path: Path, metrics: dict, class_names: list[str]):
    precision, recall, f1, support = precision_recall_fscore_support(
        metrics["y_true"], metrics["y_pred"], labels=list(range(len(class_names))), zero_division=0)
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["class_id", "class_name", "precision", "recall", "f1", "support"])
        writer.writerows((idx, class_names[idx], precision[idx], recall[idx], f1[idx], support[idx])
                         for idx in range(len(class_names)))


def write_predictions(path: Path, rows: list[dict], metrics: dict, class_names: list[str]):
    fields = ["image_id", "relative_path", "true_class_id", "true_class",
              "predicted_class_id", "predicted_class", "correct"]
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row, true_id, pred_id in zip(rows, metrics["y_true"], metrics["y_pred"]):
            writer.writerow({"image_id": row["image_id"], "relative_path": row["relative_path"],
                             "true_class_id": true_id, "true_class": class_names[true_id],
                             "predicted_class_id": pred_id, "predicted_class": class_names[pred_id],
                             "correct": true_id == pred_id})


if __name__ == "__main__":
    main()
