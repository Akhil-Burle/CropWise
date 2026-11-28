"""ViT-B/16 adapter for the existing leaf diagnosis API (requires a trained checkpoint)."""
from pathlib import Path

from .torch_classifier import TorchLeafClassifier

DEFAULT_RUN_ID = "d053c9012200c857_vit_b_16"


def default_checkpoint(repo_root: Path) -> Path:
    return repo_root / "ml" / "checkpoints" / "vit" / DEFAULT_RUN_ID / "best.pt"


class VitLeafClassifier(TorchLeafClassifier):
    family = "ViT"
    supported_archs = {"vit_b_16"}
    # ViT checkpoints must identify their architecture; do not infer it from the configured adapter.
    default_arch = "missing"
