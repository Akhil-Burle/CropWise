"""Which pesticide is this? Matches the text on a pack label (read by OCR) or a typed product name to the
knowledge base, using the active ingredient and its strength, never a brand name.

The answer is one of:
  matched           the actives are exactly those of a product in chemicals.json (and the strength is the same or not shown)
  strength_differs  the same actives at a different strength: the pack label dose must be used, not ours
  banned            an active that may not be sold or used in India
  restricted        an active that may not be used on this crop
  not_listed        a known active the knowledge base has no checked advice for
  unreadable        no active ingredient could be found in the text

Banned and restricted actives are checked first, so a combination that contains one is never "matched".
"""
from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from .kb import DATA_DIR, KnowledgeBase, KnowledgeError, load as load_kb

#: an OCR'd word must be at least this close to an active's name to count (difflib ratio)
FUZZY_CUTOFF = 0.86
#: shortest name that may be matched fuzzily (short names are matched exactly)
FUZZY_MIN_LEN = 7
#: how far after the active's name its strength (e.g. "75% WP") may appear, in characters
STRENGTH_WINDOW = 28
_STRENGTH = re.compile(r"(\d{1,2}(?:\.\d{1,2})?)\s*(?:%|w/w|w/v|wp|wg|wdg|ec|sc|sl|dp|gr|cs|od|df)(?![a-z])")
VEGETABLE_KINDS = {"vegetable", "climber", "leafy"}


@dataclass(frozen=True)
class Products:
    actives: dict[str, dict[str, Any]]
    catalog: dict[str, dict[str, Any]]
    banned: dict[str, str]
    restricted: dict[str, dict[str, Any]]
    raw_eaten: frozenset[str]


@dataclass
class Found:
    active: str
    start: int
    strength: float | None = None


@dataclass
class Identified:
    status: str
    chemical_id: str | None = None
    actives: list[str] = field(default_factory=list)  # display names, in the order found
    strengths: list[float | None] = field(default_factory=list)
    note: str | None = None


def normalise(text: str) -> str:
    t = text.lower().replace("\n", " ")
    t = re.sub(r"[^a-z0-9%./+ ]+", " ", t)
    t = re.sub(r"(?<=[a-z])\.(?=[a-z])", "", t)  # "w.p." -> "wp"
    return re.sub(r"\s+", " ", t).strip()


def validate(p: Products, kb: KnowledgeBase) -> list[str]:
    problems: list[str] = []
    for aid, a in p.actives.items():
        if not a.get("name") or not a.get("names"):
            problems.append(f"products active {aid}: name and names are required")
    for cid, c in p.catalog.items():
        if cid not in kb.chemicals:
            problems.append(f"products catalog {cid}: not in chemicals.json")
        acts, strengths = c.get("actives") or [], c.get("strengths") or []
        if not acts or len(acts) != len(strengths):
            problems.append(f"products catalog {cid}: actives and strengths must be the same length")
        problems += [f"products catalog {cid}: unknown active {a!r}" for a in acts if a not in p.actives]
    problems += [f"products chemical {cid}: missing from the catalog" for cid in kb.chemicals if cid not in p.catalog]
    for section in ("banned", "restricted"):
        problems += [f"products {section} {a}: unknown active" for a in getattr(p, section) if a not in p.actives]
    for aid, r in p.restricted.items():
        crops = r.get("crops")
        if not r.get("note") or not (crops in ("vegetables", "raw", "all") or (isinstance(crops, list) and all(c in kb.crops for c in crops))):
            problems.append(f"products restricted {aid}: needs a note and crops (vegetables, raw, all or a list of crop ids)")
    problems += [f"products rawEaten: unknown crop {c!r}" for c in p.raw_eaten if c not in kb.crops]
    return problems


@lru_cache(maxsize=1)
def load() -> Products:
    raw = json.loads((DATA_DIR / "products.json").read_text(encoding="utf-8"))
    p = Products(
        actives=raw["actives"], catalog=raw["catalog"], banned=raw["banned"], restricted=raw["restricted"],
        raw_eaten=frozenset(raw.get("rawEaten", [])),
    )
    problems = validate(p, load_kb())
    if problems:
        raise KnowledgeError(problems)
    return p


def _find(text: str, p: Products) -> list[Found]:
    """Every active named in the (normalised) text, with the strength printed right after it."""
    tokens = [(m.group(), m.start()) for m in re.finditer(r"[a-z]+", text)]
    hits: dict[str, Found] = {}
    for aid, a in p.actives.items():
        best: int | None = None
        for name in a["names"]:
            m = re.search(rf"(?<![a-z]){re.escape(name)}(?![a-z])", text)
            if m:
                best = m.start() if best is None else min(best, m.start())
                continue
            n_words = name.count(" ") + 1
            squeezed = name.replace(" ", "")
            if len(squeezed) < FUZZY_MIN_LEN:
                continue
            for i in range(len(tokens) - n_words + 1):
                window = "".join(t for t, _ in tokens[i : i + n_words])
                if difflib.SequenceMatcher(None, window, squeezed).ratio() >= FUZZY_CUTOFF:
                    best = tokens[i][1] if best is None else min(best, tokens[i][1])
                    break
        if best is not None:
            hits[aid] = Found(aid, best)
    # A longer name inside a shorter one ("metalaxyl m" also contains "metalaxyl") is one hit; "methyl parathion"
    # must not also count as "ethyl parathion".
    if "methyl_parathion" in hits:
        hits.pop("ethyl_parathion", None)
    found = sorted(hits.values(), key=lambda f: f.start)
    for f in found:
        m = _STRENGTH.search(text, f.start, f.start + len(p.actives[f.active]["names"][0]) + STRENGTH_WINDOW)
        if m:
            f.strength = float(m.group(1))
    return found


def _restricted_here(rule: dict[str, Any], crop_id: str | None, crop_kind: str | None, p: Products) -> bool:
    crops = rule["crops"]
    if crops == "all":
        return True
    if crop_id is None:
        return False
    if crops == "vegetables":
        return crop_kind in VEGETABLE_KINDS
    if crops == "raw":
        return crop_id in p.raw_eaten
    return crop_id in crops


def identify(text: str, crop_id: str | None = None, *, kb: KnowledgeBase | None = None, products: Products | None = None) -> Identified:
    kb = kb or load_kb()
    p = products or load()
    found = _find(normalise(text), p)
    if not found:
        return Identified("unreadable")
    names = [p.actives[f.active]["name"] for f in found]
    strengths = [f.strength for f in found]
    base = {"actives": names, "strengths": strengths}
    for f in found:
        if f.active in p.banned:
            return Identified("banned", note=f"{p.actives[f.active]['name']}: {p.banned[f.active]}", **base)
    crop_kind = (kb.crops.get(crop_id) or {}).get("kind") if crop_id else None
    for f in found:
        rule = p.restricted.get(f.active)
        if rule and _restricted_here(rule, crop_id, crop_kind, p):
            return Identified("restricted", note=rule["note"], **base)
    wanted = {f.active for f in found}
    for cid, c in p.catalog.items():
        if set(c["actives"]) != wanted:
            continue
        by_active = {f.active: f.strength for f in found}
        differs = any(by_active[a] is not None and abs(by_active[a] - s) > 0.05 for a, s in zip(c["actives"], c["strengths"]))
        return Identified("strength_differs" if differs else "matched", chemical_id=cid, **base)
    return Identified("not_listed", **base)


def match_name(product: str, *, kb: KnowledgeBase | None = None) -> str | None:
    """Chemical id for a product name written by the app or typed by the farmer, or None.
    The formulation text the app stores ("Mancozeb 75% WP (wettable powder)") matches exactly."""
    kb = kb or load_kb()
    for cid, c in kb.chemicals.items():
        if product.strip().lower() in (c["formulation"].lower(), c["active"].lower(), cid):
            return cid
    result = identify(product, kb=kb)
    return result.chemical_id if result.status in ("matched", "strength_differs") else None


def catalog(kb: KnowledgeBase | None = None) -> list[dict[str, Any]]:
    """The products the advice knows, for the app's product picker."""
    kb = kb or load_kb()
    return [
        {
            "id": cid,
            "name": c["formulation"],
            "active": c["active"],
            "family": c["family"],
            "resistance_code": c["resistanceCode"],
            "phi_days": int(c["phiDays"]),
            "toxicity": c["toxicity"],
        }
        for cid, c in kb.chemicals.items()
    ]
