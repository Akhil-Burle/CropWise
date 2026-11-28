"""Score a manifest split with a trained CNN or ViT checkpoint, for the shared evaluation.

Writes next to the checkpoint:
  scored_<split>.csv   image_id,true_label,predicted_label,predicted_score  (softmax probability of the top class)
  timing_<split>.json  batch-size-1 latency and software/hardware, for ml/src/evaluation/export.py

Run from the repository root:
  ml/.venv/bin/python ml/src/models/cnn/score.py --run-dir ml/checkpoints/cnn/d053c9012200c857 --split test
Do not use the test split to choose thresholds or retune; use validation for that.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import statistics
import sys
import time
from pathlib import Path

import torch
from PIL import Image, ImageOps
from torch import nn
from torchvision import transforms

ML = Path(__file__).resolve().parents[3]
if str(ML) not in sys.path:
    sys.path.insert(0, str(ML))
from src.models.arch import arch_from_checkpoint, build_model  # noqa: E402
from src.data.dataset import CropWiseDataset  # noqa: E402


def parse_args():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run-dir", type=Path, required=True, help="folder holding best.pt and run.json")
    p.add_argument("--split", default="test", choices=["train", "validation", "test"])
    p.add_argument("--manifest", type=Path, help="override manifest CSV (defaults to the release's <split>.csv)")
    p.add_argument("--dataset-dir", type=Path, help="prepared dataset folder (use after moving a run to another machine)")
    p.add_argument("--device", default="auto", help="auto, cpu, cuda or xpu")
    p.add_argument("--batch-size", type=int, default=64)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--latency-images", type=int, default=200)
    p.add_argument("--latency-warmup", type=int, default=20)
    args = p.parse_args()
    if min(args.batch_size, args.latency_images) < 1 or min(args.workers, args.latency_warmup) < 0:
        p.error("batch-size and latency-images must be positive; workers and latency-warmup nonnegative")
    return args


def pick_device(name: str) -> torch.device:
    if name != "auto":
        return torch.device(name)
    if torch.cuda.is_available():
        return torch.device("cuda")
    if hasattr(torch, "xpu") and torch.xpu.is_available():
        return torch.device("xpu")
    return torch.device("cpu")


def sync(device: torch.device) -> None:
    if device.type == "cuda":
        torch.cuda.synchronize()
    elif device.type == "xpu":
        torch.xpu.synchronize()


class Manifest(torch.utils.data.Dataset):
    def __init__(self, rows, transform, root=ML):
        self.rows, self.transform, self.root = rows, transform, root

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        with Image.open(self.root / self.rows[i]["relative_path"]) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
        return self.transform(im), i


def main():
    args = parse_args()
    run = json.loads((args.run_dir / "run.json").read_text())
    manifest = resolve_manifest(args, run)
    with manifest.open(newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise SystemExit(f"Empty manifest: {manifest}")
    ckpt = torch.load(args.run_dir / "best.pt", map_location="cpu", weights_only=True)
    class_map = json.loads((manifest.parent / "class_to_idx.json").read_text())
    if class_map != ckpt["class_to_idx"] or class_map != run["class_to_idx"]:
        raise SystemExit("Checkpoint, run.json and dataset class maps must match")
    if ckpt.get("release_id") != run["release_id"]:
        raise SystemExit("Checkpoint and run.json release IDs differ")
    if not args.manifest:
        summary = json.loads((manifest.parent / "summary.json").read_text())
        if summary.get("release_id") != run["release_id"]:
            raise SystemExit("Dataset and checkpoint release IDs differ")
        expected_hash = run.get("manifest_sha256", {}).get(args.split)
        if expected_hash and hashlib.sha256(manifest.read_bytes()).hexdigest() != expected_hash:
            raise SystemExit("Manifest changed since training; score the original split")
    idx_to_class = {v: k for k, v in ckpt["class_to_idx"].items()}
    device = pick_device(args.device)

    model = build_model(arch_from_checkpoint(ckpt), len(idx_to_class))
    model.load_state_dict(ckpt["state_dict"])
    model.to(device).eval()
    temperature = float(ckpt.get("temperature", 1.0))  # fitted on validation by train.py; 1.0 for older checkpoints

    size = run["image_size"]
    tf = transforms.Compose([
        transforms.Resize(size + 32), transforms.CenterCrop(size), transforms.ToTensor(),
        transforms.Normalize((0.485, 0.456, 0.406), (0.229, 0.224, 0.225)),
    ])  # identical to eval_transform in train.py
    # CropWiseDataset resolves both standalone imagefolder bundles and original ML-relative manifests.
    root = CropWiseDataset(manifest).root
    loader = torch.utils.data.DataLoader(Manifest(rows, tf, root), batch_size=args.batch_size,
                                         num_workers=args.workers, shuffle=False)
    out = []
    with torch.inference_mode():
        for n, (x, idx) in enumerate(loader):
            prob = torch.softmax(model(x.to(device)).float() / temperature, dim=1)
            score, pred = prob.max(dim=1)
            for i, s, p in zip(idx.tolist(), score.cpu().tolist(), pred.cpu().tolist()):
                out.append((rows[i]["image_id"], rows[i]["label"], idx_to_class[p], s))
            if n % 20 == 0:
                print(f"SCORE {len(out)}/{len(rows)}", flush=True)
    target = args.run_dir / f"scored_{args.split}.csv"
    with target.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["image_id", "true_label", "predicted_label", "predicted_score"])
        w.writerows((a, b, c, f"{d:.6f}") for a, b, c, d in out)
    print("wrote", target)

    # Latency: batch size 1, forward pass only (image already decoded and preprocessed). Preprocessing is timed apart.
    sample = rows[: args.latency_images]
    tensors, pre_ms = [], []
    for r in sample:
        t0 = time.perf_counter()
        with Image.open(root / r["relative_path"]) as im:
            tensors.append(tf(ImageOps.exif_transpose(im).convert("RGB")).unsqueeze(0).to(device))
        pre_ms.append((time.perf_counter() - t0) * 1000)
    fwd_ms = []
    with torch.inference_mode():
        for k in range(args.latency_warmup):
            model(tensors[k % len(tensors)])
        sync(device)
        for t in tensors:
            t0 = time.perf_counter()
            model(t)
            sync(device)
            fwd_ms.append((time.perf_counter() - t0) * 1000)
    fwd_ms.sort()
    timing = {
        "split": args.split, "batch_size": 1, "images_timed": len(fwd_ms), "warmup_runs": args.latency_warmup,
        "includes_preprocessing": False,
        "inference_mean_ms": statistics.fmean(fwd_ms),
        "inference_p95_ms": fwd_ms[min(len(fwd_ms) - 1, int(0.95 * len(fwd_ms)))],
        "preprocess_mean_ms_not_included": statistics.fmean(pre_ms),
        "device": str(device),
        "device_name": torch.xpu.get_device_name(0) if device.type == "xpu"
        else torch.cuda.get_device_name(0) if device.type == "cuda" else platform.processor() or platform.machine(),
        "torch_version": torch.__version__, "python_version": platform.python_version(),
        "parameter_count": sum(p.numel() for p in model.parameters()),
        "checkpoint_bytes": (args.run_dir / "best.pt").stat().st_size,
    }
    (args.run_dir / f"timing_{args.split}.json").write_text(json.dumps(timing, indent=2))
    print(json.dumps(timing, indent=2))


def resolve_manifest(args, run):
    if args.manifest:
        return args.manifest
    if args.dataset_dir:
        return args.dataset_dir / f"{args.split}.csv"
    candidates = [Path(run["dataset_dir"])] if run.get("dataset_dir") else []
    candidates += [ML / "data/processed/releases" / run["release_id"], ML / "data/training" / run["release_id"]]
    for folder in candidates:
        path = folder / f"{args.split}.csv"
        if path.is_file():
            return path
    raise SystemExit("Dataset not found; pass --dataset-dir or --manifest for this machine")


if __name__ == "__main__":
    main()
