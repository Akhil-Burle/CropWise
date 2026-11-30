"""The decision engine: diagnosis + soil + field details in, a complete advisory out.

Plain rules over the knowledge base (kb.py). No model writes any advice here, and nothing here
calls the network, so the same input always gives the same answer and every number can be traced:

    1. Gate     Is the diagnosis trustworthy? (confidence, close call between two problems, wrong crop)
    2. Look up  disease -> group -> organic agents, chemical options, cultural steps
    3. Filter   drop products that are not suitable for this crop (e.g. sulphur on gourds, mancozeb on guava),
                then use what the farmer told us: products already sprayed the season's maximum number of times,
                products whose waiting period runs past the planned harvest, and products that did not work are
                dropped; a product from the same resistance group as the last spray goes to the back; a product
                the farmer already has goes to the front when it fits
    4. Decide   recommendation + urgency from the kind of problem, how much of the field is hit, and whether an
                earlier spray worked
    5. Compute  doses for the field, tank mixes for the farmer's sprayer, harvest-safe date (including an earlier
                spray's waiting period), the earliest day for the next chemical spray, cost, soil fixes
    6. Write    headline, summary, next steps, plan notes, with the sentences from text.py

The result is in English. translate.py can turn it into another language afterwards.
"""
from __future__ import annotations

import math
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any

from . import text
from .kb import SPRAYABLE_VECTORS, KnowledgeBase, load, risky_groups
from .models import DualAdvisoryOut
from .reliability import ClassReliability, Reliability, load as load_reliability
from .units import (
    KNAPSACK_L,
    STAGE_WATER_FACTOR,
    dose_from_per_acre,
    per_unit_factor,
    quantity,
    round_money,
    tank_count,
    to_acres,
)

_DEFAULT = object()  # "use the installed reliability table"; pass None to switch the check off
SURE_AT = 0.85
CLOSE_CALL_MARGIN = 0.15
#: a spray in the history older than this is from an earlier season and does not count towards the limits
SEASON_DAYS = 120
#: how recent a spray must be to decide the next product's group, or to judge whether it worked
ROTATION_DAYS = 30
FOLLOW_UP_DAYS = 21
LABOUR_PER_SPRAY_ACRE = 450
PPE_SHARE_PER_ACRE = 150
ORGANIC_SPRAYS_COSTED = 3
MAX_AGENTS = 3

#: Names that keep their capital letter in the middle of a sentence.
PROPER_FIRST_WORDS = {
    "Fusarium", "Verticillium", "Sigatoka", "Cercospora", "Septoria", "Pestalotiopsis", "Cordana",
    "Isariopsis", "Begomovirus", "Papaya", "Esca",
}

HEALTHY_PRACTICES = [
    "Water at the base of the plants in the morning. Wet leaves overnight help diseases.",
    "Keep weeds down in the field and on the bunds. They hide insects and diseases.",
    "Clean your tools and wash your hands when you move from one plot to another.",
    "Give plants room, and prune crowded growth so air can pass through.",
    "Rotate with a different kind of crop each season so that diseases in the soil die out.",
]
HEALTHY_WATCH = [
    "Spots, yellowing or curling on new leaves",
    "Small insects on the underside of the leaves",
    "Plants that look different from their neighbours",
]
HEALTHY_CALL = ["Many plants show the same new sign within a few days", "You see webbing, white powder or sticky leaves"]

UNSURE_PRACTICES = [
    "Pick off the leaves that are worst hit and bury or burn them away from the field.",
    "Do not work in the field when the leaves are wet. Hands and tools carry diseases from plant to plant.",
    "Look under the leaves for small insects, mites or webbing. Many problems that look like a disease are insects.",
    "Water at the base of the plants in the morning and do not let water stand around the roots.",
    "Take clear photos of the whole plant, a close-up of a leaf and the underside of a leaf, to show your agriculture officer.",
]
UNSURE_WATCH = ["More plants showing the same signs", "Spots or curling reaching new leaves", "Insects under the leaves"]
UNSURE_CALL = ["You are still not sure what is wrong", "It is spreading to more plants", "Before you buy any pesticide"]


# ----------------------------------------------------------------------------- helpers


def sentence_case(name: str) -> str:
    first = name.split(" ", 1)[0].strip("(")
    return name if first in PROPER_FIRST_WORDS else name[:1].lower() + name[1:]


def humanize(slug: str) -> str:
    cleaned = slug.replace("_unspecified", "").replace("_", " ").strip()
    return cleaned[:1].upper() + cleaned[1:] if cleaned else slug


def _price(dose_value: float, dose_unit: str, price: dict[str, Any], litres: float | None) -> float:
    """Cost of one application on one acre. Foliar doses are per litre of spray water, soil doses per acre."""
    qty = dose_value * litres if litres is not None else dose_value
    if dose_unit in ("g", "ml"):
        qty /= 1000.0  # to kg or L, which is what prices are quoted in
    return qty * float(price["perUnit"])


def _tier(diag: dict[str, Any], close_call: bool) -> str:
    if diag.get("lowConfidence") or close_call:
        return "unsure"
    alts = diag.get("alternatives") or []
    margin = diag["confidence"] - (alts[0]["probability"] if alts else 0.0)
    return "sure" if diag["confidence"] >= SURE_AT and margin >= CLOSE_CALL_MARGIN else "likely"


def _group_of(kb: KnowledgeBase, disease_id: str | None) -> str | None:
    rec = kb.diseases.get(disease_id) if disease_id else None
    return rec["group"] if rec else None


# ----------------------------------------------------------------------------- the engine


def build_advisory(
    analysis: dict[str, Any],
    *,
    area: float,
    area_unit: str,
    spread: str | None = None,
    today: date | None = None,
    now: datetime | None = None,
    kb: KnowledgeBase | None = None,
    reliability: Reliability | None | object = _DEFAULT,
    harvest_in_days: int | None = None,
    sprays: list[dict[str, Any]] | None = None,
    tank_l: float | None = None,
    own_product: str | None = None,
    organic_only: bool = False,
    nearby: list[str] | None = None,
) -> DualAdvisoryOut:
    """``analysis`` is the rendered analysis (render.render_analysis): crop, stage, diagnosis, soil.

    What the farmer can add, all optional:
      harvest_in_days  days until the next picking; products whose waiting period is longer are not offered
      sprays           earlier sprays on this field: {chemical_id (None if not one of ours), kind
                       ("chemical"|"organic"), days_ago, outcome ("better"|"same"|"worse"|None)}
      tank_l           the farmer's sprayer tank size in litres (default: a 16 L knapsack)
      own_product      chemical id of a product the farmer already has (from the pack label or the list)
      organic_only     the farmer farms organically: no chemical product is shown
      nearby           what is near the field: "bees", "water", "livestock". Adds safety warnings, and puts a product
                       that is dangerous to bees or water life behind one that is not, when there is a choice

    ``inputs`` in the result lists every input above (and the ones from the photos and the soil card) and says which
    of them this advice used, so the app can show what the advice is based on.
    """
    kb = kb or load()
    sprays = sprays or []
    nearby_set = set(nearby or [])
    tank = float(tank_l) if tank_l else float(KNAPSACK_L)
    today = today or date.today()
    now = now or datetime.now(timezone.utc)
    acres = to_acres(area, area_unit)
    unit_factor = per_unit_factor(area_unit)
    stage = analysis["growthStage"]
    diag = analysis.get("diagnosis")
    has_leaf = diag is not None

    # ---- 1. Gate -------------------------------------------------------------------------
    selected_crop = analysis["cropId"]
    photo_crop = (diag or {}).get("cropId") or selected_crop
    mismatch = has_leaf and photo_crop != selected_crop
    crop_id = photo_crop if has_leaf else selected_crop
    fallback_crop = {"name": humanize(crop_id), "kind": "vegetable", "sprayLitresPerAcre": 200, "chemicalOk": True}
    crop = kb.crops.get(crop_id) or fallback_crop
    crop_name = crop["name"]
    selected_name = (kb.crops.get(selected_crop) or {"name": humanize(selected_crop)})["name"]

    healthy = bool(diag and diag.get("isHealthy"))
    disease_id = (diag or {}).get("diseaseId")
    disease = kb.diseases.get(disease_id) if disease_id else None
    # A problem the knowledge base has never heard of is treated as an unexplained symptom: no spray.
    group_id = disease["group"] if disease else ("symptom_only" if (has_leaf and not healthy) else None)
    group = kb.groups[group_id] if group_id else None
    disease_name = disease["name"] if disease else ((diag or {}).get("name") if (has_leaf and not healthy) else None)

    alts = (diag or {}).get("alternatives") or []
    alt_name = alt_prob = None
    close_call = False
    if alts:
        alt = alts[0]
        alt_name, alt_prob = alt["name"], alt["probability"]
        if diag["confidence"] - alt["probability"] < CLOSE_CALL_MARGIN:
            if healthy:
                close_call = alt.get("diseaseId") is not None  # healthy vs a disease
            else:
                # healthy vs this disease, or two problems that need different treatment
                close_call = alt.get("diseaseId") is None or _group_of(kb, alt.get("diseaseId")) != group_id
    tier = _tier(diag, close_call) if diag else None
    # The model can be confident and still often wrong about a particular class (measured on validation photos).
    table = load_reliability() if reliability is _DEFAULT else reliability
    rating: ClassReliability | None = table.lookup(diag) if (table and diag) else None
    weak_class = False
    if tier and rating:
        if rating.tier == "low" and tier != "unsure":
            tier, weak_class = "unsure", True
        elif rating.tier == "moderate" and tier == "sure":
            tier = "likely"
    # Several photos of the same problem that point to different answers: never "sure".
    photos = int((diag or {}).get("photoCount") or 1)
    photos_disagree = photos > 1 and (diag or {}).get("photosAgree") is False
    if tier == "sure" and photos_disagree:
        tier = "likely"
    low_confidence = tier == "unsure"
    effectively_healthy = healthy and not low_confidence
    trusted = has_leaf and not low_confidence and not mismatch  # the diagnosis can drive advice

    # ---- 2/3. Look up and filter ----------------------------------------------------------
    kind = group["kind"] if group else None
    needs_expert = bool(group and group.get("needsExpert")) and trusted
    fast = bool(group and group.get("fast"))
    recheck = int(group["recheckDays"]) if group else 14

    chem_reason: str | None = None
    chem_candidates: list[str] = []
    if not has_leaf:
        chem_reason = "no_diagnosis"
    elif effectively_healthy:
        chem_reason = "healthy"
    elif not trusted:
        chem_reason = "low_confidence"
    elif not crop.get("chemicalOk", True):
        chem_reason = "no_protocol"
    group_chems: list[str] = []
    if chem_reason is None and group is not None:
        virus_blocked = kind == "viral" and (disease or {}).get("vector") not in SPRAYABLE_VECTORS
        group_chems = [] if virus_blocked else list(group.get("chemical", []))
        for cid in group_chems:
            c = kb.chemicals[cid]
            if crop_id in c.get("avoidCrops", []):
                continue
            if c.get("onlyKinds") and crop.get("kind") not in c["onlyKinds"]:
                continue
            chem_candidates.append(cid)
        if not chem_candidates:
            chem_reason = "no_cure" if virus_blocked else (group.get("chemicalReason") or "no_protocol")
    crop_ok = list(chem_candidates)
    pre_reason = chem_reason

    # ---- 3b. What the farmer told us: earlier sprays, the next picking, a product at home ---------
    def code(cid: str) -> set[str]:
        return risky_groups(kb.chemicals[cid]["resistanceCode"])

    in_season = [h for h in sprays if 0 <= int(h.get("days_ago", -1)) <= SEASON_DAYS]
    chem_sprays = [h for h in in_season if h.get("kind") == "chemical" and h.get("chemical_id") in kb.chemicals]
    last_chem = min(chem_sprays, key=lambda h: h["days_ago"]) if chem_sprays else None
    uses = Counter(h["chemical_id"] for h in chem_sprays)
    failed = [h for h in in_season if h.get("outcome") in ("same", "worse") and h["days_ago"] <= FOLLOW_UP_DAYS]
    failed_ids = {h["chemical_id"] for h in failed if h.get("chemical_id") in kb.chemicals}
    failed_groups = set().union(*(code(cid) for cid in failed_ids)) if failed_ids else set()
    organic_failed = any(h.get("kind") == "organic" for h in failed)
    chem_failed = bool(failed_ids) or any(h.get("kind") == "chemical" for h in failed)
    last_groups = code(last_chem["chemical_id"]) if last_chem and last_chem["days_ago"] <= ROTATION_DAYS else set()
    # days until the next chemical spray may go on: the last product's spray interval, counted from when it was sprayed
    wait_days = max(0, int(kb.chemicals[last_chem["chemical_id"]]["intervalDays"]) - int(last_chem["days_ago"])) if last_chem else 0

    removed: dict[str, str] = {}  # chemical id -> why it is not offered this time
    kept: list[str] = []
    for cid in chem_candidates:
        c = kb.chemicals[cid]
        if uses[cid] >= int(c["maxSprays"]):
            removed[cid] = "season_limit"
        elif cid in failed_ids or code(cid) & failed_groups:
            removed[cid] = "not_working"
        elif harvest_in_days is not None and wait_days + int(c["phiDays"]) > harvest_in_days:
            removed[cid] = "harvest_soon"
        else:
            kept.append(cid)
    def hazards(cid: str) -> set[str]:
        return {h for h in kb.chemicals[cid].get("hazards", []) if h in nearby_set}

    first_before = kept[0] if kept else None
    # stable: a product dangerous to what is near the field goes last, then one from the same group as the last spray
    kept.sort(key=lambda cid: (len(hazards(cid)), bool(code(cid) & last_groups)))
    hazard_swap = (first_before, kept[0]) if kept and kept[0] != first_before and len(hazards(first_before)) > len(hazards(kept[0])) else None
    rotated = bool(last_groups) and bool(crop_ok) and crop_ok[0] in kept and kept[0] != crop_ok[0] and bool(code(crop_ok[0]) & last_groups)
    organic_blocked = bool(organic_only and chem_candidates)  # a chemical would have been offered
    if organic_blocked:
        chem_reason, kept = "organic_only", []
    elif chem_candidates and not kept:
        # the reason the farmer can act on first: picking can wait, a failed product and the season limit cannot
        reasons = set(removed.values())
        chem_reason = next(r for r in ("harvest_soon", "not_working", "season_limit") if r in reasons)
    chem_candidates = kept

    own_status: str | None = None
    if own_product:
        if own_product not in kb.chemicals:
            own_status = "unknown"
        elif pre_reason == "healthy":
            own_status = "not_needed"
        elif pre_reason in ("low_confidence", "no_diagnosis"):
            own_status = "not_sure"
        elif pre_reason == "no_protocol" and not crop.get("chemicalOk", True):
            own_status = "not_for_crop"
        elif organic_only:
            own_status = "organic_only"
        elif own_product not in group_chems:
            own_status = "not_for_problem"
        elif own_product not in crop_ok:
            own_status = "not_for_crop"
        elif own_product in removed:
            own_status = removed[own_product]
        elif code(own_product) & last_groups and any(not code(c) & last_groups for c in kept):
            own_status = "repeat_group"
        else:
            own_status = "use_it"
            kept.remove(own_product)
            kept.insert(0, own_product)
    vector_chem = bool(chem_candidates and group and (kind == "viral" or group.get("vectorChem")))

    # ---- 4. Decide ------------------------------------------------------------------------
    if not has_leaf:
        rec = "soil_only"
    elif effectively_healthy:
        rec = "monitor"
    elif not trusted or needs_expert:
        rec = "see_expert"
    elif kind == "viral":
        rec = "remove_and_protect"
    elif kind in ("deficiency", "symptom"):
        rec = "investigate"
    elif spread == "most":
        rec = "chemical_advised" if chem_candidates else "combined"
    elif spread == "some" or fast:
        rec = "combined"
    else:
        rec = "organic_first"
    escalated = rec == "organic_first" and organic_failed
    if escalated:
        rec = "combined"  # the organic spray was tried and did not stop it: do not wait again

    if rec == "monitor":
        urgency = "none"
    elif rec in ("combined", "chemical_advised"):
        urgency = "high"
    elif rec == "remove_and_protect":
        urgency = "high" if spread in ("some", "most") else "medium"
    elif rec == "see_expert":
        urgency = "high" if needs_expert else "medium"
    elif rec == "organic_first":
        urgency = "medium"
    else:  # soil_only, investigate
        urgency = "low"

    # ---- 5. Compute -----------------------------------------------------------------------
    volume = float(crop["sprayLitresPerAcre"]) * STAGE_WATER_FACTOR.get(stage, 1.0)

    agent_specs: list[tuple[str, dict[str, Any]]] = []
    if trusted and group and not effectively_healthy:
        agent_specs = [(a, kb.agents[a]) for a in group.get("organic", []) if crop_id not in kb.agents[a].get("avoidCrops", [])]
        agent_specs = agent_specs[:MAX_AGENTS]
    # When we are not sure what the problem is, no product is listed: the advice is to ask first.
    agents = []
    for aid, spec in agent_specs:
        per_acre = spec["dose"]["value"] * volume if spec["mode"] == "foliar" else spec["dose"]["value"]
        agents.append(
            {
                "id": aid,
                "name": spec["name"],
                "type": spec["type"],
                "dose": dose_from_per_acre(per_acre, spec["dose"]["unit"], area, area_unit),
                "method": spec["method"],
                "timing": spec["timing"].rstrip("."),
                "frequency": spec["frequency"].rstrip("."),
            }
        )
    foliar_agents = [(aid, s) for aid, s in agent_specs if s["mode"] == "foliar"]
    agent_interval = int(foliar_agents[0][1]["intervalDays"]) if foliar_agents else 0

    chemical: dict[str, Any] | None = None
    chem_cost: dict[str, Any] | None = None
    chem_spec: dict[str, Any] | None = None
    safe_date: str | None = None
    wait_until: str | None = None
    # An earlier spray whose waiting period is still running pushes the safe-to-pick day out too.
    earlier_safe = max(
        (today + timedelta(days=int(kb.chemicals[h["chemical_id"]]["phiDays"]) - int(h["days_ago"])) for h in chem_sprays),
        default=None,
    )
    if earlier_safe is not None and earlier_safe <= today:
        earlier_safe = None
    if chem_candidates and group:
        chem_spec = kb.chemicals[chem_candidates[0]]
        per_l = chem_spec["dosePerL"]
        new_safe = today + timedelta(days=int(chem_spec["phiDays"]))
        if wait_days > 0:
            wait_until = (today + timedelta(days=wait_days)).isoformat()
            new_safe = today + timedelta(days=wait_days + int(chem_spec["phiDays"]))  # sprayed on the first allowed day
        safe_date = max(new_safe, earlier_safe or new_safe).isoformat()
        label, description = text.TOXICITY[chem_spec["toxicity"]]
        warnings = list(text.WARNINGS)
        if stage == "fruiting":
            warnings.insert(0, text.pick_ripe_warning())
        near_warnings = text.nearby_warnings(nearby_set, chem_spec["active"], set(chem_spec.get("hazards", [])), float(chem_spec["reentryHours"]), int(chem_spec["phiDays"]))
        warnings = [*near_warnings, *warnings]
        rotation = None
        if len(chem_candidates) > 1:
            rotation = text.rotation_note(kb.chemicals[chem_candidates[1]]["active"], chem_spec["family"])
        chemical = {
            "product_name": None,
            "active_ingredient": chem_spec["active"],
            "formulation": chem_spec["formulation"],
            "dose": dose_from_per_acre(per_l["value"] * volume, per_l["unit"], area, area_unit),
            "water": dose_from_per_acre(volume, "L", area, area_unit),
            "tank": {
                "tank_size_l": tank,
                "tank_count": tank_count(volume * acres, tank),
                "dose_per_tank": quantity(per_l["value"] * tank, per_l["unit"]),
            },
            "toxicity": {"toxicity_class": chem_spec["toxicity"], "label": label, "description": description},
            "phi_days": int(chem_spec["phiDays"]),
            "reentry_hours": float(chem_spec["reentryHours"]),
            "spray_timing": chem_spec["timing"],
            "max_applications": int(chem_spec["maxSprays"]),
            "interval_days": int(chem_spec["intervalDays"]),
            "ppe": [{"id": p, "label": text.PPE_LABELS[p], "icon": p, "required": True} for p in text.PPE_ALL],
            "storage": text.STORAGE,
            "disposal": text.DISPOSAL,
            "first_aid": text.FIRST_AID,
            "warnings": warnings,
            "compliance_note": text.compliance_note(sentence_case(crop_name)),
            "rotation_note": rotation,
            "requires_acknowledgement": True,
            "safe_harvest_date": safe_date,
            "why": text.chem_why(chem_spec["active"], group["label"], chem_spec["family"], vector_chem),
            "nearby_warnings": near_warnings,
            "resistance_code": chem_spec["resistanceCode"],
            "wait_until": wait_until,
        }
        sprays = min(int(chem_spec["maxSprays"]), 3)
        lines = [
            (f"Product ({sprays} sprays)", _price(per_l["value"], per_l["unit"], chem_spec["price"], volume) * sprays),
            ("Spraying labour", LABOUR_PER_SPRAY_ACRE * sprays),
            ("Protective gear (share per acre)", PPE_SHARE_PER_ACRE),
        ]
        per_acre_total = sum(v for _, v in lines)
        chem_cost = {
            "per_area": round_money(per_acre_total * unit_factor),
            "total": round_money(per_acre_total * acres),
            "lines": [{"label": k, "amount": round_money(v * acres)} for k, v in lines],
        }

    # organic cost: the first foliar option sprayed 3 times, and every soil option once
    org_lines: list[tuple[str, float]] = []
    if foliar_agents:
        spec = foliar_agents[0][1]
        org_lines.append((f"{spec['name']} ({ORGANIC_SPRAYS_COSTED} sprays)", _price(spec["dose"]["value"], spec["dose"]["unit"], spec["price"], volume) * ORGANIC_SPRAYS_COSTED))
        org_lines.append(("Spraying labour", LABOUR_PER_SPRAY_ACRE * ORGANIC_SPRAYS_COSTED))
    for _, spec in agent_specs:
        if spec["mode"] == "soil":
            org_lines.append((spec["name"], _price(spec["dose"]["value"], spec["dose"]["unit"], spec["price"], None)))
    org_per_acre = sum(v for _, v in org_lines)

    # soil: only values the farmer has confirmed are used for advice
    soil_confirmed = bool(analysis.get("soilConfirmed"))
    soil = analysis.get("soil")
    statuses: dict[str, tuple[float, str]] = {}
    if soil and soil_confirmed:
        for v in soil["values"]:
            if v.get("value") is not None and v.get("status"):
                statuses[v["key"]] = (v["value"], v["status"])
    deviations = {k: s for k, (_, s) in statuses.items() if s in ("deficient", "excess")}
    amendment_specs = [m for m in kb.amendments if deviations.get(m["nutrient"]) == m["when"]]
    amendments = [
        {
            "id": m["id"],
            "nutrient": m["nutrient"],
            "nutrient_status": m["when"],
            "product": m["product"],
            "dose": dose_from_per_acre(m["perAcre"], m["unit"], area, area_unit),
            "timing": m["timing"],
            "note": m["note"],
        }
        for m in amendment_specs
    ]
    amendment_total = round_money(sum(m.get("costPerAcre", 0) for m in amendment_specs) * acres)

    # practices, traps, companions, recipes, what to watch
    cultural: list[str]
    traps: list[dict[str, Any]] = []
    companions: list[dict[str, str]] = []
    recipes: list[dict[str, Any]] = []
    if effectively_healthy:
        cultural, watch, call_expert = list(HEALTHY_PRACTICES), list(HEALTHY_WATCH), list(HEALTHY_CALL)
    elif trusted and group:
        extra = list((disease or {}).get("extraCultural", []))
        cultural = [c.replace("{crop}", sentence_case(crop_name)) for c in extra + list(group["cultural"])]
        watch, call_expert = list(group["watch"]), list(group["callExpert"])
        for t in (disease or {}).get("traps") or group.get("traps", []):
            traps.append({"name": t["name"], "detail": t["detail"], "per_area": {"value": math.ceil(t["perAcre"] * acres), "unit": t["unit"]}})
        companions = list(group.get("companions", []))
        used = {aid for aid, _ in agent_specs}
        for rid in group.get("recipes", []):
            if rid in used or rid == "jeevamrut":  # a recipe is shown only when the product it makes is on the list
                recipes.append(_recipe(kb, rid))
    elif has_leaf:
        cultural, watch, call_expert = list(UNSURE_PRACTICES), list(UNSURE_WATCH), list(UNSURE_CALL)
    else:
        cultural, watch, call_expert = [], [], []

    # ---- 6. Write -------------------------------------------------------------------------
    sn = sentence_case(disease_name) if disease_name else None
    if sn and sn.endswith("virus") and sn.startswith(sentence_case(crop_name).split(" ")[0] + " "):
        sn = sn.split(" ", 1)[1]  # "Your tomato has mosaic virus", not "has tomato mosaic virus"
    head = text.headline(
        crop=sentence_case(selected_name), disease=sn, healthy=healthy, tier=tier,
        mismatch=sentence_case(crop_name) if mismatch else None, has_leaf=has_leaf,
    )
    summ = text.summary(
        crop=sentence_case(selected_name), disease=disease_name, group_label=group["label"] if group else None,
        what=group["what"] if group else None, healthy=healthy, tier=tier,
        mismatch=sentence_case(crop_name) if mismatch else None, has_leaf=has_leaf, weak_class=weak_class,
    )
    rec_text = text.recommendation_text(rec, recheck=recheck, has_chem=bool(chem_candidates), fast=fast, needs_expert=needs_expert, mismatch=bool(mismatch))

    first_step = (group["cultural"][0].replace("{crop}", sentence_case(crop_name)) if (trusted and group and not effectively_healthy) else (cultural[0] if cultural else ""))
    agent_line = next_agent = None
    if agents:
        a0 = agents[0]
        agent_line = f"Use {a0['name']}: {_fmt_q(a0['dose']['total'])} for your {_fmt_area(area, area_unit)}. {a0['timing']}."
        if len(agent_specs) > 1 and agent_specs[1][1]["mode"] == "foliar":
            next_agent = agents[1]["name"]
    step_list = text.steps(
        rec,
        first_cultural=first_step,
        agent_line=agent_line,
        next_agent=next_agent,
        agent_interval=agent_interval,
        chem_active=chem_spec["active"] if chem_spec else None,
        chem_interval=int(chem_spec["intervalDays"]) if chem_spec else None,
        chem_max=int(chem_spec["maxSprays"]) if chem_spec else None,
        chem_phi=int(chem_spec["phiDays"]) if chem_spec else None,
        # "if you spray today, safe from…" is wrong when the next chemical spray has to wait; that step says when
        safe_date=_nice_date(safe_date) if (safe_date and not wait_until) else None,
        recheck=recheck,
        fruiting=stage == "fruiting",
        fast=fast,
        soil_confirmed=soil_confirmed,
        has_soil_card=bool(soil),
        watch=watch,
        vector_chem=vector_chem,
        needs_expert=needs_expert,
        cultural_last=cultural[-1] if cultural else None,
        has_traps=bool(traps),
    )
    # ---- what the farmer told us, in plain sentences (shown under the main advice) ------------
    notes: list[str] = []
    history_rationale: list[dict[str, str]] = []

    def note(title: str, sentence: str) -> None:
        notes.append(sentence)
        history_rationale.append({"source": "history", "title": title, "detail": sentence})

    def active_of(cid: str) -> str:
        return kb.chemicals[cid]["active"]

    if own_status:
        name = active_of(own_product) if own_product in kb.chemicals else "This product"
        phi = int(kb.chemicals[own_product]["phiDays"]) if own_product in kb.chemicals else None
        note("Your product", text.own_product_message(own_status, name=name, crop=sentence_case(crop_name), phi_days=phi))
    if organic_failed and escalated:
        note("Earlier organic spray", text.note_organic_failed())
    if chem_failed and trusted and group and not effectively_healthy and own_status != "not_working":
        names = ", ".join(sorted({active_of(c) for c in failed_ids})) or "a chemical spray"
        note("Earlier chemical spray", text.note_chemical_failed(names))
        call_expert = [text.CALL_AFTER_FAILED, *call_expert]
    if organic_blocked:
        note("Organic only", text.note_organic_only())
    if hazard_swap and chem_spec:
        what = " and ".join(w for w, key in (("Bees are", "bees"), ("Water is", "water")) if key in nearby_set and key in hazard_swap_keys(kb, hazard_swap[0]))
        note("Safer for what is near", text.note_hazard_swap(what, chem_spec["active"], active_of(hazard_swap[0])))
    for cid, why in removed.items():
        if why == "season_limit" and cid != own_product and not organic_only:
            note("Season limit", text.note_season_limit(active_of(cid), uses[cid]))
    if harvest_in_days is not None and trusted and crop_ok:
        if chem_spec:
            note("Next picking", text.note_harvest_fits(harvest_in_days, chem_spec["active"], int(chem_spec["phiDays"]), wait_days))
        elif chem_reason == "harvest_soon":
            note("Next picking", text.note_harvest_blocks(harvest_in_days))
    if rotated and chem_spec and last_chem:
        note("Change of product group", text.note_rotated(active_of(last_chem["chemical_id"]), int(last_chem["days_ago"]), chem_spec["active"]))
    if wait_until and last_chem:
        note("Earliest next chemical spray", text.note_wait(active_of(last_chem["chemical_id"]), int(last_chem["days_ago"]), _nice_date(wait_until)))
        days = (date.fromisoformat(wait_until) - today).days
        step_list.append({"when": text.when_for(days), "day_offset": days, "title": "Earliest day for a chemical spray",
                          "detail": f"Your last chemical spray was {text.days_word(int(last_chem['days_ago']))} ago. Use the organic option until {_nice_date(wait_until)}, then the chemical option if it is still spreading."})
    if earlier_safe is not None:
        note("Earlier spray still in its waiting period", text.note_earlier_phi(_nice_date(earlier_safe.isoformat())))
    if photos_disagree:
        note("Your photos", text.note_photos_disagree(photos))

    if soil and not soil_confirmed:
        step_list.append({"when": "today", "day_offset": 0, "title": "Confirm your soil values", "detail": "You added a soil report, but you have not confirmed the values yet. Confirm them to get soil advice for your field."})
    if any(a["dose"]["per_area"]["value"] > 0 for a in amendments):
        step_list.append({"when": "ongoing", "day_offset": 30, "title": "Fix the soil before the next crop", "detail": "Follow the soil advice shown above. Soil fixes work slowly, so start them after this harvest."})
    step_list.sort(key=lambda s: s["day_offset"])

    rationale = _rationale(
        diag=diag, tier=tier, healthy=healthy, effectively_healthy=effectively_healthy, disease_name=disease_name,
        alt_name=alt_name, alt_prob=alt_prob, close_call=close_call, mismatch=bool(mismatch), selected_name=selected_name,
        crop_name=crop_name, spread=spread, rec=rec, group=group if trusted else None, statuses=statuses,
        deviations=deviations, amendment_specs=amendment_specs, stage=stage, volume=volume,
        pick_first=stage == "fruiting" and bool(chem_candidates), has_leaf=has_leaf,
        rating=rating, weak_class=weak_class, crop_label=sentence_case(selected_name),
    ) + history_rationale

    reviewed = kb.is_reviewed()
    advisory = {
        "id": f"adv-{analysis['id']}",
        "analysis_id": analysis["id"],
        "crop_name": selected_name,
        "disease_name": None if (effectively_healthy or not disease_name) else disease_name,
        "is_healthy": effectively_healthy,
        "low_confidence": low_confidence,
        "area": area,
        "area_unit": area_unit,
        "chemical": chemical,
        "chemical_unavailable_reason": None if chemical else (chem_reason or "no_protocol"),
        "organic": {
            "agents": agents,
            "effectiveness": {
                "relative_pct": 0,
                "onset_days": float(group["onsetDays"]) if (group and trusted) else 0,
                "note": group["organicNote"] if (group and trusted and not effectively_healthy) else "A healthy crop needs no treatment. The steps below keep it that way." if effectively_healthy else "Wait until you know what the problem is before you treat it.",
            },
            "recipes": recipes,
            "traps": traps,
            "companion_crops": companions,
            "amendments": amendments,
            "cultural_practices": cultural,
            "usage": text.organic_usage(len(foliar_agents)),
        },
        "cost": {
            "currency": "INR",
            "chemical": chem_cost,
            "organic": {
                "per_area": round_money(org_per_acre * unit_factor),
                "total": round_money(org_per_acre * acres),
                "lines": [{"label": k, "amount": round_money(v * acres)} for k, v in org_lines],
            },
            "note": text.cost_note(amendment_total, soil_confirmed),
        },
        "rationale": rationale,
        "disclaimer": text.disclaimer(kb.sources.get("reviewedBy") if reviewed else None, kb.sources.get("reviewedOn") if reviewed else None),
        "saved": bool(analysis.get("saved")),
        "generated_at": now.isoformat(timespec="seconds"),
        "content_lang": "en",
        "headline": head,
        "summary": summ,
        "how_it_spreads": group["spread"] if (group and trusted and not effectively_healthy) else None,
        "recommendation": rec,
        "recommendation_text": rec_text,
        "urgency": urgency,
        "confidence_tier": tier,
        "spread": spread,
        "steps": step_list,
        "watch_for": watch,
        "call_expert_if": call_expert,
        "knowledge": {
            "status": "reviewed" if reviewed else "draft",
            "reviewed_by": kb.sources.get("reviewedBy"),
            "reviewed_on": kb.sources.get("reviewedOn"),
            "sources": kb.sources["sources"],
        },
        "chemical_note": _chem_note(chem_reason, chemical, crop, sentence_case(crop_name), sn),
        "plan_notes": notes,
        "harvest_in_days": harvest_in_days,
        "own_product": {
            "chemical_id": own_product if own_product in kb.chemicals else None,
            "name": kb.chemicals[own_product]["formulation"] if own_product in kb.chemicals else None,
            "status": own_status,
            "message": notes[0],
        } if own_status else None,
        "sprays_used": len(in_season),
        "inputs": [
            {"id": "crop", "used": True, "value": selected_name},
            {"id": "stage", "used": True, "value": stage},
            {"id": "area", "used": True, "value": None},
            {"id": "leaf_photo", "used": has_leaf, "value": str(photos) if has_leaf else None},
            {"id": "spread", "used": spread is not None, "value": spread},
            {"id": "soil", "used": bool(soil and soil_confirmed), "value": None if not soil else ("confirmed" if soil_confirmed else "unconfirmed")},
            {"id": "sprays", "used": bool(in_season), "value": str(len(in_season)) if in_season else None},
            {"id": "harvest", "used": harvest_in_days is not None, "value": None if harvest_in_days is None else str(harvest_in_days)},
            {"id": "own_product", "used": bool(own_status), "value": active_of(own_product) if own_status and own_product in kb.chemicals else None},
            {"id": "tank", "used": tank_l is not None, "value": None if tank_l is None else f"{tank:g}"},
            {"id": "organic_only", "used": bool(organic_only), "value": "on" if organic_only else None},
            {"id": "nearby", "used": bool(nearby_set), "value": ",".join(sorted(nearby_set)) or None},
        ],
    }
    return DualAdvisoryOut.model_validate(advisory)


# ----------------------------------------------------------------------------- pieces


def _rationale(*, diag, tier, healthy, effectively_healthy, disease_name, alt_name, alt_prob, close_call, mismatch,
               selected_name, crop_name, spread, rec, group, statuses, deviations, amendment_specs, stage, volume,
               pick_first, has_leaf, rating=None, weak_class=False, crop_label="") -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if diag:
        name = "a healthy leaf" if healthy else (disease_name or diag.get("name") or "an unknown problem")
        out.append({
            "source": "diagnosis",
            "title": "Healthy leaf" if healthy else (disease_name or "Diagnosis"),
            "detail": text.rationale_diagnosis(name=name, confidence=diag["confidence"], tier=tier or "likely", alt=alt_name, alt_prob=alt_prob, weak_class=weak_class),
        })
        if rating and rating.tier != "reliable":
            out.append({"source": "diagnosis", "title": "How well we know this problem", "detail": text.rationale_reliability(
                name=name, crop=crop_label, tier=rating.tier, precision=rating.precision, support=rating.support)})
        if close_call and alt_name:
            out.append({"source": "diagnosis", "title": "Close call", "detail": text.rationale_close_call("a healthy leaf" if healthy else (disease_name or "this problem"), alt_name)})
        if mismatch:
            out.append({"source": "crop", "title": "Crop does not match", "detail": f"You chose {selected_name}, and the photo looks like {crop_name}. Spray advice depends on the crop, so we do not give it until this is sorted out."})
    if rec in ("organic_first", "combined", "chemical_advised", "remove_and_protect"):
        out.append({"source": "diagnosis", "title": "How much of the field", "detail": text.rationale_spread(spread) if spread else text.rationale_spread_unknown()})
    linked: set[str] = set()
    if group:
        for link in group.get("soilLinks", []):
            if deviations.get(link["key"]) == link["status"]:
                value, _ = statuses[link["key"]]
                linked.add(link["key"])
                out.append({"source": "soil", "title": f"{text.NUTRIENT_NAME[link['key']]}: {_num(value)} is {text.soil_status_word(link['status'])}", "detail": link["text"]})
    for key, status in deviations.items():
        if key in linked:
            continue
        value, _ = statuses[key]
        fixes = [m["product"] for m in amendment_specs if m["nutrient"] == key]
        out.append({"source": "soil", "title": f"{text.NUTRIENT_NAME[key]}: {_num(value)} is {text.soil_status_word(status)}", "detail": f"Your soil is {text.soil_status_word(status)} in this. The soil advice adds: {', '.join(fixes) or 'nothing'}."})
    if has_leaf and rec not in ("monitor", "see_expert"):
        out.append({"source": "stage", "title": text.STAGE_NAME[stage], "detail": text.rationale_stage(stage, volume, pick_first)})
    return out


def hazard_swap_keys(kb: KnowledgeBase, cid: str) -> set[str]:
    return set(kb.chemicals[cid].get("hazards", []))


def _chem_note(reason: str | None, chemical: dict | None, crop: dict, crop_lc: str, disease_lc: str | None) -> str | None:
    if chemical is not None:
        return None
    history = text.chemical_note_history(reason or "", crop=crop_lc)
    if history:
        return history
    if reason == "no_protocol" and not crop.get("chemicalOk", True):
        return text.leafy_note(crop_lc)
    return text.chemical_note(reason or "no_protocol", crop=crop_lc, disease=disease_lc)


def _recipe(kb: KnowledgeBase, rid: str) -> dict[str, Any]:
    r = kb.recipes[rid]
    return {
        "id": rid,
        "title": r["title"],
        "yields": r["yields"],
        "prep_time": r["prepTime"],
        "ingredients": r["ingredients"],
        "steps": r["steps"],
        "shelf_life": r["shelfLife"],
        "caution": r.get("caution"),
    }


def _num(value: float) -> str:
    return f"{value:g}"


def _fmt_q(q: dict[str, Any]) -> str:
    return f"{_num(q['value'])} {q['unit']}"


def _fmt_area(area: float, unit: str) -> str:
    return f"{_num(area)} {unit}" + ("" if area == 1 else "s")


def _nice_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%B %Y')}"
