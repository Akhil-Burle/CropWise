"""Classify leaf images with a trained CropWise CNN or ViT checkpoint."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import torch
from PIL import Image, ImageOps
from torchvision import transforms

ML = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ML))
from src.models.arch import arch_from_checkpoint, build_model, model_family


def main(family="cnn", argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="+", type=Path, help="image files or folders")
    default_run = "d053c9012200c857_" + ("vit_b_16" if family == "vit" else "convnext_tiny")
    parser.add_argument("--checkpoint", type=Path, default=ML / "checkpoints" / family / default_run / "best.pt")
    parser.add_argument("--image-size", type=int, help="default: size saved in checkpoint")
    parser.add_argument("--topk", type=int, default=3)
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args(argv)
    if args.topk < 1:
        parser.error("topk must be positive")
    ckpt = torch.load(args.checkpoint, map_location="cpu", weights_only=True)
    arch = arch_from_checkpoint(ckpt)
    size = args.image_size or ckpt.get("image_size", 224)
    if model_family(arch) == "vit" and size != 224:
        parser.error("ViT-B/16 requires image-size 224")
    labels = [c for c, _ in sorted(ckpt["class_to_idx"].items(), key=lambda kv: kv[1])]
    model = build_model(arch, len(labels))
    model.load_state_dict(ckpt["state_dict"])
    model.to(args.device).eval()
    temperature = float(ckpt.get("temperature", 1.0))
    print(f"Loaded {arch}, epoch {ckpt['epoch']} (val macro F1 {ckpt['validation_macro_f1']:.4f}), "
          f"{len(labels)} classes\n")
    tf = transforms.Compose([
        transforms.Resize(size + 32), transforms.CenterCrop(size), transforms.ToTensor(),
        transforms.Normalize((0.485, 0.456, 0.406), (0.229, 0.224, 0.225)),
    ])
    files = []
    for path in args.images:
        if path.is_dir():
            files.extend(sorted(f for f in path.rglob("*") if f.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}))
        else:
            files.append(path)
    with torch.inference_mode():
        for path in files:
            with Image.open(path) as image:
                x = tf(ImageOps.exif_transpose(image).convert("RGB")).unsqueeze(0).to(args.device)
            probs = torch.softmax(model(x) / temperature, dim=1)[0]
            top = probs.topk(min(args.topk, len(labels)))
            print(path.name)
            for p, i in zip(top.values.tolist(), top.indices.tolist()):
                print(f"   {p * 100:5.1f}%  {labels[i]}")
            if top.values[0] < 0.70:
                print("   -> low confidence, consult an expert")


if __name__ == "__main__":
    main()
