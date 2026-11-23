"""The WhatsApp / SMS message for an advisory. Built from the finished advisory so it always agrees with the screen."""
from __future__ import annotations

from typing import Any


def share_lines(adv: dict[str, Any], area_unit_word: str) -> list[str]:
    """English lines (camelCase advisory in). translate_texts() turns them into the farmer's language."""
    title = adv["cropName"] + (f" - {adv['diseaseName']}" if adv.get("diseaseName") else "")
    lines = [f"CropWise: {title}", adv["recommendationText"]]
    organic = [
        f"{a['name']}: {a['dose']['perArea']['value']:g} {a['dose']['perArea']['unit']} per {area_unit_word}"
        for a in adv["organic"]["agents"]
    ]
    if organic:
        lines.append("Organic: " + "; ".join(organic))
    chem = adv.get("chemical")
    if chem:
        d = chem["dose"]["perArea"]
        lines.append(
            f"Chemical: {chem['activeIngredient']}, {d['value']:g} {d['unit']} per {area_unit_word}. "
            f"Do not harvest for {chem['phiDays']} days after spraying."
        )
        lines.append("Wear gloves, a mask, goggles and full sleeves when you spray.")
    nxt = [s for s in adv["steps"] if s["dayOffset"] <= 7][:3]
    for s in nxt:
        when = "Today" if s["dayOffset"] == 0 else f"In {s['dayOffset']} days"
        lines.append(f"{when}: {s['title']}")
    lines.append(adv["disclaimer"])
    return lines
