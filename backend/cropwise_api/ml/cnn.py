"""CNN leaf adapter; the default remains the trained ConvNeXt-Tiny run."""
from pathlib import Path
from .torch_classifier import TorchLeafClassifier, pick_device

DEFAULT_RUN_ID = "d053c9012200c857_convnext_tiny"
SUPPORTED_ARCHS = {"efficientnet_b0", "efficientnet_b2", "efficientnet_v2_s", "convnext_tiny"}
IMAGE_SIZE = 224


def default_checkpoint(repo_root: Path) -> Path:
    return repo_root / "ml" / "checkpoints" / "cnn" / DEFAULT_RUN_ID / "best.pt"


class CnnLeafClassifier(TorchLeafClassifier):
    supported_archs = SUPPORTED_ARCHS
