"""Architecture dispatch shared by CNN and ViT training and evaluation."""
from __future__ import annotations

from torch import nn
from torchvision import models

from .cnn.arch import ARCHS as CNN_ARCHS, build_model as build_cnn

# Pin the weight version rather than a DEFAULT alias that may change later.
VIT_ARCHS = {"vit_b_16": (models.vit_b_16, "ViT_B_16_Weights", 224)}
ARCHS = {**CNN_ARCHS, **VIT_ARCHS}


def model_family(arch: str) -> str:
    name = arch.removeprefix("torchvision.")
    if name in VIT_ARCHS:
        return "vit"
    if name in CNN_ARCHS:
        return "cnn"
    raise ValueError(f"Unknown architecture {arch!r}; known: {sorted(ARCHS)}")


def arch_from_checkpoint(checkpoint: dict) -> str:
    name = str(checkpoint.get("architecture", "efficientnet_b0")).removeprefix("torchvision.")
    model_family(name)
    return name


def build_model(arch: str, num_classes: int, pretrained: bool = False) -> nn.Module:
    if model_family(arch) == "cnn":
        return build_cnn(arch, num_classes, pretrained)
    model = models.vit_b_16(weights=models.ViT_B_16_Weights.IMAGENET1K_V1 if pretrained else None)
    model.heads.head = nn.Linear(model.heads.head.in_features, num_classes)
    return model


def classifier_head(model: nn.Module) -> nn.Module:
    return model.heads.head if hasattr(model, "heads") else model.classifier[-1]


def classifier_out_features(model: nn.Module) -> int:
    return classifier_head(model).out_features


def pretrained_weight_id(arch: str) -> str:
    if model_family(arch) == "vit":
        return "ViT_B_16_Weights.IMAGENET1K_V1"
    return f"{ARCHS[arch][1]}.DEFAULT"
