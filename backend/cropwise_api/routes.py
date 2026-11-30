"""HTTP routes. Paths and payloads match what app/src/services/http/ calls."""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from PIL import Image

from . import soil as soil_rules
from .advisory import build_advisory, load_knowledge
from . import attention as attention_rules
from . import passport as passport_rules
from .advisory import products as product_rules
from .advisory import risk as risk_rules
from .advisory.models import DualAdvisoryOut, Spread
from .advisory.share import share_lines
from .diagnosis import humanize, model_crops
from .ml.base import MlError
from .previews import ensure_preview
from .render import preview_url, render_analysis, render_soil, summarize
from .schemas import (
    AdvisoryRequestIn,
    AnalysisInputIn,
    AreaUnit,
    AnalysisPageOut,
    AnalysisResultOut,
    CropOut,
    ConfirmSoilIn,
    HealthOut,
    JobRefOut,
    JobStatusOut,
    Lang,
    PassportIn,
    PassportOut,
    PassportVerifyIn,
    PassportVerifyOut,
    ProductIdentifyIn,
    RiskIn,
    RiskOut,
    ProductIdentifyOut,
    ProductOut,
    SoilModelInputOut,
    UploadRefOut,
)
from .ml.base import MlError
from .state import AppState
from .storage import UploadRejected, is_valid_id

router = APIRouter()


def state(request: Request) -> AppState:
    return request.app.state.cropwise


St = Annotated[AppState, Depends(state)]


def _not_found(what: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"{what} not found")


# ---------------------------------------------------------------- health


@router.get("/health", response_model=HealthOut, tags=["system"])
def health(st: St) -> dict:
    model = st.leaf.loaded
    return {
        "status": "ok" if model else "degraded",
        "leafModel": st.settings.leaf_model,
        "modelId": model.info.model_id if model else None,
        "runId": model.info.run_id if model else None,
        "device": model.info.device if model else None,
        "numClasses": model.info.num_classes if model else None,
        "soilReader": st.soil_reader.name,
        "knowledge": load_knowledge().sources["status"],
        "translation": "gemini" if st.translator.available else "off",
        "detail": None if model else (st.leaf.error or "Model not loaded yet"),
        "soilDetail": getattr(st.soil_reader, "reason", None) or None,
    }


# ---------------------------------------------------------------- crops


@router.get("/crops", response_model=list[CropOut], tags=["crops"])
def list_crops(st: St, lang: Lang = "en") -> list[dict]:  # noqa: ARG001 - English names only for now
    """Crops the loaded leaf model can diagnose (so the website never offers one it cannot read)."""
    try:
        labels = st.leaf.get().labels
    except MlError as exc:
        raise HTTPException(status_code=503, detail={"message": exc.message}) from exc
    return [
        {"id": crop, "name": humanize(crop), "scientificName": None, "contentLang": "en"}
        for crop in sorted(model_crops(labels) - {""})
    ]


# ---------------------------------------------------------------- uploads


@router.post("/uploads", response_model=UploadRefOut, status_code=201, tags=["uploads"])
async def create_upload(
    st: St,
    file: Annotated[UploadFile, File()],
    kind: Annotated[str, Form()],
    file_name: Annotated[str | None, Form(alias="fileName")] = None,
) -> dict:
    # Read at most limit+1 bytes so an oversized body never fills memory.
    data = await file.read(st.settings.max_upload_bytes + 1)
    try:
        record = st.uploads.save(kind, file_name or file.filename or "upload", file.content_type or "", data)
    except UploadRejected as exc:
        status = {"FILE_TOO_LARGE": 413, "FILE_TYPE": 415}.get(exc.code, 422)
        raise HTTPException(status_code=status, detail={"code": exc.code, "message": exc.message}) from exc
    return {
        "id": record.id,
        "kind": record.kind,
        "fileName": record.file_name,
        "mimeType": record.mime_type,
        "sizeBytes": record.size_bytes,
        "previewUrl": preview_url(st.settings, record),
        "isSample": False,
    }


@router.get("/uploads/{upload_id}/file", tags=["uploads"])
def get_upload_file(upload_id: str, st: St) -> FileResponse:
    record = st.uploads.get(upload_id)
    if record is None:
        raise _not_found("Upload")
    return FileResponse(
        st.uploads.path(upload_id),
        media_type=record.mime_type,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600"},
    )


@router.get("/uploads/{upload_id}/preview", tags=["uploads"])
def get_upload_preview(upload_id: str, st: St) -> FileResponse:
    """First page of a PDF / HEIC / TIFF as a JPEG a browser can show."""
    record = st.uploads.get(upload_id)
    if record is None:
        raise _not_found("Upload")
    try:
        path = ensure_preview(st.uploads, record)
    except MlError as exc:
        raise HTTPException(status_code=422, detail={"code": exc.code, "message": exc.message}) from exc
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600"},
    )


@router.get("/uploads/{upload_id}/card", tags=["uploads"])
def get_soil_card_view(upload_id: str, st: St) -> FileResponse:
    """The upright page of a soil report that the OCR highlight boxes refer to."""
    if st.uploads.get(upload_id) is None or not st.uploads.has_derived(upload_id, "card.jpg"):
        raise _not_found("Soil card image")
    return FileResponse(
        st.uploads.derived_path(upload_id, "card.jpg"),
        media_type="image/jpeg",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600"},
    )


# ---------------------------------------------------------------- analysis jobs


@router.post("/analysis", response_model=JobRefOut, status_code=202, tags=["analysis"])
def submit_analysis(body: AnalysisInputIn, st: St) -> dict:
    field_errors: dict[str, str] = {}
    if not body.soil_upload_id and not body.leaf_upload_id:
        field_errors["uploads"] = "required"
    if body.extra_leaf_upload_ids and not body.leaf_upload_id:
        field_errors["extraLeafUploadIds"] = "needs_leaf"
    checks = [("soilUploadId", body.soil_upload_id, "soil_card"), ("leafUploadId", body.leaf_upload_id, "leaf")]
    checks += [(f"extraLeafUploadIds.{i}", uid, "leaf") for i, uid in enumerate(body.extra_leaf_upload_ids)]
    for field, upload_id, kind in checks:
        if upload_id is None:
            continue
        record = st.uploads.get(upload_id) if is_valid_id(upload_id) else None
        if record is None:
            field_errors[field] = "not_found"
        elif record.kind != kind:
            field_errors[field] = "wrong_kind"
    if field_errors:
        raise HTTPException(status_code=422, detail={"fieldErrors": field_errors})

    job = st.jobs.submit(body.model_dump(by_alias=True))
    return {"jobId": job.id}


def _job_or_404(st: AppState, job_id: str):
    job = st.jobs.get(job_id)
    if job is None:
        raise _not_found("Job")
    return job


@router.get("/analysis/jobs/{job_id}", response_model=JobStatusOut, tags=["analysis"])
def job_status(job_id: str, st: St) -> dict:
    job = _job_or_404(st, job_id)
    state_name = job.state
    if state_name == "queued":
        return {"state": "queued", "position": st.jobs.position(job.id)}
    if state_name == "processing":
        return {
            "state": "processing",
            "stage": job.stage,
            "progress": job.progress,
            "completedStages": list(job.completed_stages),
        }
    if state_name == "completed":
        return {"state": "completed", "analysisId": job.analysis_id, "parts": dict(job.parts)}
    if state_name == "failed":
        return {"state": "failed", "error": job.error}
    return {"state": "cancelled"}


@router.get("/analysis/jobs/{job_id}/result", response_model=AnalysisResultOut, tags=["analysis"])
def job_result(job_id: str, st: St, lang: Lang = "en") -> dict:  # noqa: ARG001 - English only for now
    job = _job_or_404(st, job_id)
    if job.state != "completed" or not job.analysis_id:
        raise HTTPException(status_code=422, detail={"fieldErrors": {"job": "not_ready"}})
    return _analysis_or_404(st, job.analysis_id)


@router.post("/analysis/jobs/{job_id}/cancel", status_code=204, tags=["analysis"])
def cancel_job(job_id: str, st: St) -> Response:
    st.jobs.cancel(_job_or_404(st, job_id))
    return Response(status_code=204)


@router.post("/analysis/jobs/{job_id}/retry", response_model=JobRefOut, status_code=202, tags=["analysis"])
def retry_job(job_id: str, st: St) -> dict:
    job = _job_or_404(st, job_id)
    return {"jobId": st.jobs.submit(dict(job.input)).id}


# ---------------------------------------------------------------- stored analyses


def _analysis_or_404(st: AppState, analysis_id: str) -> dict:
    record = st.repo.get(analysis_id)
    if record is None:
        raise _not_found("Analysis")
    return render_analysis(record, st.settings, st.uploads)


@router.get("/analysis", response_model=AnalysisPageOut, tags=["analysis"])
def list_analyses(
    st: St,
    lang: Lang = "en",  # noqa: ARG001
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
    search: str | None = None,
    sort: str | None = None,
    farm_id: Annotated[str | None, Query(alias="farmId")] = None,
    crop_id: Annotated[str | None, Query(alias="cropId")] = None,
    status: str | None = None,
) -> dict:
    rows = [summarize(r, st.settings, st.uploads) for r in st.repo.all()]
    rows = [
        r
        for r in rows
        if (not farm_id or r["farmId"] == farm_id)
        and (not crop_id or r["cropId"] == crop_id)
        and (not status or r["status"] == status)
    ]
    if search:
        needle = search.strip().lower()
        rows = [
            r
            for r in rows
            if needle in " ".join(str(r[k] or "") for k in ("cropName", "diseaseName", "farmName")).lower()
        ]
    rows.sort(key=lambda r: r["createdAt"], reverse=sort != "oldest")
    total = len(rows)
    start = (page - 1) * page_size
    return {
        "items": rows[start : start + page_size],
        "page": page,
        "pageSize": page_size,
        "total": total,
        "hasMore": start + page_size < total,
    }


@router.get("/analysis/{analysis_id}", response_model=AnalysisResultOut, tags=["analysis"])
def get_analysis(analysis_id: str, st: St, lang: Lang = "en") -> dict:  # noqa: ARG001
    return _analysis_or_404(st, analysis_id)


@router.put("/analysis/{analysis_id}/soil", response_model=AnalysisResultOut, tags=["analysis"])
def confirm_soil(analysis_id: str, body: ConfirmSoilIn, st: St, lang: Lang = "en") -> dict:  # noqa: ARG001
    """The farmer's final answer for the review form. A parameter that is left out means "not on my report"."""
    record = st.repo.get(analysis_id)
    if record is None:
        raise _not_found("Analysis")

    submitted: dict[str, float] = {}
    errors: dict[str, str] = {}
    for item in body.values:
        if item.key in submitted:
            errors[item.key] = "duplicate"
            continue
        low, high = soil_rules.LIMITS[item.key]
        if not (low <= item.value <= high):  # also rejects NaN
            errors[item.key] = "range"
        submitted[item.key] = item.value
    if errors:
        raise HTTPException(status_code=422, detail={"fieldErrors": errors})

    # Keep only what differs from what the OCR read. None = the farmer says it is not on the report.
    ocr = ((record.get("soil") or {}).get("readings")) or {}
    overrides: dict[str, float | None] = {}
    for key in soil_rules.NUTRIENT_KEYS:
        new, old = submitted.get(key), (ocr.get(key) or {}).get("value")
        if new != old:
            overrides[key] = new
    final = {key: overrides[key] if key in overrides else (ocr.get(key) or {}).get("value") for key in soil_rules.NUTRIENT_KEYS}
    if all(value is None for value in final.values()):
        raise HTTPException(status_code=422, detail={"fieldErrors": {"values": "required"}})

    now = datetime.now(timezone.utc)
    updated = st.repo.update(
        analysis_id,
        soilOverrides=overrides or None,
        soilConfirmed=True,
        soilConfirmedAt=now.isoformat(timespec="seconds"),
        # A leaf-only analysis has no soil block yet; manual entry creates one to hang the values on.
        soil=record.get("soil") or {"readings": {}, "labName": None, "sampleDate": None, "error": None, "engine": None},
    )
    assert updated is not None
    report, _ = render_soil(updated, st.settings, st.uploads)
    assert report is not None
    updated = st.repo.update(
        analysis_id,
        soilModelInput=soil_rules.model_input(
            updated, report, overrides, (updated.get("soil") or {}).get("engine"), updated["soilConfirmedAt"]
        ),
    )
    assert updated is not None
    return render_analysis(updated, st.settings, st.uploads)


@router.get("/analysis/{analysis_id}/attention", tags=["analysis"])
def get_attention(analysis_id: str, st: St) -> FileResponse:
    """The leaf photo with the evidence behind the answer painted on it (Grad-CAM on the served model).
    Made on first request and kept next to the upload. 404 when the check had no leaf photo."""
    record = st.repo.get(analysis_id) if is_valid_id(analysis_id) else None
    if record is None:
        raise _not_found("Analysis")
    diagnosis, upload_id = record.get("diagnosis"), record.get("leafUploadId")
    if diagnosis is None or not upload_id or st.uploads.get(upload_id) is None:
        raise _not_found("Leaf photo")
    suffix = f"attention-{analysis_id}.jpg"
    if not st.uploads.has_derived(upload_id, suffix):
        try:
            model = st.leaf.get()
            label = attention_rules.label_of(diagnosis)
            if label not in model.labels or not hasattr(model, "attention"):
                raise _not_found("Attention picture")
            image = Image.open(io.BytesIO(st.uploads.read_bytes(upload_id)))
            image.load()
            heat, box, _ = model.attention(image, label)
        except MlError as exc:
            raise HTTPException(status_code=503, detail={"code": exc.code, "message": exc.message}) from exc
        st.uploads.write_derived(upload_id, suffix, attention_rules.compose(image, heat, box))
    return FileResponse(
        st.uploads.derived_path(upload_id, suffix),
        media_type="image/jpeg",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600"},
    )


@router.get("/analysis/{analysis_id}/soil/model-input", response_model=SoilModelInputOut, tags=["analysis"])
def soil_model_input(analysis_id: str, st: St) -> dict:
    """Confirmed soil values in the fixed form a soil model will consume (no model uses them yet)."""
    record = st.repo.get(analysis_id)
    if record is None:
        raise _not_found("Analysis")
    if not record.get("soilConfirmed") or not record.get("soilModelInput"):
        raise HTTPException(status_code=409, detail={"message": "Soil values are not confirmed yet"})
    return record["soilModelInput"]


@router.delete("/analysis/{analysis_id}", status_code=204, tags=["analysis"])
def delete_analysis(analysis_id: str, st: St) -> Response:
    if not st.repo.delete(analysis_id):
        raise _not_found("Analysis")
    return Response(status_code=204)


# ---------------------------------------------------------------- advice (decision engine)


def _analysis_id_of(advisory_id: str) -> str:
    analysis_id = advisory_id.removeprefix("adv-")
    if not is_valid_id(analysis_id):
        raise _not_found("Advisory")
    return analysis_id


def _advisory(
    st: AppState,
    analysis_id: str,
    *,
    area: float | None,
    area_unit: str | None,
    spread: str | None,
    lang: str,
    extra: AdvisoryRequestIn | None = None,
) -> dict:
    """The advisory as a camelCase dict, translated when asked and possible. ``extra`` carries what the farmer
    added on the phone: earlier sprays, the next picking, the sprayer size and a product already at home."""
    analysis = _analysis_or_404(st, analysis_id)
    use_area = area if area is not None else analysis["area"]
    use_unit = area_unit or analysis["areaUnit"]
    if not (0 < use_area <= 500):
        raise HTTPException(status_code=422, detail={"fieldErrors": {"area": "range"}})
    if analysis["diagnosis"] is None and analysis["soil"] is None:
        raise HTTPException(status_code=422, detail={"message": "Nothing to advise on: the analysis has no leaf result and no soil values"})
    kw: dict = {}
    if extra is not None:
        kb = load_knowledge()

        def chemical_id(sp) -> str | None:
            if sp.type != "chemical":
                return None
            return sp.chemical_id if sp.chemical_id in kb.chemicals else product_rules.match_name(sp.product, kb=kb)

        kw = {
            "harvest_in_days": extra.harvest_in_days,
            "tank_l": extra.tank_l,
            "own_product": extra.own_product,
            "organic_only": extra.organic_only,
            "nearby": list(extra.nearby),
            "sprays": [
                {"chemical_id": chemical_id(sp), "kind": sp.type, "days_ago": sp.days_ago, "outcome": sp.outcome}
                for sp in extra.sprays
            ],
        }
    advisory = build_advisory(analysis, area=use_area, area_unit=use_unit, spread=spread, **kw)
    wire = advisory.model_dump(by_alias=True)
    return st.translator.translate(wire, lang)


@router.get("/analysis/{analysis_id}/advisory", response_model=DualAdvisoryOut, response_model_by_alias=True, tags=["advice"])
def get_advisory(
    analysis_id: str,
    st: St,
    lang: Lang = "en",
    area: Annotated[float | None, Query(gt=0, le=500)] = None,
    area_unit: Annotated[AreaUnit | None, Query(alias="areaUnit")] = None,
    spread: Spread | None = None,
) -> dict:
    """Doses, safety, next steps and soil advice for one analysis, worked out by the decision engine
    (backend/cropwise_api/advisory). ``area`` and ``areaUnit`` default to what the farmer entered."""
    return _advisory(st, analysis_id, area=area, area_unit=area_unit, spread=spread, lang=lang)


@router.post("/analysis/{analysis_id}/advisory", response_model=DualAdvisoryOut, response_model_by_alias=True, tags=["advice"])
def post_advisory(analysis_id: str, body: AdvisoryRequestIn, st: St, lang: Lang = "en") -> dict:
    """The same advice as the GET, using what the farmer added: earlier sprays on this field (and whether they
    worked), days to the next picking, the sprayer tank size and a product already at home. All optional."""
    return _advisory(st, analysis_id, area=body.area, area_unit=body.area_unit, spread=body.spread, lang=lang, extra=body)


# ---------------------------------------------------------------- products (pack labels)
_IDENTIFY_MESSAGES = {
    "matched": "This is {name}. Tap \"Use this product\" to see if it fits your problem.",
    "strength_differs": "This has the same ingredients as {name}, but a different strength. If you use it, follow the dose on its pack, not ours.",
    "not_listed": "We found {actives}, but we have no checked advice for it. Follow the pack label and ask your KVK or agriculture officer before you spray it.",
    "unreadable": "We could not read the ingredient on this pack. Take a sharper photo of the side that says the ingredient and its %, or choose the product from the list.",
    "no_ocr": "Reading pack labels is not available on this server. Choose the product from the list instead.",
}


@router.post("/passport", response_model=PassportOut, tags=["passport"])
def issue_passport(body: PassportIn, st: St) -> dict:
    """A spray record for one field, with the safe-to-harvest day, as text, a QR code and a check code (see passport.py)."""
    from datetime import date, timedelta

    today = passport_rules.today_india()
    kb = load_knowledge()
    if body.crop_id not in kb.crops:
        raise HTTPException(status_code=422, detail={"fieldErrors": {"cropId": "unknown"}})
    sprays = []
    for i, s in enumerate(body.sprays):
        try:
            done = date.fromisoformat(s.done_on)
        except ValueError:
            raise HTTPException(status_code=422, detail={"fieldErrors": {f"sprays.{i}.doneOn": "invalid"}}) from None
        if done > today + timedelta(days=1) or done < today - timedelta(days=366):
            raise HTTPException(status_code=422, detail={"fieldErrors": {f"sprays.{i}.doneOn": "range"}})
        sprays.append({"product": s.product, "chemical_id": s.chemical_id, "type": s.type, "done_on": done, "phi_days": s.phi_days})
    return passport_rules.build(
        kb, st.settings.storage_dir, farmer_name=body.farmer_name, place=body.place, crop_id=body.crop_id,
        area=body.area, area_unit=body.area_unit, sprays=sprays, today=today,
    )


@router.post("/passport/verify", response_model=PassportVerifyOut, tags=["passport"])
def verify_passport(body: PassportVerifyIn, st: St) -> dict:
    """Is this record exactly as this server issued it? Anyone may ask; nothing is stored."""
    return passport_rules.verify(st.settings.storage_dir, body.text)


@router.post("/risk", response_model=RiskOut, tags=["advice"])
def disease_risk(body: RiskIn) -> dict:
    """Is the weather right for a disease on this crop? Rules in advisory/data/disease_risk.json (Smith and Hutton for
    late blight, Mills for apple scab, 10-10-10 for grape downy mildew, a rule of thumb for the rest) applied to the
    hourly weather the phone sends: the last 2 days and the next 3."""
    from datetime import datetime

    kb = load_knowledge()
    if body.crop_id not in kb.crops:
        raise HTTPException(status_code=422, detail={"fieldErrors": {"cropId": "unknown"}})
    rows = [{"time": h.time, "temp_c": h.temp_c, "rh_pct": h.rh_pct, "rain_mm": h.rain_mm} for h in body.hours]
    now = datetime.fromisoformat(body.now[:16]) if body.now else datetime.fromisoformat(max(r["time"] for r in rows)[:10] + "T12:00")
    return risk_rules.assess(body.crop_id, rows, now)


@router.get("/products", response_model=list[ProductOut], tags=["products"])
def list_products() -> list[dict]:
    """The chemical products the advice knows, for the app's "choose your product" list."""
    return product_rules.catalog()


@router.post("/products/identify", response_model=ProductIdentifyOut, tags=["products"])
def identify_product(body: ProductIdentifyIn, st: St) -> dict:
    """Which product is on this pack? Reads a label photo (upload kind ``label``) with the local OCR engine, or takes
    typed text, and matches the active ingredient and strength. Also says when the active is banned in India or not
    allowed on the crop."""
    if not body.upload_id and not (body.text and body.text.strip()):
        raise HTTPException(status_code=422, detail={"fieldErrors": {"uploadId": "required"}})
    lines: list[str] = []
    if body.upload_id:
        record = st.uploads.get(body.upload_id) if is_valid_id(body.upload_id) else None
        if record is None or record.kind != "label":
            raise HTTPException(status_code=422, detail={"fieldErrors": {"uploadId": "not_found" if record is None else "wrong_kind"}})
        read_text = getattr(st.soil_reader, "read_text", None)
        if read_text is None:
            return {"status": "unreadable", "actives": [], "strengths": [], "message": _IDENTIFY_MESSAGES["no_ocr"], "text": ""}
        data = st.uploads.read_bytes(body.upload_id)
        result = product_rules.Identified("unreadable")
        for degrees in (0, 90, 270, 180):  # packs are often photographed sideways
            try:
                lines = read_text(data, record.mime_type, degrees)
            except MlError:
                return {"status": "unreadable", "actives": [], "strengths": [], "message": _IDENTIFY_MESSAGES["no_ocr"], "text": ""}
            result = product_rules.identify("\n".join(lines), body.crop_id)
            if result.status != "unreadable":
                break
    else:
        lines = [body.text or ""]
        result = product_rules.identify(lines[0], body.crop_id)
    kb = load_knowledge()
    name = kb.chemicals[result.chemical_id]["formulation"] if result.chemical_id else None
    if result.status in ("banned", "restricted"):
        message = f"Do not use this. {result.note} Ask your KVK or agriculture officer for a safe product, and keep the pack away from food and children."
    else:
        message = _IDENTIFY_MESSAGES[result.status].format(name=name or "", actives=", ".join(result.actives) or "an ingredient")
    return {
        "status": result.status,
        "chemical_id": result.chemical_id,
        "name": name,
        "actives": result.actives,
        "strengths": result.strengths,
        "message": message,
        "text": "\n".join(lines)[:1500],
    }


@router.post("/advisory/{advisory_id}/save", tags=["advice"])
def save_advisory(advisory_id: str, st: St) -> dict:
    if st.repo.update(_analysis_id_of(advisory_id), saved=True) is None:
        raise _not_found("Advisory")
    return {"saved": True}


@router.get("/advisory/{advisory_id}/share", tags=["advice"])
def share_advisory(advisory_id: str, st: St, lang: Lang = "en") -> dict:
    """Plain text for WhatsApp, in the farmer's language when translation is available."""
    english = _advisory(st, _analysis_id_of(advisory_id), area=None, area_unit=None, spread=None, lang="en")
    unit_word = "hectare" if english["areaUnit"] == "hectare" else "acre"
    lines = st.translator.translate_texts(share_lines(english, unit_word), lang)
    return {"text": "\n".join(lines)}
