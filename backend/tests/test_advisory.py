"""Decision-engine tests. Run from backend/:  ../ml/.venv/bin/python -m unittest discover -s tests -v"""
from __future__ import annotations

import csv
import itertools
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cropwise_api.advisory import build_advisory, load_knowledge  # noqa: E402
from cropwise_api.advisory.kb import KnowledgeBase, KnowledgeError, validate  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
KB = load_knowledge()
TODAY = date(2026, 6, 1)
NOW = datetime(2026, 6, 1, 6, 0, tzinfo=timezone.utc)
GOURDS = {"cucumber", "pumpkin", "watermelon", "bitter_gourd", "bottle_gourd", "ridge_gourd", "snake_gourd", "squash"}


def admitted_classes() -> list[str]:
    with (REPO / "ml" / "configs" / "label_mapping.csv").open(encoding="utf-8") as fh:
        return sorted({r["label"] for r in csv.DictReader(fh) if r["admit"] == "yes" and r["label"]})


def disease_id(label: str) -> str | None:
    crop, _, disease = label.partition("__leaf__")
    return None if disease == "healthy" else f"{crop}_{disease}"


def analysis(crop: str, disease: str | None, *, conf: float = 0.93, alts=None, stage: str = "fruiting",
             soil=None, confirmed: bool = False, photo_crop: str | None = None, leaf: bool = True) -> dict:
    diag = None
    if leaf:
        diag = {
            "cropId": photo_crop or crop, "diseaseId": disease, "name": "x", "isHealthy": disease is None,
            "confidence": conf, "confidenceThreshold": 0.7, "lowConfidence": conf < 0.7,
            "alternatives": alts if alts is not None else [{"diseaseId": None, "name": "Healthy", "probability": 0.02}],
        }
    return {
        "id": "an_" + "0" * 32, "cropId": crop, "growthStage": stage, "area": 2, "areaUnit": "acre", "saved": False,
        "soilConfirmed": confirmed, "soil": soil, "diagnosis": diag,
    }


def advise(a: dict, **kw):
    kw.setdefault("area", 2.0)
    kw.setdefault("area_unit", "acre")
    return build_advisory(a, today=TODAY, now=NOW, **kw)


SOIL = {
    "values": [
        {"key": "N", "value": 200, "status": "deficient"},
        {"key": "P", "value": 30, "status": "excess"},
        {"key": "K", "value": 150, "status": "sufficient"},
        {"key": "pH", "value": 6.0, "status": "deficient"},
        {"key": "EC", "value": 1.4, "status": "excess"},
        {"key": "OC", "value": 0.4, "status": "deficient"},
    ]
}


class KnowledgeBaseTests(unittest.TestCase):
    def test_loads_and_is_consistent(self) -> None:
        self.assertEqual(validate(KB), [])

    def test_every_class_the_model_can_name_has_a_record(self) -> None:
        missing = []
        for label in admitted_classes():
            did = disease_id(label)
            if did is not None and did not in KB.diseases:
                missing.append(did)
        self.assertEqual(missing, [], "diseases without a knowledge-base record")

    def test_every_crop_has_a_record(self) -> None:
        crops = {label.partition("__leaf__")[0] for label in admitted_classes()}
        self.assertEqual(sorted(crops - set(KB.crops)), [])

    def test_a_broken_reference_is_reported(self) -> None:
        bad = KnowledgeBase(
            crops=KB.crops, chemicals=KB.chemicals, agents=KB.agents, recipes=KB.recipes,
            groups={**KB.groups, "x": {**KB.groups["fungal_leaf_spot"], "chemical": ["nope"]}},
            diseases=KB.diseases, amendments=KB.amendments, sources=KB.sources,
        )
        problems = validate(bad)
        self.assertTrue(any("unknown id 'nope'" in p for p in problems))
        self.assertTrue(issubclass(KnowledgeError, Exception))


class DoseTests(unittest.TestCase):
    def test_mancozeb_dose_scales_with_area_and_stage(self) -> None:
        adv = advise(analysis("tomato", "tomato_early_blight"), spread="most")
        c = adv.chemical
        self.assertIsNotNone(c)
        # 2 g/L x 200 L/acre (fruiting, full canopy) = 400 g per acre, 800 g for 2 acres
        self.assertEqual((c.dose.per_area.value, c.dose.per_area.unit), (400.0, "g"))
        self.assertEqual((c.dose.total.value, c.dose.total.unit), (800.0, "g"))
        self.assertEqual(c.tank.dose_per_tank.value, 32.0)  # 2 g/L x 16 L
        self.assertEqual(c.tank.tank_count, 25)  # 400 L / 16 L
        young = advise(analysis("tomato", "tomato_early_blight", stage="vegetative"), spread="most")
        self.assertEqual(young.chemical.dose.per_area.value, 280.0)  # 0.7 x 200 L x 2 g

    def test_hectare_is_converted(self) -> None:
        acre = advise(analysis("tomato", "tomato_early_blight"), spread="most", area=1, area_unit="acre").chemical
        ha = advise(analysis("tomato", "tomato_early_blight"), spread="most", area=1, area_unit="hectare").chemical
        self.assertAlmostEqual(ha.dose.total.value / acre.dose.total.value, 2.471, delta=0.05)

    def test_safe_harvest_date_is_today_plus_waiting_period(self) -> None:
        c = advise(analysis("tomato", "tomato_early_blight"), spread="most").chemical
        self.assertEqual(c.safe_harvest_date, "2026-06-08")  # mancozeb, 7 days
        self.assertEqual(c.phi_days, 7)


class SafetyRuleTests(unittest.TestCase):
    def all_cases(self):
        for label in admitted_classes():
            crop = label.partition("__leaf__")[0]
            did = disease_id(label)
            for stage, spread in itertools.product(("vegetative", "flowering", "fruiting"), (None, "few", "some", "most")):
                yield crop, did, stage, spread

    def test_every_class_builds_for_every_stage_and_spread(self) -> None:
        count = 0
        for crop, did, stage, spread in self.all_cases():
            adv = advise(analysis(crop, did, stage=stage), spread=spread)
            self.assertTrue(adv.headline)
            self.assertTrue(adv.recommendation_text or adv.recommendation == "soil_only")
            self.assertTrue(adv.steps, f"{did} has no next steps")
            count += 1
        self.assertGreater(count, 1000)

    def test_unsuitable_products_are_never_offered(self) -> None:
        for crop, did, stage, spread in self.all_cases():
            adv = advise(analysis(crop, did, stage=stage), spread=spread)
            names = [a.name for a in adv.organic.agents]
            active = adv.chemical.active_ingredient if adv.chemical else ""
            if crop in GOURDS:
                self.assertFalse(any("sulphur" in n.lower() for n in names), f"sulphur on {crop}")
                self.assertNotIn("Sulphur", active, f"sulphur on {crop}")
            if crop == "peach":
                self.assertFalse(any("Bordeaux" in n for n in names))
                self.assertNotIn("Copper", active)
            if crop == "malabar_spinach":
                self.assertIsNone(adv.chemical, "no spray on a daily-picked leafy crop")
            if crop in {"apple", "grape", "cherry", "peach", "guava", "lemon", "papaya", "banana"}:
                self.assertNotIn("Chlorothalonil", active)

    def test_no_chemical_when_the_diagnosis_cannot_be_trusted(self) -> None:
        low = advise(analysis("tomato", "tomato_early_blight", conf=0.5), spread="most")
        self.assertIsNone(low.chemical)
        self.assertEqual(low.chemical_unavailable_reason, "low_confidence")
        self.assertEqual(low.recommendation, "see_expert")
        self.assertEqual(low.confidence_tier, "unsure")
        close = advise(
            analysis("tomato", "tomato_early_blight", conf=0.50 + 0.25,
                     alts=[{"diseaseId": "tomato_late_blight", "name": "Late blight", "probability": 0.70}]),
            spread="most",
        )
        self.assertIsNone(close.chemical)
        self.assertIn("Close call", [r.title for r in close.rationale])
        wrong = advise(analysis("potato", "tomato_early_blight", photo_crop="tomato"), spread="most")
        self.assertIsNone(wrong.chemical)
        self.assertEqual(wrong.recommendation, "see_expert")
        self.assertIn("not potato", wrong.headline)

    def test_similar_problems_in_one_group_do_not_block_advice(self) -> None:
        adv = advise(
            analysis("tomato", "tomato_early_blight", conf=0.75,
                     alts=[{"diseaseId": "tomato_septoria_leaf_spot", "name": "Septoria leaf spot", "probability": 0.20}]),
            spread="most",
        )
        self.assertIsNotNone(adv.chemical)

    def test_unknown_disease_gets_no_spray(self) -> None:
        adv = advise(analysis("tomato", "tomato_never_heard_of_it"), spread="most")
        self.assertIsNone(adv.chemical)
        self.assertIn(adv.recommendation, {"investigate"})

    def test_viruses_get_an_insect_spray_only_when_an_insect_carries_them(self) -> None:
        whitefly = advise(analysis("tomato", "tomato_tomato_yellow_leaf_curl_virus"))
        self.assertIsNotNone(whitefly.chemical)
        self.assertIn("insects", whitefly.chemical.why)
        self.assertEqual(whitefly.recommendation, "remove_and_protect")
        for did in ("tomato_tomato_mosaic_virus", "tomato_spotted_wilt"):
            adv = advise(analysis("tomato", did))
            self.assertIsNone(adv.chemical, did)
            self.assertEqual(adv.chemical_unavailable_reason, "no_cure")

    def test_soil_borne_and_incurable_problems_go_to_an_expert(self) -> None:
        for crop, did in (("eggplant", "eggplant_verticillium_wilt"), ("lemon", "lemon_greening"), ("grape", "grape_esca_black_measles")):
            adv = advise(analysis(crop, did))
            self.assertEqual(adv.recommendation, "see_expert", did)
            self.assertIsNone(adv.chemical, did)
            self.assertEqual(adv.chemical_unavailable_reason, "no_cure", did)
            self.assertEqual(adv.urgency, "high")

    def test_healthy_leaf_gets_no_spray(self) -> None:
        adv = advise(analysis("tomato", None))
        self.assertTrue(adv.is_healthy)
        self.assertEqual(adv.recommendation, "monitor")
        self.assertEqual(adv.urgency, "none")
        self.assertIsNone(adv.chemical)
        self.assertEqual(adv.chemical_unavailable_reason, "healthy")
        self.assertEqual(adv.organic.agents, [])
        self.assertIn("looks healthy", adv.headline)

    def test_unsure_healthy_answer_is_not_announced_as_healthy(self) -> None:
        adv = advise(analysis("tomato", None, conf=0.55, alts=[{"diseaseId": "tomato_early_blight", "name": "Early blight", "probability": 0.40}]))
        self.assertFalse(adv.is_healthy)
        self.assertIn("not sure", adv.headline)
        self.assertEqual(adv.recommendation, "see_expert")

    def test_nutrient_and_symptom_problems_are_investigated_not_sprayed(self) -> None:
        for crop, did in (("chilli", "chilli_nutrient_deficiency_unspecified"), ("okra", "okra_leaf_curl_symptoms")):
            adv = advise(analysis(crop, did))
            self.assertEqual(adv.recommendation, "investigate")
            self.assertIsNone(adv.chemical)
            self.assertEqual(adv.chemical_unavailable_reason, "symptom_only")


class DecisionTests(unittest.TestCase):
    def test_spread_changes_the_recommendation(self) -> None:
        got = {s: advise(analysis("tomato", "tomato_early_blight"), spread=s).recommendation for s in (None, "few", "some", "most")}
        self.assertEqual(got, {None: "organic_first", "few": "organic_first", "some": "combined", "most": "chemical_advised"})

    def test_fast_diseases_never_wait(self) -> None:
        for spread in (None, "few"):
            adv = advise(analysis("potato", "potato_late_blight"), spread=spread)
            self.assertEqual(adv.recommendation, "combined")
            self.assertEqual(adv.urgency, "high")

    def test_no_chemical_option_falls_back_to_organic(self) -> None:
        adv = advise(analysis("malabar_spinach", "malabar_spinach_anthracnose"), spread="most")
        self.assertIsNone(adv.chemical)
        self.assertEqual(adv.recommendation, "combined")
        self.assertIn("picked and eaten", adv.chemical_note)

    def test_fruiting_stage_warns_to_pick_ripe_fruit_first(self) -> None:
        fruiting = advise(analysis("tomato", "tomato_early_blight", stage="fruiting"), spread="most")
        early = advise(analysis("tomato", "tomato_early_blight", stage="vegetative"), spread="most")
        self.assertIn("ripe fruit", fruiting.chemical.warnings[0])
        self.assertNotIn("ripe fruit", early.chemical.warnings[0])

    def test_steps_run_from_today_and_end_with_a_new_photo(self) -> None:
        adv = advise(analysis("tomato", "tomato_early_blight"), spread="some")
        days = [s.day_offset for s in adv.steps]
        self.assertEqual(days, sorted(days))
        self.assertEqual(days[0], 0)
        self.assertEqual(adv.steps[-1].day_offset, 14)

    def test_soil_advice_needs_confirmed_values(self) -> None:
        unconfirmed = advise(analysis("tomato", "tomato_early_blight", soil=SOIL, confirmed=False))
        self.assertEqual(unconfirmed.organic.amendments, [])
        self.assertIn("Confirm your soil values", [s.title for s in unconfirmed.steps])
        confirmed = advise(analysis("tomato", "tomato_early_blight", soil=SOIL, confirmed=True))
        products = {a.id for a in confirmed.organic.amendments}
        self.assertEqual(products, {"n-vermicompost", "n-azospirillum", "p-skip", "ph-lime", "ec-leach", "oc-fym"})
        titles = " ".join(r.title for r in confirmed.rationale)
        self.assertIn("Nitrogen (N): 200 is low", titles)

    def test_soil_is_linked_to_the_disease_only_where_it_applies(self) -> None:
        adv = advise(analysis("tomato", "tomato_early_blight", soil=SOIL, confirmed=True))
        link = [r for r in adv.rationale if r.title.startswith("Nitrogen")][0]
        self.assertIn("short of nitrogen", link.detail)

    def test_soil_only_when_there_is_no_leaf_photo(self) -> None:
        adv = advise(analysis("tomato", None, leaf=False, soil=SOIL, confirmed=True))
        self.assertEqual(adv.recommendation, "soil_only")
        self.assertEqual(adv.chemical_unavailable_reason, "no_diagnosis")
        self.assertTrue(adv.organic.amendments)

    def test_knowledge_status_is_shown_as_draft(self) -> None:
        adv = advise(analysis("tomato", "tomato_early_blight"))
        self.assertEqual(adv.knowledge.status, "draft")
        self.assertIn("not yet been checked", adv.disclaimer)

    def test_generation_is_deterministic(self) -> None:
        a = advise(analysis("tomato", "tomato_early_blight", soil=SOIL, confirmed=True), spread="some")
        b = advise(analysis("tomato", "tomato_early_blight", soil=SOIL, confirmed=True), spread="some")
        self.assertEqual(a.model_dump(), b.model_dump())

    def test_wire_format_is_camel_case_with_class_key(self) -> None:
        wire = advise(analysis("tomato", "tomato_early_blight"), spread="most").model_dump(by_alias=True)
        self.assertIn("recommendationText", wire)
        self.assertEqual(wire["chemical"]["toxicity"]["class"], "green")
        self.assertIn("dosePerTank", wire["chemical"]["tank"])


if __name__ == "__main__":
    unittest.main()
