"""Backbone choices for the CNN, shared by training, scoring, prediction and review tools.

Every checkpoint written by train.py stores `architecture` ("torchvision.<name>"), and run.json stores `image_size`,
so any tool can rebuild the right network from a checkpoint. Checkpoints from the first run (efficientnet_b0) keep
loading unchanged.
"""
from __future__ import annotations
from torch import nn
from torchvision import models

# name -> (torchvision builder, weights enum name, recommended training image size)
ARCHS = {
    "efficientnet_b0": (models.efficientnet_b0, "EfficientNet_B0_Weights", 224),
    "efficientnet_b2": (models.efficientnet_b2, "EfficientNet_B2_Weights", 256),
    "efficientnet_v2_s": (models.efficientnet_v2_s, "EfficientNet_V2_S_Weights", 288),
    "convnext_tiny": (models.convnext_tiny, "ConvNeXt_Tiny_Weights", 224),
}


def arch_from_checkpoint(checkpoint: dict) -> str:
    name = str(checkpoint.get("architecture", "efficientnet_b0")).removeprefix("torchvision.")
    if name not in ARCHS:
        raise ValueError(f"unknown architecture {name!r}; known: {sorted(ARCHS)}")
    return name


def build_model(arch: str, num_classes: int, pretrained: bool = False) -> nn.Module:
    """ImageNet-pretrained (or random) backbone with a new `num_classes` output layer."""
    builder, weights_name, _ = ARCHS[arch]
    weights = getattr(models, weights_name).DEFAULT if pretrained else None
    model = builder(weights=weights)
    head = model.classifier[-1]
    model.classifier[-1] = nn.Linear(head.in_features, num_classes)
    return model


def classifier_out_features(model: nn.Module) -> int:
    return model.classifier[-1].out_features
