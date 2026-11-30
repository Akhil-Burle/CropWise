"""Writes the advisories the web app's tests render (app/src/test/fixtures/advisories.json).
Run from backend/ after changing the engine or the knowledge base:  ../ml/.venv/bin/python tests/dump_fixtures.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from test_advisory import SOIL, advise, analysis  # noqa: E402

cases = {
    "late_blight": advise(analysis("potato", "potato_late_blight", stage="flowering", soil=SOIL, confirmed=True), spread="some"),
    "healthy": advise(analysis("tomato", None)),
    "unsure": advise(analysis("tomato", "tomato_early_blight", conf=0.5)),
    "virus": advise(analysis("tomato", "tomato_tomato_yellow_leaf_curl_virus")),
    # what the farmer added: a recent spray, a close picking date and a product at home
    "with_history": advise(
        analysis("tomato", "tomato_early_blight"),
        sprays=[{"chemical_id": "copper_oxychloride", "kind": "chemical", "days_ago": 4, "outcome": None}],
        harvest_in_days=14,
        own_product="chlorothalonil",
    ),
    "organic_only": advise(analysis("potato", "potato_late_blight"), organic_only=True, nearby=["water"]),
    "near_bees": advise(analysis("tomato", "tomato_tomato_yellow_leaf_curl_virus"), nearby=["bees", "livestock"], harvest_in_days=14),
    "harvest_soon": advise(analysis("tomato", "tomato_early_blight"), harvest_in_days=3, own_product="mancozeb"),
}
out = Path(__file__).resolve().parents[2] / "app" / "src" / "test" / "fixtures" / "advisories.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps({k: v.model_dump(by_alias=True) for k, v in cases.items()}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("wrote", out)
