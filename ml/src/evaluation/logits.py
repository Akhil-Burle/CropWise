"""Save raw logits of one or more CNN checkpoints on a split, under several test-time views.

  ml/.venv/bin/python ml/src/evaluation/logits.py --runs d053c9012200c857 d053c9012200c857_convnext_tiny \
      --split validation --sizes 224 256 288 --flips none h v

Each image is decoded once; every requested size is made from that decode (Resize(size + 32), then
CenterCrop(size), as in score.py) and every flip is done on the GPU, so all runs see identical pixels.
Writes ml/checkpoints/cnn/<run>/logits_<split>.npz per run (git-ignored) with:
  logits   float16 [views, images, classes], raw (no temperature; the checkpoint's T is stored apart)
  views    "<size>:<flip>" per view, image_ids, labels (index into class_to_idx), temperature
Inference is fp32, without autocast, like score.py. Nothing is selected here; see ensemble.py.
"""
from __future__ import annotations
import argparse
import csv
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps
from torchvision import transforms

ML = Path(__file__).resolve().parents[2]
if str(ML) not in sys.path:
    sys.path.insert(0, str(ML))
from src.models.cnn.arch import arch_from_checkpoint, build_model  # noqa: E402

NORM = transforms.Normalize((0.485, 0.456, 0.406), (0.229, 0.224, 0.225))
FLIPS = {"none": None, "h": [3], "v": [2], "hv": [2, 3]}


class MultiSize(torch.utils.data.Dataset):
    def __init__(self, rows, sizes):
        self.rows = rows
        self.tfs = [transforms.Compose([transforms.Resize(s + 32), transforms.CenterCrop(s), transforms.ToTensor(), NORM]) for s in sizes]

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        with Image.open(ML / self.rows[i]["relative_path"]) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
        return tuple(tf(im) for tf in self.tfs), i


def pick_device(name: str) -> torch.device:
    if name != "auto":
        return torch.device(name)
    if torch.cuda.is_available():
        return torch.device("cuda")
    if hasattr(torch, "xpu") and torch.xpu.is_available():
        return torch.device("xpu")
    return torch.device("cpu")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", nargs="+", required=True)
    p.add_argument("--split", choices=["train", "validation", "test"], required=True)
    p.add_argument("--manifest", type=Path, help="score this CSV instead of the release's <split>.csv")
    p.add_argument("--out", type=Path, help="write here instead of ml/checkpoints/cnn/<run>/logits_<split>.npz (one run only)")
    p.add_argument("--sizes", nargs="+", type=int, default=[224])
    p.add_argument("--flips", nargs="+", choices=sorted(FLIPS), default=["none"])
    p.add_argument("--device", default="auto")
    p.add_argument("--batch-size", type=int, default=64)
    p.add_argument("--workers", type=int, default=8)
    args = p.parse_args()
    device = pick_device(args.device)

    models, class_maps, temps = {}, [], {}
    for run in args.runs:
        ckpt = torch.load(ML / "checkpoints/cnn" / run / "best.pt", map_location="cpu", weights_only=True)
        m = build_model(arch_from_checkpoint(ckpt), len(ckpt["class_to_idx"]))
        m.load_state_dict(ckpt["state_dict"])
        models[run] = m.to(device).eval()
        class_maps.append(ckpt["class_to_idx"])
        temps[run] = float(ckpt.get("temperature", 1.0))
        release = ckpt["release_id"]
    if any(cm != class_maps[0] for cm in class_maps):
        raise SystemExit("the checkpoints have different class maps")
    class_to_idx = class_maps[0]

    if args.out and len(args.runs) != 1:
        raise SystemExit("--out takes exactly one run")
    manifest = args.manifest or ML / "data/processed/releases" / release / f"{args.split}.csv"
    with manifest.open(newline="") as f:
        rows = list(csv.DictReader(f))
    views = [f"{s}:{fl}" for s in args.sizes for fl in args.flips]
    out = {run: np.zeros((len(views), len(rows), len(class_to_idx)), dtype=np.float16) for run in args.runs}
    loader = torch.utils.data.DataLoader(MultiSize(rows, args.sizes), batch_size=args.batch_size, num_workers=args.workers, shuffle=False)
    start, done = time.time(), 0
    with torch.inference_mode():
        for batch, idx in loader:
            idx = idx.numpy()
            for si, x in enumerate(batch):
                x = x.to(device)
                for fi, fl in enumerate(args.flips):
                    xv = x if FLIPS[fl] is None else torch.flip(x, FLIPS[fl])
                    v = si * len(args.flips) + fi
                    for run, m in models.items():
                        out[run][v, idx] = m(xv).float().cpu().numpy().astype(np.float16)
            done += len(idx)
            if done % (args.batch_size * 20) < args.batch_size:
                rate = done / (time.time() - start)
                print(f"LOGITS {args.split} {done}/{len(rows)} {rate:.0f} img/s", flush=True)
    labels = np.array([class_to_idx[r["label"]] for r in rows], dtype=np.int16)
    for run in args.runs:
        target = args.out or ML / "checkpoints/cnn" / run / f"logits_{args.split}.npz"
        np.savez_compressed(target, logits=out[run], views=np.array(views), image_ids=np.array([r["image_id"] for r in rows]),
                            labels=labels, temperature=np.float32(temps[run]),
                            classes=np.array([c for c, _ in sorted(class_to_idx.items(), key=lambda kv: kv[1])]))
        print("wrote", target, out[run].shape, flush=True)
    print(f"done in {time.time() - start:.0f} s on {device}", flush=True)


if __name__ == "__main__":
    main()
