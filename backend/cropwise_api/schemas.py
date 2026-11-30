"""Wire format. Field names and shapes mirror app/src/services/schemas/* (camelCase JSON).

FastAPI validates every response against these models, so a drift from what the web app's
Zod schemas expect fails loudly here instead of as INVALID_RESPONSE in a farmer's browser.
"""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

Lang = Literal["en", "hi", "kn", "ta", "te", "mr", "bn", "gu", "ml", "pa", "or"]
AreaUnit = Literal["acre", "hectare"]
GrowthStage = Literal["vegetative", "flowering", "fruiting"]
NutrientKey = Literal["N", "P", "K", "pH", "EC", "OC"]
Stage = Literal["cleaning", "reading_soil", "analysing_leaf", "matching_protocols"]
PartStatus = Literal["ok", "failed", "skipped"]


class Wire(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


# ---------------------------------------------------------------- shared


class AppErrorOut(Wire):
    code: str
    message: str | None = None
    retryable: bool | None = None
    field_errors: dict[str, str] | None = None


# ---------------------------------------------------------------- uploads


class UploadRefOut(Wire):
    id: str
    kind: Literal["soil_card", "leaf", "label"]
    file_name: str
    mime_type: str
    size_bytes: int | None = None
    preview_url: str | None = None
    is_sample: bool = False


# ---------------------------------------------------------------- analysis input


class AnalysisInputIn(Wire):
    farm_id: str = Field(min_length=1, max_length=120)
    crop_id: str = Field(min_length=1, max_length=60, pattern=r"^[a-z0-9_]+$")
    growth_stage: GrowthStage
    area: float = Field(gt=0, le=500)
    area_unit: AreaUnit
    soil_upload_id: str | None = None
    leaf_upload_id: str | None = None
    #: up to two more photos of leaves with the same signs; the model's answers are averaged
    extra_leaf_upload_ids: list[str] = Field(default_factory=list, max_length=2)


class SoilValueIn(Wire):
    key: NutrientKey
    value: float


class ConfirmSoilIn(Wire):
    """The farmer's final answer for the form. A parameter left out means "not on my report"."""

    values: list[SoilValueIn] = Field(min_length=1, max_length=6)


class JobRefOut(Wire):
    job_id: str


# ---------------------------------------------------------------- job status


class QueuedOut(Wire):
    state: Literal["queued"] = "queued"
    position: int | None = None


class ProcessingOut(Wire):
    state: Literal["processing"] = "processing"
    stage: Stage
    progress: float = Field(ge=0, le=100)
    completed_stages: list[Stage] = []


class PartsOut(Wire):
    soil: PartStatus
    leaf: PartStatus


class CompletedOut(Wire):
    state: Literal["completed"] = "completed"
    analysis_id: str
    parts: PartsOut


class FailedOut(Wire):
    state: Literal["failed"] = "failed"
    error: AppErrorOut


class CancelledOut(Wire):
    state: Literal["cancelled"] = "cancelled"


JobStatusOut = Annotated[
    Union[QueuedOut, ProcessingOut, CompletedOut, FailedOut, CancelledOut], Field(discriminator="state")
]


# ---------------------------------------------------------------- results


class RangeOut(Wire):
    low: float | None = None
    high: float | None = None


class RegionOut(Wire):
    x: float
    y: float
    w: float
    h: float


class SoilValueOut(Wire):
    key: NutrientKey
    value: float | None = None
    unit: str
    status: Literal["deficient", "sufficient", "excess"] | None = None
    status_label: str | None = None
    range: RangeOut | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    needs_review: bool = False
    #: why the farmer should check this field (not_found, unreadable, unit_converted, ...)
    review_reason: str | None = None
    region: RegionOut | None = None


class SoilReportOut(Wire):
    id: str
    farm_id: str
    sample_date: str | None = None
    lab_name: str | None = None
    card_image_url: str | None = None
    source: Literal["ocr", "manual", "lab"] = "ocr"
    confirmed: bool = False
    values: list[SoilValueOut]


class AlternativeOut(Wire):
    disease_id: str | None = None
    name: str
    probability: float = Field(ge=0, le=1)


class DiseasePredictionOut(Wire):
    id: str
    crop_id: str
    disease_id: str | None = None
    name: str
    scientific_name: str | None = None
    is_healthy: bool
    confidence: float = Field(ge=0, le=1)
    confidence_threshold: float = Field(ge=0, le=1)
    low_confidence: bool
    alternatives: list[AlternativeOut] = []
    description: str = ""
    symptoms: list[str] = []
    severity: Literal["none", "low", "moderate", "high"] | None = None
    affected_area_pct: float | None = None
    leaf_image_url: str | None = None
    content_lang: Lang = "en"
    #: Which model and training run produced this diagnosis (extra, ignored by the web app).
    model_id: str | None = None
    run_id: str | None = None
    #: How many leaf photos were averaged, and whether each one alone gave the same answer.
    photo_count: int = 1
    photos_agree: bool | None = None
    #: A picture of the photo with the model's evidence painted on it (GET /analysis/{id}/attention).
    attention_url: str | None = None


class AnalysisResultOut(Wire):
    id: str
    created_at: str
    farm_id: str
    farm_name: str | None = None
    crop_id: str
    crop_name: str
    growth_stage: GrowthStage
    area: float = Field(gt=0)
    area_unit: AreaUnit
    soil: SoilReportOut | None = None
    soil_error: AppErrorOut | None = None
    diagnosis: DiseasePredictionOut | None = None
    diagnosis_error: AppErrorOut | None = None
    soil_confirmed: bool = False
    saved: bool = False


class AnalysisSummaryOut(Wire):
    id: str
    created_at: str
    farm_id: str
    farm_name: str | None = None
    crop_id: str
    crop_name: str
    disease_name: str | None = None
    is_healthy: bool | None = None
    confidence: float | None = None
    status: Literal["complete", "partial", "needs_review"]
    saved: bool = False


class AnalysisPageOut(Wire):
    items: list[AnalysisSummaryOut]
    page: int
    page_size: int
    total: int
    has_more: bool


# ---------------------------------------------------------------- soil model input


class FieldProvenanceOut(Wire):
    origin: Literal["ocr", "farmer_edited", "farmer_entered", "missing"]
    confidence: float | None = None


class SoilModelInputOut(Wire):
    """Confirmed soil values, ready for a soil model. Fixed units; see soil.model_input()."""

    schema_version: int = 1
    analysis_id: str
    farm_id: str
    crop_id: str
    growth_stage: GrowthStage
    sample_date: str | None = None
    features: dict[NutrientKey, float | None]
    units: dict[NutrientKey, str]
    status: dict[NutrientKey, Literal["deficient", "sufficient", "excess"] | None]
    provenance: dict[NutrientKey, FieldProvenanceOut]
    complete: bool
    source: Literal["ocr", "manual", "mixed"]
    ocr_engine: str | None = None
    confirmed_at: str


# ---------------------------------------------------------------- crops


class CropOut(Wire):
    id: str
    name: str
    scientific_name: str | None = None
    content_lang: Lang = "en"


# ---------------------------------------------------------------- health


class HealthOut(Wire):
    status: Literal["ok", "degraded"]
    leaf_model: str
    model_id: str | None = None
    run_id: str | None = None
    device: str | None = None
    num_classes: int | None = None
    soil_reader: str
    #: Status of the advice knowledge base: "draft" until an agronomist has reviewed it.
    knowledge: str | None = None
    #: "gemini" when advice can be translated into other languages, else "off" (English only).
    translation: str | None = None
    detail: str | None = None
    soil_detail: str | None = None


# ---------------------------------------------------------------- advice request (what the farmer adds)


class SprayIn(Wire):
    """One earlier spray on this field, as the phone remembers it."""

    product: str = Field(min_length=1, max_length=160)
    #: chemical id from GET /products when the app knows it; otherwise matched from ``product``
    chemical_id: str | None = Field(default=None, max_length=60, pattern=r"^[a-z0-9_]+$")
    type: Literal["chemical", "organic"]
    days_ago: int = Field(ge=0, le=365)
    outcome: Literal["better", "same", "worse"] | None = None


class AdvisoryRequestIn(Wire):
    area: float | None = Field(default=None, gt=0, le=500)
    area_unit: AreaUnit | None = None
    spread: Literal["few", "some", "most"] | None = None
    #: days until the farmer next picks this crop
    harvest_in_days: int | None = Field(default=None, ge=0, le=365)
    sprays: list[SprayIn] = Field(default_factory=list, max_length=30)
    #: sprayer tank size in litres
    tank_l: float | None = Field(default=None, ge=5, le=1000)
    #: chemical id of a product the farmer already has
    own_product: str | None = Field(default=None, max_length=60, pattern=r"^[a-z0-9_]+$")
    #: the farmer farms organically: no chemical product is shown
    organic_only: bool = False
    #: what is near the field: adds safety warnings and prefers a product that is safer for it
    nearby: list[Literal["bees", "water", "livestock"]] = Field(default_factory=list, max_length=3)


# ---------------------------------------------------------------- spray passport


class PassportSprayIn(Wire):
    product: str = Field(min_length=1, max_length=120)
    chemical_id: str | None = Field(default=None, max_length=60, pattern=r"^[a-z0-9_]+$")
    type: Literal["chemical", "organic"]
    #: the day it was done (yyyy-mm-dd), not in the future and within the last year
    done_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    #: waiting period the app knew when it recorded the spray; the knowledge base wins for known products
    phi_days: int | None = Field(default=None, ge=0, le=180)


class PassportIn(Wire):
    farmer_name: str = Field(min_length=1, max_length=80)
    #: village, district, state as the farmer wrote them
    place: str = Field(min_length=1, max_length=120)
    crop_id: str = Field(min_length=1, max_length=60, pattern=r"^[a-z0-9_]+$")
    area: float = Field(gt=0, le=500)
    area_unit: AreaUnit
    sprays: list[PassportSprayIn] = Field(default_factory=list, max_length=40)


class PassportSprayOut(Wire):
    date: str
    product: str
    type: Literal["chemical", "organic"]
    phi_days: int | None = None
    safe_from: str | None = None


class PassportOut(Wire):
    issued_on: str
    crop_name: str
    #: safe: waiting periods are over; wait: a waiting period is still running; no_chemical: none recorded; unknown: a product's waiting period is not known
    status: Literal["safe", "wait", "no_chemical", "unknown"]
    safe_from: str | None = None
    days_to_safe: int = 0
    last_chemical_days_ago: int | None = None
    chemical_count: int
    organic_count: int
    sprays: list[PassportSprayOut]
    #: the record as plain text, ending with the check code line; this is what the QR code holds
    text: str
    code: str
    #: the QR code as an SVG data URI
    qr: str


class PassportVerifyIn(Wire):
    text: str = Field(min_length=10, max_length=4000)


class PassportVerifyOut(Wire):
    valid: bool
    #: not_a_record: the text is not a CropWise record; changed: it does not match its check code
    reason: Literal["not_a_record", "changed"] | None = None
    lines: list[str] = []


# ---------------------------------------------------------------- weather risk


class HourIn(Wire):
    """One hour of the farm's weather, local clock, as the phone fetched it."""

    time: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")
    temp_c: float | None = Field(default=None, ge=-40, le=60)
    rh_pct: float | None = Field(default=None, ge=0, le=100)
    rain_mm: float | None = Field(default=None, ge=0, le=500)


class RiskIn(Wire):
    crop_id: str = Field(min_length=1, max_length=60, pattern=r"^[a-z0-9_]+$")
    hours: list[HourIn] = Field(min_length=24, max_length=200)
    #: the phone's local time now (same clock as the hours); defaults to the last hour's day
    now: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")


class RiskOut(Wire):
    crop_id: str
    rule_id: str
    basis: Literal["published", "rule_of_thumb"]
    can_diagnose: bool
    level: Literal["none", "moderate", "high"]
    phase: Literal["recent", "now", "coming"] | None = None
    from_date: str | None = None
    to_date: str | None = None
    #: the numbers behind the answer (hours of humidity, lowest temperature, rain); the app writes them out
    facts: dict[str, float | int | list[int | float]] = {}
    days_checked: int
    citation: str


# ---------------------------------------------------------------- products


class ProductOut(Wire):
    id: str
    name: str
    active: str
    family: str
    resistance_code: str
    phi_days: int
    toxicity: Literal["red", "yellow", "blue", "green"]


class ProductIdentifyIn(Wire):
    """A pack-label photo (an upload of kind ``label``) or typed text, and the crop it is for."""

    upload_id: str | None = None
    text: str | None = Field(default=None, max_length=2000)
    crop_id: str | None = Field(default=None, max_length=60, pattern=r"^[a-z0-9_]+$")


class ProductIdentifyOut(Wire):
    status: Literal["matched", "strength_differs", "banned", "restricted", "not_listed", "unreadable"]
    chemical_id: str | None = None
    name: str | None = None
    actives: list[str]
    strengths: list[float | None]
    #: one sentence for the farmer
    message: str
    #: the text that was read, so the farmer can see what the app saw
    text: str
