"""How far the leaf model can be trusted on each class, measured on validation photos.

The table (data/class_reliability.json) is written by ml/src/evaluation/reliability.py. It is a measurement, not
agronomic knowledge, so it lives apart from the knowledge base and is not edited by hand. It applies only to the
checkpoint it was measured on: ``lookup`` returns nothing when the diagnosis came from a different run, so a
retrained model is never judged with the old model's table (regenerate the table after training).

Tiers:  reliable -> no change;  moderate -> the engine never says "sure";  low -> the engine says "not sure"
even when the model is confident, because the model is often wrong when it names this class.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

log = logging.getLogger("cropwise.advisory")
DEFAULT_PATH = Path(__file__).parent / "data" / "class_reliability.json"
TIERS = ("reliable", "moderate", "low")


@dataclass(frozen=True)
class ClassReliability:
    label: str
    tier: str
    precision: float
    f1: float
    support: int


@dataclass(frozen=True)
class Reliability:
    run_id: str
    classes: dict[str, ClassReliability]

    def lookup(self, diag: dict[str, Any] | None) -> ClassReliability | None:
        """The rating of the class the model named, or None when there is nothing trustworthy to say."""
        if not diag or diag.get("runId") != self.run_id:
            return None
        crop, disease = diag.get("cropId"), diag.get("diseaseId")
        if not crop:
            return None
        if diag.get("isHealthy"):
            suffix = "healthy"
        elif disease and disease.startswith(crop + "_"):
            suffix = disease[len(crop) + 1 :]
        else:
            return None
        return self.classes.get(f"{crop}__leaf__{suffix}")


def parse(raw: dict[str, Any]) -> Reliability:
    classes = {}
    for label, v in raw["classes"].items():
        if v["tier"] not in TIERS:
            raise ValueError(f"{label}: unknown tier {v['tier']!r}")
        classes[label] = ClassReliability(label, v["tier"], float(v["precision"]), float(v["f1"]), int(v["support"]))
    return Reliability(run_id=str(raw["run_id"]), classes=classes)


@lru_cache(maxsize=1)
def load(path: Path = DEFAULT_PATH) -> Reliability | None:
    """None (and one log line) when no table is installed; the engine then behaves as before."""
    if not path.exists():
        log.info("No class reliability table at %s; advice uses model confidence only.", path)
        return None
    return parse(json.loads(path.read_text(encoding="utf-8")))
