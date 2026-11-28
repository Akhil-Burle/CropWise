"""Class weights for the training loss (standard library only, so it can be tested without PyTorch)."""
from __future__ import annotations

from collections import Counter


def class_weights(labels: list[str], class_names: list[str], mode: str, cap: int = 0) -> list[float] | None:
    """One weight per class, in class-index order, averaging 1.0.

    none          -> None (plain cross-entropy, the original behaviour)
    sqrt_inverse  -> proportional to 1/sqrt(images in the class). Small classes count more, but not so much
                     that a handful of photos dominate. Full inverse-frequency weighting is avoided on purpose:
                     some classes have under 30 training images.
    With cap > 0 the counts are min(count, cap): the number of images of each class that one epoch actually shows
    (see sampling.ClassCappedSampler), so rebalancing by sampling and by loss weight is not counted twice.
    """
    if mode == "none":
        return None
    if mode != "sqrt_inverse":
        raise ValueError(f"unknown class-weight mode {mode!r}")
    counts = Counter(labels)
    if cap > 0:
        counts = Counter({c: min(n, cap) for c, n in counts.items()})
    missing = [c for c in class_names if counts[c] == 0]
    if missing:
        raise ValueError(f"classes without training images: {missing[:3]}")
    raw = [counts[c] ** -0.5 for c in class_names]
    mean = sum(raw) / len(raw)
    return [w / mean for w in raw]
