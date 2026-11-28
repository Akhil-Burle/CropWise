"""Thread-safe, checkpoint-only inference for torchvision leaf classifiers."""
from __future__ import annotations

import threading
from pathlib import Path
from PIL import Image, ImageOps
from .base import MlError, ModelInfo


def pick_device(requested: str) -> str:
    import torch

    if requested != "auto":
        return requested
    if torch.cuda.is_available():
        return "cuda"
    if hasattr(torch, "xpu") and torch.xpu.is_available():
        return "xpu"
    return "cpu"


class TorchLeafClassifier:
    family = "CNN"
    supported_archs = {"efficientnet_b0", "efficientnet_b2", "efficientnet_v2_s", "convnext_tiny"}
    default_arch = "efficientnet_b0"

    def __init__(self, checkpoint: Path, device: str = "cpu") -> None:
        import torch
        from torch import nn
        from torchvision import models, transforms

        if not checkpoint.is_file():
            raise MlError("SERVER", f"{self.family} checkpoint not found: {checkpoint}")

        self._torch = torch
        self._device = pick_device(device)
        ckpt = torch.load(checkpoint, map_location="cpu", weights_only=True)
        class_to_idx: dict[str, int] = ckpt["class_to_idx"]
        self._labels = [label for label, _ in sorted(class_to_idx.items(), key=lambda kv: kv[1])]

        arch = str(ckpt.get("architecture", self.default_arch)).removeprefix("torchvision.")
        builder = getattr(models, arch, None)
        if arch not in self.supported_archs or builder is None:
            raise MlError("SERVER", f"Unsupported {self.family} architecture in checkpoint: {arch}")
        image_size = int(ckpt.get("image_size", 224))
        if self.family == "ViT" and image_size != 224:
            raise MlError("SERVER", "ViT-B/16 checkpoint must use image_size=224")
        model = builder(weights=None)
        if hasattr(model, "heads"):
            model.heads.head = nn.Linear(model.heads.head.in_features, len(self._labels))
        else:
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
