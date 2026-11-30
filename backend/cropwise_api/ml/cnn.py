"""CNN leaf classifier (checkpoints written by ml/src/models/cnn/train.py; any backbone listed in ml/src/models/cnn/arch.py)."""

from __future__ import annotations

import threading
from pathlib import Path

from PIL import Image, ImageOps

from .base import MlError, ModelInfo

#: The model the app serves: run 3, ConvNeXt-Tiny trained with real-world photos (ml/results/CNN_TRAINING_LOG.md). Same default as
#: ml/src/models/cnn/predict.py. There is deliberately no fallback to run 1: if this checkpoint is missing the
#: API reports it instead of silently serving the older model.
DEFAULT_RUN_ID = "6c350e9162d24f3a_convnext_tiny"  # run 2, the previous model, is d053c9012200c857_convnext_tiny
SUPPORTED_ARCHS = {"efficientnet_b0", "efficientnet_b2", "efficientnet_v2_s", "convnext_tiny"}
IMAGE_SIZE = 224  # fallback for first-run checkpoints; newer ones store their own `image_size`


def default_checkpoint(repo_root: Path) -> Path:
    return repo_root / "ml" / "checkpoints" / "cnn" / DEFAULT_RUN_ID / "best.pt"


def pick_device(requested: str) -> str:
    import torch

    if requested != "auto":
        return requested
    if torch.cuda.is_available():
        return "cuda"
    if hasattr(torch, "xpu") and torch.xpu.is_available():
        return "xpu"
    return "cpu"


def center_crop_box(width: int, height: int, size: int) -> tuple[float, float, float, float]:
    """Where the model's view lies in the original photo: Resize(size + 32) on the shorter side, then CenterCrop(size).
    Returned as (x0, y0, x1, y1) in the photo's own pixels. Everything outside it is never seen by the model."""
    scale = min(width, height) / (size + 32)
    side = size * scale
    x0, y0 = (width - side) / 2, (height - side) / 2
    return (x0, y0, x0 + side, y0 + side)


def grad_cam(torch, model, x, class_index: int):
    """Grad-CAM (Selvaraju et al. 2017) of one class on the last feature map of a torchvision backbone
    (features -> avgpool -> classifier, true for the ConvNeXt and EfficientNet families used here).
    Returns an (h, w) float array in [0, 1], the same size as the model input, 1 where the class evidence is strongest."""
    import numpy as np
    from torch.nn import functional as F

    with torch.enable_grad():
        feats = model.features(x.requires_grad_(False))
        logits = model.classifier(model.avgpool(feats))
        (grad,) = torch.autograd.grad(logits[0, class_index], feats)
    weights = grad.mean(dim=(2, 3), keepdim=True)
    cam = F.relu((weights * feats).sum(dim=1, keepdim=True))
    cam = F.interpolate(cam, size=x.shape[-2:], mode="bilinear", align_corners=False)[0, 0].detach().cpu().numpy()
    peak = float(cam.max())
    return (cam / peak).astype(np.float32) if peak > 0 else np.zeros_like(cam, dtype=np.float32)


class CnnLeafClassifier:
    def __init__(self, checkpoint: Path, device: str = "cpu") -> None:
        import torch
        from torch import nn
        from torchvision import models, transforms

        if not checkpoint.is_file():
            raise MlError("SERVER", f"CNN checkpoint not found: {checkpoint}")

        self._torch = torch
        self._device = pick_device(device)
        ckpt = torch.load(checkpoint, map_location="cpu", weights_only=True)
        class_to_idx: dict[str, int] = ckpt["class_to_idx"]
        self._labels = [label for label, _ in sorted(class_to_idx.items(), key=lambda kv: kv[1])]

        arch = str(ckpt.get("architecture", "efficientnet_b0")).removeprefix("torchvision.")
        builder = getattr(models, arch, None)
        if arch not in SUPPORTED_ARCHS or builder is None:
            raise MlError("SERVER", f"Unsupported CNN architecture in checkpoint: {arch}")
        image_size = int(ckpt.get("image_size", IMAGE_SIZE))
        model = builder(weights=None)
        model.classifier[-1] = nn.Linear(model.classifier[-1].in_features, len(self._labels))
        model.load_state_dict(ckpt["state_dict"])
        self._temperature = float(ckpt.get("temperature", 1.0))  # fitted on validation by train.py; 1.0 for older checkpoints
        self._model = model.to(self._device).eval()

        # Identical to ml/src/models/cnn/predict.py so serving matches evaluation.
        self._transform = transforms.Compose(
            [
                transforms.Resize(image_size + 32),
                transforms.CenterCrop(image_size),
                transforms.ToTensor(),
                transforms.Normalize(mean=(0.485, 0.456, 0.406), std=(0.229, 0.224, 0.225)),
            ]
        )
        self._lock = threading.Lock()
        self.info = ModelInfo(
            model_id=arch,
            run_id=checkpoint.parent.name,
            device=self._device,
            num_classes=len(self._labels),
        )

    @property
    def labels(self) -> list[str]:
        return self._labels

    def predict(self, image: Image.Image) -> dict[str, float]:
        torch = self._torch
        rgb = ImageOps.exif_transpose(image).convert("RGB")
        batch = self._transform(rgb).unsqueeze(0).to(self._device)
        with self._lock, torch.inference_mode():
            probs = torch.softmax(self._model(batch) / self._temperature, dim=1)[0].cpu().tolist()
        return dict(zip(self._labels, probs))

    def attention(self, image: Image.Image, label: str):
        """(heatmap over the model's view, that view's box in the photo, photo size) for one class. See grad_cam()."""
        size = self._transform.transforms[1].size
        return _attention(self, image, self._model, self._transform, size, self._labels.index(label))


def _attention(owner, image: Image.Image, model, transform, size: int, class_index: int):
    torch = owner._torch
    rgb = ImageOps.exif_transpose(image).convert("RGB")
    x = transform(rgb).unsqueeze(0).to(owner._device)
    with owner._lock:
        heat = grad_cam(torch, model, x, class_index)
    return heat, center_crop_box(rgb.width, rgb.height, size), rgb.size


#: The served configuration, chosen on validation by ml/src/evaluation/ensemble.py (tracked in Git).
SERVING_CONFIG = "ml/configs/cnn_serving.json"


def default_serving_config(repo_root: Path) -> Path:
    return repo_root / SERVING_CONFIG


def _load_member(torch, models, nn, checkpoint: Path):
    if not checkpoint.is_file():
        raise MlError("SERVER", f"CNN checkpoint not found: {checkpoint}")
    ckpt = torch.load(checkpoint, map_location="cpu", weights_only=True)
    arch = str(ckpt.get("architecture", "efficientnet_b0")).removeprefix("torchvision.")
    builder = getattr(models, arch, None)
    if arch not in SUPPORTED_ARCHS or builder is None:
        raise MlError("SERVER", f"Unsupported CNN architecture in checkpoint: {arch}")
    labels = [label for label, _ in sorted(ckpt["class_to_idx"].items(), key=lambda kv: kv[1])]
    model = builder(weights=None)
    model.classifier[-1] = nn.Linear(model.classifier[-1].in_features, len(labels))
    model.load_state_dict(ckpt["state_dict"])
    return model, labels, float(ckpt.get("temperature", 1.0)), arch


class EnsembleLeafClassifier:
    """Several CNN checkpoints and test-time views averaged, exactly as ml/src/evaluation/ensemble.py scores them.

    The config names each member run, its weight and its views ("<size>:<flip>": Resize(size + 32),
    CenterCrop(size), optional left-right "h" / up-down "v" flip). Per member, the view probabilities (with the
    checkpoint's own temperature) are averaged; members are averaged by weight; classes of `excluded_crops` are
    dropped and the rest renormalised; then `temperature` is applied to the log of the result. `info.run_id` is the config name, which is the run the reliability table describes.
    """

    def __init__(self, config_path: Path, device: str = "cpu", checkpoints_root: Path | None = None) -> None:
        import json

        import torch
        from torch import nn
        from torchvision import models, transforms

        if not config_path.is_file():
            raise MlError("SERVER", f"CNN serving config not found: {config_path}")
        cfg = json.loads(config_path.read_text())
        root = checkpoints_root or config_path.resolve().parents[1] / "checkpoints" / "cnn"
        self._torch = torch
        self._device = pick_device(device)
        self._temperature = float(cfg.get("temperature", 1.0))
        total = sum(float(w) for w in cfg["weights"].values())
        self._members = []
        labels = None
        archs = []
        sizes: set[int] = set()
        for run, weight in cfg["weights"].items():
            model, member_labels, member_t, arch = _load_member(torch, models, nn, root / run / "best.pt")
            if labels is not None and member_labels != labels:
                raise MlError("SERVER", f"Ensemble member {run} has a different class list")
            labels = member_labels
            views = []
            for view in cfg["views"][run]:
                size, flip = view.split(":")
                if flip not in ("none", "h", "v", "hv"):
                    raise MlError("SERVER", f"Unknown view {view!r} in {config_path}")
                views.append((int(size), {"none": None, "h": [3], "v": [2], "hv": [2, 3]}[flip]))
                sizes.add(int(size))
            self._members.append((model.to(self._device).eval(), member_t, float(weight) / total, views))
            archs.append(arch)
        all_labels = labels or []
        # Crops the app does not offer (e.g. lemon, malabar spinach): their classes are removed and the remaining
        # probabilities renormalised, so they never appear in an answer or in /api/crops.
        excluded = set(cfg.get("excluded_crops") or [])
        self._keep = [i for i, label in enumerate(all_labels) if label.split("__")[0] not in excluded]
        self._labels = [all_labels[i] for i in self._keep]
        self._keep_index = torch.tensor(self._keep, dtype=torch.long, device=self._device)
        norm = transforms.Normalize(mean=(0.485, 0.456, 0.406), std=(0.229, 0.224, 0.225))
        self._transforms = {s: transforms.Compose([transforms.Resize(s + 32), transforms.CenterCrop(s), transforms.ToTensor(), norm]) for s in sizes}
        self._lock = threading.Lock()
        self.info = ModelInfo(
            # e.g. "convnext_tiny" (one model, flip-averaged) or "efficientnet_b0+convnext_tiny" (two models)
            model_id="+".join(archs),
            run_id=str(cfg["name"]),
            device=self._device,
            num_classes=len(self._labels),
        )

    @property
    def labels(self) -> list[str]:
        return self._labels

    def predict(self, image: Image.Image) -> dict[str, float]:
        torch = self._torch
        rgb = ImageOps.exif_transpose(image).convert("RGB")
        keep = self._keep_index
        with self._lock, torch.inference_mode():
            inputs = {s: tf(rgb).unsqueeze(0).to(self._device) for s, tf in self._transforms.items()}
            mixed = None
            for model, member_t, weight, views in self._members:
                # excluded classes are dropped from each view's logits before its softmax, as ensemble.py scores it
                probs = torch.stack([
                    torch.softmax(model(inputs[s] if dims is None else torch.flip(inputs[s], dims)).float()[:, keep] / member_t, dim=1)[0]
                    for s, dims in views
                ]).mean(0)
                mixed = probs * weight if mixed is None else mixed + probs * weight
            out = torch.softmax(torch.log(mixed.clamp_min(1e-12)) / self._temperature, dim=0).cpu().tolist()
        return dict(zip(self._labels, out))

    def attention(self, image: Image.Image, label: str):
        """Grad-CAM of the heaviest member on its first view, for one class (the same view the answer is mostly made of)."""
        model, _, _, views = max(self._members, key=lambda m: m[2])
        size = views[0][0]
        class_index = self._keep[self._labels.index(label)]  # an index into the full class list the member outputs
        return _attention(self, image, model, self._transforms[size], size, class_index)
