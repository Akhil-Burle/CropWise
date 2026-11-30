"""The spray passport: a plain record of what was sprayed on a field and when it is safe to harvest, that a buyer, mandi
agent or organic certifier can read, and that shows if it was changed afterwards.

What it is. The farmer's own record (the sprays marked done in the app), worked out by the same rules as the advice:
waiting periods from the knowledge base (never the farmer's guess, when the product is known), the safe-to-harvest
day, and how long the field has had no chemical spray. It is written as plain English text. The last line is a check
code: an HMAC (SHA-256, a secret key kept in backend/storage/passport.key) of every line above it. Anyone with the
text can ask this server to check it (POST /passport/verify), and any change to a date, a product or a name makes
the check fail.

What it is not. It does not prove the farmer sprayed what they say: it is self-reported, and the text says so. The
check only proves the record has not been altered since this server issued it, and only this server can say so. A
college, KVK or cooperative running the server could stand behind the records it issues; this one does not.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import segno

from .advisory import products as product_rules
from .advisory.kb import KnowledgeBase

IST = timezone(timedelta(hours=5, minutes=30))
MAX_PHI_DAYS = 180
CHECK_PREFIX = "Check: "
HEADER = "CROPWISE SPRAY RECORD"
SELF_REPORTED = "Self-reported by the farmer. The check code shows this record was not changed after it was issued."
_CTRL = re.compile(r"[\x00-\x1f\x7f]+")


def today_india() -> date:
    return datetime.now(IST).date()


def clean(text: str, limit: int = 120) -> str:
    return _CTRL.sub(" ", text).strip()[:limit]


def nice_date(d: date) -> str:
    return f"{d.day} {d.strftime('%b %Y')}"


def _key(storage_dir: Path) -> bytes:
    path = storage_dir / "passport.key"
    if not path.is_file():
        storage_dir.mkdir(parents=True, exist_ok=True)
        path.write_bytes(secrets.token_bytes(32))
        path.chmod(0o600)
    return path.read_bytes()


def canonical(text: str) -> list[str]:
    """The lines of a record the way they were signed: no carriage returns, no trailing spaces, no blank end."""
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return lines


def code_for(storage_dir: Path, body_lines: list[str]) -> str:
    mac = hmac.new(_key(storage_dir), "\n".join(body_lines).encode("utf-8"), hashlib.sha256).digest()
    raw = base64.b32encode(mac).decode("ascii")[:12]
    return "-".join(raw[i : i + 4] for i in range(0, 12, 4))


def verify(storage_dir: Path, text: str) -> dict[str, Any]:
    lines = canonical(text)
    if not lines or not lines[-1].startswith(CHECK_PREFIX) or not lines[0].startswith(HEADER):
        return {"valid": False, "reason": "not_a_record"}
    given = lines[-1][len(CHECK_PREFIX):].strip().upper()
    ok = hmac.compare_digest(given, code_for(storage_dir, lines[:-1]))
    return {"valid": ok, "reason": None if ok else "changed", "lines": lines[:-1] if ok else []}


def build(
    kb: KnowledgeBase,
    storage_dir: Path,
    *,
    farmer_name: str,
    place: str,
    crop_id: str,
    area: float,
    area_unit: str,
    sprays: list[dict[str, Any]],
    today: date | None = None,
) -> dict[str, Any]:
    """``sprays``: {product, chemical_id | None, type ('chemical' | 'organic'), done_on (date), phi_days | None}."""
    today = today or today_india()
    crop = kb.crops.get(crop_id) or {"name": crop_id.replace("_", " ").capitalize()}
    rows: list[dict[str, Any]] = []
    for s in sprays:
        chem_id = None
        if s["type"] == "chemical":
            chem_id = s.get("chemical_id") if s.get("chemical_id") in kb.chemicals else product_rules.match_name(s["product"], kb=kb)
        if chem_id:
            product = kb.chemicals[chem_id]["active"]
            phi: int | None = int(kb.chemicals[chem_id]["phiDays"])
        else:
            product = clean(s["product"])
            phi = 0 if s["type"] == "organic" else (min(MAX_PHI_DAYS, int(s["phi_days"])) if s.get("phi_days") is not None else None)
        done_on: date = s["done_on"]
        rows.append({
            "date": done_on, "product": product, "type": s["type"], "chemical_id": chem_id, "phi_days": phi,
            "safe_from": done_on + timedelta(days=phi) if phi is not None else None,
        })
    rows.sort(key=lambda r: r["date"], reverse=True)
    chem = [r for r in rows if r["type"] == "chemical"]
    unknown = [r for r in chem if r["phi_days"] is None]
    safe_from = max((r["safe_from"] for r in chem if r["safe_from"]), default=None)
    if unknown:
        status = "unknown"
    elif not chem:
        status = "no_chemical"
    elif safe_from and safe_from > today:
        status = "wait"
    else:
        status = "safe"
    last_chem = max((r["date"] for r in chem), default=None)

    area_text = f"{area:g} {area_unit}" + ("" if area == 1 else "s")
    lines = [
        HEADER,
        f"Farmer: {clean(farmer_name, 80)}, {clean(place, 120)}",
        f"Crop: {crop['name']}, {area_text}",
        f"Issued: {nice_date(today)}",
    ]
    if status == "wait":
        lines.append(f"Status: NOT safe to harvest before {nice_date(safe_from)}")  # type: ignore[arg-type]
    elif status == "safe":
        lines.append(f"Status: Safe to harvest now (last chemical spray {nice_date(last_chem)}; waiting period over)")  # type: ignore[arg-type]
    elif status == "no_chemical":
        lines.append("Status: No chemical spray recorded")
    else:
        lines.append("Status: Waiting period unknown for a chemical spray; ask the farmer or an agriculture officer")
    if rows:
        lines.append("Sprays (newest first):")
        for i, r in enumerate(rows, 1):
            if r["type"] == "organic":
                lines.append(f"{i}. {nice_date(r['date'])} - {r['product']} (organic)")
            elif r["phi_days"] is None:
                lines.append(f"{i}. {nice_date(r['date'])} - {r['product']} (chemical), waiting period unknown")
            else:
                lines.append(f"{i}. {nice_date(r['date'])} - {r['product']} (chemical), wait {r['phi_days']} days, safe from {nice_date(r['safe_from'])}")
    else:
        lines.append("Sprays: none recorded")
    lines.append(SELF_REPORTED)
    code = code_for(storage_dir, lines)
    text = "\n".join([*lines, f"{CHECK_PREFIX}{code}"])
    qr = segno.make(text, error="m", boost_error=False)
    return {
        "issued_on": today.isoformat(),
        "crop_name": crop["name"],
        "status": status,
        "safe_from": safe_from.isoformat() if safe_from else None,
        "days_to_safe": max(0, (safe_from - today).days) if safe_from else 0,
        "last_chemical_days_ago": (today - last_chem).days if last_chem else None,
        "chemical_count": len(chem),
        "organic_count": len(rows) - len(chem),
        "sprays": [
            {"date": r["date"].isoformat(), "product": r["product"], "type": r["type"], "phi_days": r["phi_days"],
             "safe_from": r["safe_from"].isoformat() if r["safe_from"] else None}
            for r in rows
        ],
        "text": text,
        "code": code,
        "qr": qr.svg_data_uri(scale=5, border=2, dark="#1d261f"),
    }
