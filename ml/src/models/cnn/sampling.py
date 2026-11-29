"""Per-epoch class-capped sampling (standard library only, so it can be tested without PyTorch)."""
from __future__ import annotations
import random
from collections import defaultdict


class ClassCappedSampler:
    """Each epoch yields at most `cap` randomly chosen images of every class, in random order.

    Large, already well-learned classes (e.g. 3,000+ PlantVillage images of one disease) stop dominating every epoch, so
    an epoch is shorter and the small classes get a larger share of it. The subset is redrawn each epoch, so every
    image is still used over a full run. Set `epoch` before iterating: the draw is deterministic in (seed, epoch), which
    keeps `--resume` reproducible. `cap <= 0` means no cap (a plain shuffle).

    `repeats` (optional, one integer per image) makes an image appear that many times in an epoch after the cap is
    applied. It is used to oversample the small real-world sets; each appearance gets its own random augmentation.
    The cap draws among images, so a repeated image counts once towards the cap.
    """

    def __init__(self, labels: list[str], cap: int, seed: int = 0, repeats: list[int] | None = None):
        self.cap, self.seed, self.epoch = cap, seed, 0
        if repeats is not None and (len(repeats) != len(labels) or min(repeats, default=1) < 1):
            raise ValueError("repeats needs one integer >= 1 per image")
        self.repeats = repeats
        self._by_class: dict[str, list[int]] = defaultdict(list)
        for index, label in enumerate(labels):
            self._by_class[label].append(index)
        self._total = len(labels)

    def _times(self, index: int) -> int:
        return 1 if self.repeats is None else self.repeats[index]

    def __len__(self) -> int:
        if self.cap <= 0:
            return sum(self._times(i) for indices in self._by_class.values() for i in indices)
        if self.repeats is None:
            return sum(min(len(v), self.cap) for v in self._by_class.values())
        # with repeats the length depends on which images the draw keeps; it is exact for the current epoch
        return len(list(iter(self)))

    def __iter__(self):
        rng = random.Random(self.seed * 1_000_003 + self.epoch)
        chosen: list[int] = []
        for label in sorted(self._by_class):  # sorted: the draw does not depend on dict order
            indices = self._by_class[label]
            chosen.extend(indices if self.cap <= 0 or len(indices) <= self.cap else rng.sample(indices, self.cap))
        chosen = [i for i in chosen for _ in range(self._times(i))]
        rng.shuffle(chosen)
        return iter(chosen)
