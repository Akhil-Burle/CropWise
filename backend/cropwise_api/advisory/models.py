"""Wire format of the advisory. The first part mirrors DualAdvisorySchema in
app/src/services/schemas/advisory.ts; the fields marked NEW are what the decision engine adds
(headline, recommendation, next steps, when to call an expert, knowledge status)."""
from __future__ import annotations

from typing import Literal

from pydantic import Field

from ..schemas import AreaUnit, Lang, Wire

Spread = Literal["few", "some", "most"]
Recommendation = Literal[
    "monitor",  # healthy: nothing to spray
    "organic_first",  # start organic, use chemical only if it keeps spreading
    "combined",  # spray today, organic or chemical, do not wait
    "chemical_advised",  # a large part of the field is hit
    "remove_and_protect",  # virus: no cure, protect the healthy plants
    "investigate",  # nutrition or unclear symptom: find the cause first
    "see_expert",  # not sure, or cannot be treated by spraying
    "soil_only",  # no leaf photo: only soil advice
]
Urgency = Literal["none", "low", "medium", "high"]
ConfidenceTier = Literal["sure", "likely", "unsure"]
ChemicalUnavailable = Literal[
    "healthy", "no_diagnosis", "no_protocol", "low_confidence", "no_cure", "symptom_only",
    # from what the farmer told us
    "harvest_soon", "season_limit", "not_working", "organic_only",
]
OwnProductStatus = Literal[
    "use_it", "repeat_group", "not_for_problem", "not_for_crop", "season_limit", "not_working", "harvest_soon",
    "not_needed", "not_sure", "unknown", "organic_only",
]


class QuantityOut(Wire):
    value: float
    unit: str


class DoseOut(Wire):
    per_area: QuantityOut
    total: QuantityOut


class TankOut(Wire):
    tank_size_l: float
    tank_count: int
    dose_per_tank: QuantityOut


class ToxicityOut(Wire):
    toxicity_class: Literal["red", "yellow", "blue", "green"] = Field(alias="class")
    label: str
    description: str | None = None


class PpeOut(Wire):
    id: str
    label: str
    icon: Literal["gloves", "mask", "goggles", "coverall", "boots", "cap"]
    required: bool | None = None


class ChemicalOut(Wire):
    product_name: str | None = None
    active_ingredient: str
    formulation: str
    dose: DoseOut
    water: DoseOut
    tank: TankOut | None = None
    toxicity: ToxicityOut
    phi_days: int
    reentry_hours: float | None = None
    spray_timing: str | None = None
    max_applications: int | None = None
    interval_days: int | None = None
    ppe: list[PpeOut]
    storage: list[str] | None = None
    disposal: list[str] | None = None
    first_aid: list[str] | None = None
    warnings: list[str] | None = None
    compliance_note: str
    rotation_note: str | None = None
    requires_acknowledgement: bool | None = None
    #: NEW: first day the crop is safe to pick if the farmer sprays today (ISO date)
    safe_harvest_date: str | None = None
    #: NEW: why this product and not another (one plain sentence)
    why: str | None = None
    #: NEW: FRAC or IRAC mode-of-action group, e.g. "FRAC M03"
    resistance_code: str | None = None
    #: NEW: earliest day for this chemical spray when an earlier chemical spray was recent (ISO date)
    wait_until: str | None = None
    #: NEW: safety sentences for what the farmer said is near the field (bees, water, animals)
    nearby_warnings: list[str] = []


class AgentOut(Wire):
    id: str
    name: str
    type: Literal["fungal", "bacterial", "botanical", "other"]
    dose: DoseOut
    method: str
    timing: str
    frequency: str


class EffectivenessOut(Wire):
    relative_pct: float = Field(ge=0, le=100)
    onset_days: float = Field(ge=0)
    note: str


class IngredientOut(Wire):
    name: str
    quantity: str


class RecipeOut(Wire):
    id: str
    title: str
    yields: str
    prep_time: str
    ingredients: list[IngredientOut]
    steps: list[str]
    shelf_life: str
    caution: str | None = None


class TrapOut(Wire):
    name: str
    detail: str
    per_area: QuantityOut | None = None


class CompanionOut(Wire):
    name: str
    benefit: str


class AmendmentOut(Wire):
    id: str
    nutrient: Literal["N", "P", "K", "pH", "EC", "OC"]
    nutrient_status: Literal["deficient", "sufficient", "excess"]
    product: str
    dose: DoseOut
    timing: str
    note: str


class OrganicOut(Wire):
    agents: list[AgentOut]
    effectiveness: EffectivenessOut
    recipes: list[RecipeOut] | None = None
    traps: list[TrapOut] | None = None
    companion_crops: list[CompanionOut] | None = None
    amendments: list[AmendmentOut] | None = None
    cultural_practices: list[str] | None = None
    #: NEW: how to use the listed options together (one at a time, switch each spray)
    usage: str | None = None


class CostLineOut(Wire):
    label: str
    amount: float


class CostBreakdownOut(Wire):
    total: float
    per_area: float
    lines: list[CostLineOut]


class CostOut(Wire):
    currency: str
    chemical: CostBreakdownOut | None = None
    organic: CostBreakdownOut
    note: str | None = None


class RationaleOut(Wire):
    source: Literal["soil", "diagnosis", "crop", "stage", "history"]
    title: str
    detail: str


class StepOut(Wire):
    """NEW: one item of the next-steps timeline."""

    when: Literal["today", "day3", "day7", "day14", "ongoing"]
    day_offset: int
    title: str
    detail: str


class SourceOut(Wire):
    title: str
    org: str


class KnowledgeOut(Wire):
    """NEW: how far the content behind this advice has been checked."""

    status: Literal["draft", "reviewed"]
    reviewed_by: str | None = None
    reviewed_on: str | None = None
    sources: list[SourceOut]


class OwnProductOut(Wire):
    """NEW: the answer to "can I use the product I already have?"."""
    chemical_id: str | None = None
    name: str | None = None
    status: OwnProductStatus
    message: str


class InputUsedOut(Wire):
    """NEW: one input the advice can be based on, and whether this advice used it."""
    id: Literal[
        "crop", "stage", "area", "leaf_photo", "spread", "soil", "sprays", "harvest",
        "own_product", "tank", "organic_only", "nearby",
    ]
    used: bool
    #: the value, as a short token the app formats in the farmer's language (a count, a day number, a choice)
    value: str | None = None


class DualAdvisoryOut(Wire):
    id: str
    analysis_id: str
    crop_name: str
    disease_name: str | None = None
    is_healthy: bool
    low_confidence: bool | None = None
    area: float = Field(gt=0)
    area_unit: AreaUnit
    chemical: ChemicalOut | None = None
    chemical_unavailable_reason: ChemicalUnavailable | None = None
    organic: OrganicOut
    cost: CostOut
    rationale: list[RationaleOut] | None = None
    disclaimer: str
    saved: bool | None = None
    generated_at: str
    content_lang: Lang | None = None
    # ---- NEW
    headline: str
    summary: str
    how_it_spreads: str | None = None
    recommendation: Recommendation
    recommendation_text: str
    urgency: Urgency
    confidence_tier: ConfidenceTier | None = None
    spread: Spread | None = None
    steps: list[StepOut]
    watch_for: list[str]
    call_expert_if: list[str]
    knowledge: KnowledgeOut
    #: Why the chemical option is missing or limited, in a sentence the farmer can read.
    chemical_note: str | None = None
    #: True when the text was translated by a language model (numbers and names are checked in code).
    machine_translated: bool | None = None
    #: NEW: short sentences on how the farmer's own information changed the advice (sprays, picking, product)
    plan_notes: list[str] = []
    harvest_in_days: int | None = None
    own_product: OwnProductOut | None = None
    #: NEW: how many earlier sprays from this season were taken into account
    sprays_used: int = 0
    #: NEW: every input the advice can use, and which of them this advice did use
    inputs: list[InputUsedOut] = []
