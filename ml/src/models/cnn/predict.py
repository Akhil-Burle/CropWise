"""Classify leaf images with a trained CropWise checkpoint."""
# use: python3 ml/src/models/cnn/predict.py "ml/data/raw/guava_v1/images/8f6769ee9de6/Resize_Data/Guava Powdery Mildew/image_0001.png"

import argparse
import sys
from pathlib import Path

import torch
from PIL import Image
from torch import nn
from torchvision import transforms
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from src.models.cnn.arch import arch_from_checkpoint, build_model

parser = argparse.ArgumentParser()
parser.add_argument("images", nargs="+", type=Path, help="image files or folders")
parser.add_argument("--checkpoint", type=Path,
                    default=Path(__file__).resolve().parents[3] / "checkpoints/cnn/6c350e9162d24f3a_convnext_tiny/best.pt",
                    help="default: run 2 (ConvNeXt-Tiny), the model the app serves")
parser.add_argument("--image-size", type=int, default=None, help="default: the size stored in the checkpoint, else 224")
parser.add_argument("--topk", type=int, default=3)
parser.add_argument("--device", default="cpu")  # cpu is fine for a few images
args = parser.parse_args()

ckpt = torch.load(args.checkpoint, map_location="cpu", weights_only=True)
class_to_idx = ckpt["class_to_idx"]
idx_to_class = {v: k for k, v in class_to_idx.items()}

model = build_model(arch_from_checkpoint(ckpt), len(class_to_idx))
model.load_state_dict(ckpt["state_dict"])
model.to(args.device).eval()
temperature = float(ckpt.get("temperature", 1.0))  # fitted on validation by train.py; 1.0 for older checkpoints
print(f"Loaded epoch {ckpt['epoch']} (val macro F1 {ckpt['validation_macro_f1']:.4f}), "
      f"{len(class_to_idx)} classes\n")

size = args.image_size or ckpt.get("image_size", 224)
tf = transforms.Compose([
    transforms.Resize(size + 32), transforms.CenterCrop(size),
    transforms.ToTensor(),
    transforms.Normalize(mean=(0.485, 0.456, 0.406), std=(0.229, 0.224, 0.225)),
])

files = []
for p in args.images:
    files += sorted(f for f in p.rglob("*") if f.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}) \
        if p.is_dir() else [p]

with torch.inference_mode():
    for f in files:
        x = tf(Image.open(f).convert("RGB")).unsqueeze(0).to(args.device)
        probs = torch.softmax(model(x) / temperature, dim=1)[0]
        top = probs.topk(args.topk)
        print(f.name)
        for p, i in zip(top.values.tolist(), top.indices.tolist()):
            print(f"   {p*100:5.1f}%  {idx_to_class[i]}")
        if top.values[0] < 0.70:
            print("   -> low confidence, would tell the user to consult an expert")