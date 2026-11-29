"""Area and dose arithmetic. Port of app/src/mock/engine/dosage.ts so the numbers on the screen
do not change when the demo engine is switched off."""
from __future__ import annotations

import math
from typing import Any

ACRES_PER_HECTARE = 2.471
KNAPSACK_L = 16

#: Spray volume rises with canopy size.
STAGE_WATER_FACTOR = {"vegetative": 0.7, "flowering": 0.85, "fruiting": 1.0}


def to_acres(area: float, unit: str) -> float:
    return area * ACRES_PER_HECTARE if unit == "hectare" else area


def per_unit_factor(unit: str) -> float:
    """Multiplier that turns a per-acre figure into one per the farmer's area unit."""
    return ACRES_PER_HECTARE if unit == "hectare" else 1.0


def round_smart(value: float) -> float:
    if value >= 1000:
        return float(round(value / 10) * 10)
    if value >= 100:
        return float(round(value / 5) * 5)
    if value >= 10:
        return float(round(value))
    return round(value * 10) / 10


def quantity(value: float, unit: str) -> dict[str, Any]:
    """Most readable unit: g to kg, ml to L, kg to tonnes."""
    if unit == "g" and value >= 1000:
        return {"value": round(value / 1000 * 100) / 100, "unit": "kg"}
    if unit == "ml" and value >= 1000:
        return {"value": round(value / 1000 * 100) / 100, "unit": "L"}
    if unit == "kg" and value >= 1000:
        return {"value": round(value / 1000 * 10) / 10, "unit": "t"}
    return {"value": round_smart(value), "unit": unit}


def dose_from_per_acre(per_acre: float, unit: str, area: float, area_unit: str) -> dict[str, Any]:
    acres = to_acres(area, area_unit)
    return {
        "per_area": quantity(per_acre * per_unit_factor(area_unit), unit),
        "total": quantity(per_acre * acres, unit),
    }


def round_money(inr: float) -> float:
    return float(round(inr / 10) * 10)


def tank_count(total_water_l: float, tank_l: float = KNAPSACK_L) -> int:
    return max(1, math.ceil(total_water_l / tank_l))
