"""Translate the standard advice sentences ahead of time, so the first farmer does not wait for them.

    cd backend
    CROPWISE_GEMINI_API_KEY=... ../ml/.venv/bin/python -m cropwise_api.advisory.prewarm --lang hi,kn

It builds an advisory for every disease in the knowledge base (a typical field, every spread answer) and
sends each distinct sentence through the same checked translation the API uses. Sentences that contain a
number tied to the farmer's own field (doses for their area) are translated when they are first needed.
Run it again after you edit the knowledge base: only new sentences are sent. ``--dry-run`` counts them.
"""
from __future__ import annotations

import argparse
import sys
from typing import Any

from ..config import get_settings
from . import engine
from .kb import KnowledgeBase, load
from .translate import LANG_NAMES, AdvisoryTranslator, build_translator, collect


def standard_sentences(kb: KnowledgeBase) -> list[str]:
    """Every distinct farmer-facing sentence the engine writes for a typical field."""
    found: set[str] = set()
    for disease_id, record in kb.diseases.items():
        crop = kb.crop_of_disease(disease_id)
        for spread in (None, "some", "most"):
            analysis: dict[str, Any] = {
                "id": "an_" + "0" * 32, "cropId": crop, "growthStage": "fruiting", "area": 1, "areaUnit": "acre", "saved": False,
                "soilConfirmed": False, "soil": None,
                "diagnosis": {
                    "cropId": crop, "diseaseId": disease_id, "name": record["name"], "isHealthy": False, "confidence": 0.95,
                    "confidenceThreshold": 0.7, "lowConfidence": False, "alternatives": [],
                },
            }
            adv = engine.build_advisory(analysis, area=1, area_unit="acre", spread=spread, kb=kb)
            found.update(s for _, s in collect(adv.model_dump(by_alias=True)))
    return sorted(found)


def prewarm(translator: AdvisoryTranslator, langs: list[str], kb: KnowledgeBase | None = None) -> dict[str, tuple[int, int]]:
    """Returns {lang: (translated or already cached, total)}."""
    kb = kb or load()
    sentences = standard_sentences(kb)
    result: dict[str, tuple[int, int]] = {}
    for lang in langs:
        probe = {"steps": [{"detail": s} for s in sentences]}
        out = translator.translate(probe, lang)
        done = sum(1 for before, after in zip(probe["steps"], out["steps"]) if before["detail"] != after["detail"])
        result[lang] = (done, len(sentences))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lang", default="hi,kn", help="comma-separated language codes (default: hi,kn)")
    parser.add_argument("--dry-run", action="store_true", help="only count the sentences")
    args = parser.parse_args(argv)
    langs = [x.strip() for x in args.lang.split(",") if x.strip()]
    unknown = [x for x in langs if x not in LANG_NAMES]
    if unknown:
        print(f"Unsupported language(s): {', '.join(unknown)}. Choose from {', '.join(sorted(LANG_NAMES))}.", file=sys.stderr)
        return 2
    kb = load()
    if args.dry_run:
        print(f"{len(standard_sentences(kb))} distinct sentences x {len(langs)} language(s)")
        return 0
    translator = build_translator(get_settings())
    if not translator.available:
        print("No Gemini key: set CROPWISE_GEMINI_API_KEY (and leave CROPWISE_TRANSLATE unset or 'auto').", file=sys.stderr)
        return 2
    for lang, (done, total) in prewarm(translator, langs, kb).items():
        print(f"{lang}: {done}/{total} sentences translated and checked ({total - done} kept in English)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
