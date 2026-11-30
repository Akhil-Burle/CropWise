"""Disease risk from the weather: a warning before the disease shows up, from rules in data/disease_risk.json.

Input is the hourly weather the phone already fetches for the farm (the last two days and the next few): temperature,
relative humidity and rain. Output is one answer for the farmer's crop: ``none``, ``moderate`` or ``high``, when
(``recent``, ``now`` or ``coming``), and the numbers behind it so the app can show them.

Plain rules, no model, no network, the same input always gives the same answer. Three rules are published forecasting
rules (Smith and Hutton for late blight, the Mills table for apple scab, the 10-10-10 rule for grape downy mildew); one is
a general rule of thumb that can only say ``moderate``. Leaf wetness is not forecast, so "wet" is read from the hourly
humidity (and rain). The rules are drafts: none was checked against disease in Indian fields.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Any

from .kb import DATA_DIR, KnowledgeBase, KnowledgeError, load as load_kb

METHODS = {"wet_days", "wet_period", "rain_day"}
LEVELS = ("high", "moderate")
#: days before today and after today the weather is read for
DAYS_BEFORE, DAYS_AFTER = 2, 3
#: a day needs this many valid hours to be judged
MIN_HOURS_PER_DAY = 20
#: an hour is wet when it rained at least this much (mm)
WET_RAIN_MM = 0.1
#: a wet spell with this share of the hours needed is "moderate"
MODERATE_SHARE = 0.75


@dataclass(frozen=True)
class Hour:
    time: datetime  # local wall-clock, as in the forecast
    temp_c: float | None
    rh_pct: float | None
    rain_mm: float | None


def parse_hours(rows: list[dict[str, Any]]) -> list[Hour]:
    out = []
    for r in rows:
        out.append(Hour(datetime.fromisoformat(str(r["time"])[:16]), r.get("temp_c"), r.get("rh_pct"), r.get("rain_mm")))
    return sorted(out, key=lambda h: h.time)


@lru_cache(maxsize=1)
def load() -> dict[str, dict[str, Any]]:
    rules = {k: v for k, v in json.loads((DATA_DIR / "disease_risk.json").read_text(encoding="utf-8"))["rules"].items()}
    problems = validate(rules, load_kb())
    if problems:
        raise KnowledgeError(problems)
    return rules


def validate(rules: dict[str, dict[str, Any]], kb: KnowledgeBase) -> list[str]:
    p: list[str] = []
    for rid, r in rules.items():
        if r.get("method") not in METHODS:
            p.append(f"risk rule {rid}: method must be one of {sorted(METHODS)}")
        if r.get("basis") not in {"published", "rule_of_thumb"} or not r.get("citation"):
            p.append(f"risk rule {rid}: basis (published or rule_of_thumb) and citation are required")
        for crop in r.get("crops", []):
            if crop != "*" and crop not in kb.crops:
                p.append(f"risk rule {rid}: unknown crop {crop!r}")
        for did in r.get("diseaseIds", []):
            if did not in kb.diseases:
                p.append(f"risk rule {rid}: unknown disease {did!r}")
        if r.get("method") == "wet_period":
            table = r.get("table") or []
            if not table or any(len(row) != 2 for row in table) or [row[0] for row in table] != sorted(row[0] for row in table):
                p.append(f"risk rule {rid}: table must be [temperature F, hours] rows, coolest first")
        else:
            levels = r.get("levels") or []
            if not levels or any(lv.get("level") not in LEVELS or not isinstance(lv.get("days"), int) or lv["days"] < 1 for lv in levels):
                p.append(f"risk rule {rid}: levels need a level (high or moderate) and a number of days")
        if r.get("method") == "wet_days" and any(not isinstance(lv.get("hours"), (int, float)) for lv in r.get("levels", [])):
            p.append(f"risk rule {rid}: wet_days levels need hours")
    if "wet_weather" not in rules:
        p.append("risk rule wet_weather (the general rule for crops without their own) is required")
    return p


def rule_for(crop_id: str, rules: dict[str, dict[str, Any]] | None = None) -> tuple[str, dict[str, Any]]:
    rules = rules or load()
    for rid, r in rules.items():
        if crop_id in r["crops"]:
            return rid, r
    return "wet_weather", rules["wet_weather"]


# ----------------------------------------------------------------------------- reading the weather


def _is_wet(h: Hour, rule: dict[str, Any]) -> bool:
    if h.rh_pct is not None and h.rh_pct >= rule.get("rhPct", 90):
        return True
    return rule.get("wet") == "rh_or_rain" and h.rain_mm is not None and h.rain_mm >= WET_RAIN_MM


def _by_day(hours: list[Hour], today: date) -> dict[date, list[Hour]]:
    days: dict[date, list[Hour]] = {}
    for h in hours:
        d = h.time.date()
        if today - timedelta(days=DAYS_BEFORE) <= d <= today + timedelta(days=DAYS_AFTER):
            days.setdefault(d, []).append(h)
    return days


def _phase(start: date, end: date, today: date) -> str:
    if start > today:
        return "coming"
    return "recent" if end < today else "now"


def _runs(flags: dict[date, bool]) -> list[tuple[date, date]]:
    """Maximal runs of consecutive qualifying dates."""
    out: list[tuple[date, date]] = []
    start = prev = None
    for d in sorted(flags):
        if flags[d] and prev is not None and d == prev + timedelta(days=1) and start is not None:
            prev = d
        elif flags[d]:
            if start is not None:
                out.append((start, prev))  # type: ignore[arg-type]
            start = prev = d
        else:
            if start is not None:
                out.append((start, prev))  # type: ignore[arg-type]
            start = prev = None
    if start is not None:
        out.append((start, prev))  # type: ignore[arg-type]
    return out


def _best_run(runs: list[tuple[date, date]], need: int, today: date) -> tuple[date, date] | None:
    """The latest run of at least ``need`` days that still matters (not over before yesterday)."""
    ok = [(s, e) for s, e in runs if (e - s).days + 1 >= need and e >= today - timedelta(days=1)]
    return max(ok, key=lambda r: r[1]) if ok else None


def _wet_days(rule: dict[str, Any], days: dict[date, list[Hour]], today: date) -> dict[str, Any] | None:
    for lv in rule["levels"]:
        flags: dict[date, bool] = {}
        facts: dict[date, dict[str, float]] = {}
        for d, hs in days.items():
            valid = [h for h in hs if h.rh_pct is not None and h.temp_c is not None]
            if len(valid) < MIN_HOURS_PER_DAY:
                flags[d] = False
                continue
            wet = sum(1 for h in valid if _is_wet(h, rule))
            temps = [h.temp_c for h in valid if h.temp_c is not None]
            ok = wet >= lv["hours"]
            if "minTempC" in rule:
                ok = ok and min(temps) >= rule["minTempC"]
            if "meanTempBand" in rule:
                mean = sum(temps) / len(temps)
                ok = ok and rule["meanTempBand"][0] <= mean <= rule["meanTempBand"][1]
            flags[d] = ok
            facts[d] = {"wet_hours": wet, "min_temp_c": min(temps), "mean_temp_c": sum(temps) / len(temps)}
        run = _best_run(_runs(flags), lv["days"], today)
        if run:
            s, e = run
            span = [facts[s + timedelta(days=i)] for i in range((e - s).days + 1)]
            return {
                "level": lv["level"], "from": s, "to": e, "phase": _phase(s, e, today),
                "facts": {"days": len(span), "wetHours": [int(x["wet_hours"]) for x in span], "minTempC": round(min(x["min_temp_c"] for x in span)), "neededHours": lv["hours"]},
            }
    return None


def _needed_hours(table: list[list[float]], mean_c: float) -> float | None:
    """Hours of wetting needed at this mean temperature: the row at or just below it (the safer, shorter wait)."""
    f = mean_c * 9 / 5 + 32
    if f < table[0][0]:
        return None
    row = max((r for r in table if r[0] <= f), key=lambda r: r[0])
    return float(row[1])


def _wet_period(rule: dict[str, Any], hours: list[Hour], today: date) -> dict[str, Any] | None:
    lo, hi = today - timedelta(days=DAYS_BEFORE), today + timedelta(days=DAYS_AFTER)
    spells: list[list[Hour]] = []
    cur: list[Hour] = []
    prev: Hour | None = None
    for h in hours:
        if not (lo <= h.time.date() <= hi):
            continue
        adjacent = prev is not None and h.time - prev.time == timedelta(hours=1)
        if _is_wet(h, rule) and (not cur or adjacent):
            cur.append(h)
        else:
            if cur:
                spells.append(cur)
            cur = [h] if _is_wet(h, rule) else []
        prev = h
    if cur:
        spells.append(cur)
    best: dict[str, Any] | None = None
    for sp in spells:
        temps = [h.temp_c for h in sp if h.temp_c is not None]
        if not temps:
            continue
        mean = sum(temps) / len(temps)
        need = _needed_hours(rule["table"], mean)
        end = sp[-1].time.date()
        if need is None or end < today - timedelta(days=1):
            continue
        share = len(sp) / need
        level = "high" if share >= 1 else "moderate" if share >= MODERATE_SHARE else None
        if level and (best is None or (level == "high" and best["level"] != "high") or (level == best["level"] and share > best["share"])):
            s = sp[0].time.date()
            best = {"level": level, "from": s, "to": end, "phase": _phase(s, end, today), "share": share,
                    "facts": {"spellHours": len(sp), "neededHours": int(need), "meanTempC": round(mean)}}
    if best:
        best.pop("share")
    return best


def _rain_day(rule: dict[str, Any], days: dict[date, list[Hour]], today: date) -> dict[str, Any] | None:
    flags: dict[date, bool] = {}
    facts: dict[date, dict[str, float]] = {}
    for d, hs in days.items():
        valid = [h for h in hs if h.temp_c is not None]
        if len(valid) < MIN_HOURS_PER_DAY:
            flags[d] = False
            continue
        rain = sum(h.rain_mm or 0 for h in hs)
        mean = sum(h.temp_c for h in valid if h.temp_c is not None) / len(valid)
        flags[d] = rain >= rule["minRainMm"] and mean >= rule["minMeanTempC"]
        facts[d] = {"rain_mm": rain, "mean_temp_c": mean}
    for lv in rule["levels"]:
        run = _best_run(_runs(flags), lv["days"], today)
        if run:
            s, e = run
            span = [facts[s + timedelta(days=i)] for i in range((e - s).days + 1)]
            return {"level": lv["level"], "from": s, "to": e, "phase": _phase(s, e, today),
                    "facts": {"days": len(span), "rainMm": [round(x["rain_mm"]) for x in span], "meanTempC": round(sum(x["mean_temp_c"] for x in span) / len(span))}}
    return None


def assess(crop_id: str, rows: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """Risk for one crop from hourly weather. ``rows``: {time, temp_c, rh_pct, rain_mm}; ``now``: local wall-clock."""
    rid, rule = rule_for(crop_id)
    hours = parse_hours(rows)
    today = now.date()
    days = _by_day(hours, today)
    if rule["method"] == "wet_days":
        found = _wet_days(rule, days, today)
    elif rule["method"] == "wet_period":
        found = _wet_period(rule, hours, today)
    else:
        found = _rain_day(rule, days, today)
    judged = sum(1 for hs in days.values() if len(hs) >= MIN_HOURS_PER_DAY)
    out: dict[str, Any] = {
        "crop_id": crop_id,
        "rule_id": rid,
        "basis": rule["basis"],
        # "Check my crop" can help when the rule names a disease the model knows, or is the general one
        "can_diagnose": bool(rule["diseaseIds"]) or rid == "wet_weather",
        "level": found["level"] if found else "none",
        "phase": found["phase"] if found else None,
        "from_date": found["from"].isoformat() if found else None,
        "to_date": found["to"].isoformat() if found else None,
        "facts": found["facts"] if found else {},
        "days_checked": judged,
        "citation": rule["citation"],
    }
    return out
