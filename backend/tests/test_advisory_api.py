"""API and translation tests (no model, no network). Run from backend/:  python -m pytest tests  (or python -m unittest discover -s tests -v)"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from cropwise_api.advisory.translate import (  # noqa: E402
    AdvisoryTranslator,
    GeminiClient,
    TranslationCache,
    check,
    collect,
    numbers,
)
from cropwise_api.config import Settings  # noqa: E402
from cropwise_api.main import create_app  # noqa: E402
from cropwise_api.storage import new_id  # noqa: E402

GLOSSARY = {"keep": ["Mancozeb", "Trichoderma", "NSKE"], "preferred": {"early blight": {"hi": "अगेती झुलसा"}}}


def record(analysis_id: str, **over) -> dict:
    base = {
        "id": analysis_id, "createdAt": "2026-06-01T06:00:00+00:00", "farmId": "farm-1", "cropId": "tomato", "cropName": "Tomato",
        "growthStage": "fruiting", "area": 2, "areaUnit": "acre", "soilConfirmed": False,
        "diagnosis": {
            "id": "dx-1", "cropId": "tomato", "diseaseId": "tomato_early_blight", "name": "Early blight", "scientificName": None,
            "isHealthy": False, "confidence": 0.95, "confidenceThreshold": 0.7, "lowConfidence": False,
            "alternatives": [{"diseaseId": None, "name": "Healthy", "probability": 0.01}], "description": "", "symptoms": [],
            "severity": None, "affectedAreaPct": None, "leafImageUrl": None, "contentLang": "en", "modelId": "m", "runId": "r",
        },
    }
    base.update(over)
    return base


KEEP_WORDS = {"Mancozeb", "Trichoderma", "NSKE", "WP", "g"}


def hindi(s: str) -> str:
    """A pretend translation: every English word becomes Hindi, numbers and product names stay."""
    return re.sub(r"[A-Za-z][A-Za-z0-9%\-']*", lambda m: m.group() if m.group() in KEEP_WORDS else "हिंदी", s)


def fake_gemini(translate):
    """A Gemini client whose HTTP layer calls ``translate(source) -> text``. Records every request."""
    calls: list[dict] = []

    def post(url, headers, body, timeout):
        payload = json.loads(body)
        prompt = payload["contents"][0]["parts"][0]["text"]
        batch = json.loads(prompt[prompt.rindex('{"0"'):])
        calls.append({"url": url, "key": headers["x-goog-api-key"], "batch": batch, "config": payload["generationConfig"]})
        out = {k: translate(v) for k, v in batch.items()}
        reply = {"candidates": [{"content": {"parts": [{"text": json.dumps(out, ensure_ascii=False)}]}}]}
        return 200, json.dumps(reply).encode()

    return GeminiClient("secret-key", "test-model", post=post), calls


class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        settings = replace(Settings(), storage_dir=Path(self.tmp.name), preload_model=False, soil_reader="unavailable", gemini_api_key="")
        self.app = create_app(settings)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.repo = self.app.state.cropwise.repo
        self.id = new_id("an")
        self.repo.save(record(self.id))

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self.tmp.cleanup()

    def test_advisory_endpoint_returns_the_engine_output(self) -> None:
        r = self.client.get(f"/api/analysis/{self.id}/advisory", params={"spread": "most"})
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["id"], f"adv-{self.id}")
        self.assertEqual(body["recommendation"], "chemical_advised")
        self.assertEqual(body["chemical"]["toxicity"]["class"], "green")
        self.assertEqual(body["chemical"]["dose"]["total"], {"value": 800.0, "unit": "g"})
        self.assertEqual(body["contentLang"], "en")
        self.assertEqual(body["knowledge"]["status"], "draft")

    def test_area_can_be_overridden_and_is_validated(self) -> None:
        r = self.client.get(f"/api/analysis/{self.id}/advisory", params={"area": 1, "areaUnit": "acre", "spread": "most"})
        self.assertEqual(r.json()["chemical"]["dose"]["total"]["value"], 400.0)
        self.assertEqual(self.client.get(f"/api/analysis/{self.id}/advisory", params={"area": 900}).status_code, 422)
        self.assertEqual(self.client.get(f"/api/analysis/{self.id}/advisory", params={"spread": "lots"}).status_code, 422)

    def test_unknown_analysis_is_404(self) -> None:
        self.assertEqual(self.client.get(f"/api/analysis/{new_id('an')}/advisory").status_code, 404)

    def test_other_language_without_a_key_is_served_in_english(self) -> None:
        r = self.client.get(f"/api/analysis/{self.id}/advisory", params={"lang": "hi"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["contentLang"], "en")
        self.assertIsNone(r.json().get("machineTranslated"))

    def test_save_marks_the_analysis_saved(self) -> None:
        self.assertFalse(self.client.get(f"/api/analysis/{self.id}/advisory").json()["saved"])
        self.assertEqual(self.client.post(f"/api/advisory/adv-{self.id}/save").json(), {"saved": True})
        self.assertTrue(self.client.get(f"/api/analysis/{self.id}/advisory").json()["saved"])

    def test_share_text_has_the_key_facts(self) -> None:
        text = self.client.get(f"/api/advisory/adv-{self.id}/share").json()["text"]
        self.assertIn("early blight", text.lower())
        self.assertIn("Do not harvest for 7 days", text)
        self.assertIn("draft", text)

    def test_health_reports_knowledge_and_translation(self) -> None:
        body = self.client.get("/api/health").json()
        self.assertEqual(body["knowledge"], "draft")
        self.assertEqual(body["translation"], "off")

    def test_leaf_failure_with_soil_gives_soil_advice(self) -> None:
        analysis_id = new_id("an")
        self.repo.save(record(analysis_id, diagnosis=None, diagnosisError={"code": "SERVER"}, soilConfirmed=True,
                              soil={"readings": {"N": {"value": 150, "confidence": None, "region": None, "reason": None}}, "labName": None, "sampleDate": None, "error": None, "engine": None},
                              soilUploadId=None))
        body = self.client.get(f"/api/analysis/{analysis_id}/advisory").json()
        self.assertEqual(body["recommendation"], "soil_only")
        self.assertEqual(body["chemicalUnavailableReason"], "no_diagnosis")


class TranslationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = TranslationCache(Path(self.tmp.name))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    @staticmethod
    def advisory() -> dict:
        return {
            "headline": "Your tomato has early blight",
            "recommendationText": "Spray again after 7 days. Use 800 g of Mancozeb for your 2 acres.",
            "chemical": {"activeIngredient": "Mancozeb 75% WP", "phiDays": 7, "why": "Mancozeb is a standard choice."},
            "steps": [{"when": "today", "dayOffset": 0, "title": "Clean up", "detail": "Wait 7 days before you harvest."}],
            "organic": {"culturalPractices": ["Water at the base of the plants in the morning."], "recipes": [{"steps": ["Soak the kernels overnight."]}]},
            "knowledge": {"sources": [{"title": "CIB&RC label claims", "org": "Government of India"}]},
            "contentLang": "en",
        }

    def test_collect_finds_only_farmer_text(self) -> None:
        found = {s for _, s in collect(self.advisory())}
        self.assertIn("Your tomato has early blight", found)
        self.assertIn("Soak the kernels overnight.", found)
        self.assertIn("Wait 7 days before you harvest.", found)
        self.assertNotIn("Mancozeb 75% WP", found)  # active ingredient stays as written
        self.assertNotIn("CIB&RC label claims", found)  # official source names stay as written
        self.assertNotIn("today", found)

    def test_checks_catch_changed_numbers_and_lost_names(self) -> None:
        keep = ["Mancozeb"]
        src = "Use 800 g of Mancozeb for your 2 acres."
        self.assertIsNone(check(src, "आपके 2 एकड़ के लिए 800 ग्राम Mancozeb का उपयोग करें।", "hi", keep))
        self.assertEqual(check(src, "आपके 3 एकड़ के लिए 800 ग्राम Mancozeb का उपयोग करें।", "hi", keep), "numbers changed")
        self.assertEqual(check(src, "आपके 2 एकड़ के लिए 800 ग्राम मैनकोजेब का उपयोग करें।", "hi", keep), "name not kept: Mancozeb")
        self.assertEqual(check("Water at the base of the plants.", "Water at the base of the plants.", "hi", []), "not in the target script")
        self.assertEqual(check(src, "", "hi", keep), "empty")

    def test_indic_digits_count_as_the_same_number(self) -> None:
        self.assertEqual(numbers("Wait 7 days, 1,200 rupees"), numbers("७ दिन रुको, १२०० रुपये"))

    def test_translates_checks_and_caches(self) -> None:
        client, calls = fake_gemini(hindi)
        tr = AdvisoryTranslator(client, self.cache, GLOSSARY)
        out = tr.translate(self.advisory(), "hi")
        self.assertEqual(out["contentLang"], "hi")
        self.assertTrue(out["machineTranslated"])
        self.assertEqual(out["headline"], "हिंदी हिंदी हिंदी हिंदी हिंदी")
        self.assertEqual(out["chemical"]["activeIngredient"], "Mancozeb 75% WP")
        self.assertEqual(out["steps"][0]["dayOffset"], 0)
        self.assertEqual(out["knowledge"]["sources"][0]["title"], "CIB&RC label claims")
        self.assertEqual(calls[0]["key"], "secret-key")
        n_first = len(calls)
        again = tr.translate(self.advisory(), "hi")  # served from the cache
        self.assertEqual(len(calls), n_first)
        self.assertEqual(again["headline"], out["headline"])

    def test_glossary_words_reach_the_prompt(self) -> None:
        seen: list[str] = []

        def post(url, headers, body, timeout):
            seen.append(json.loads(body)["contents"][0]["parts"][0]["text"])
            return 500, b"{}"

        tr = AdvisoryTranslator(GeminiClient("k", "m", post=post), self.cache, GLOSSARY)
        tr.translate(self.advisory(), "hi")
        self.assertIn("अगेती झुलसा", seen[0])
        self.assertIn("Keep every number", seen[0])

    def test_a_wrong_number_keeps_that_sentence_in_english(self) -> None:
        def sloppy(s: str) -> str:
            return hindi(s).replace("7", "8") if "harvest" in s else hindi(s)

        client, _ = fake_gemini(sloppy)
        out = AdvisoryTranslator(client, self.cache, GLOSSARY).translate(self.advisory(), "hi")
        self.assertEqual(out["steps"][0]["detail"], "Wait 7 days before you harvest.")  # rejected, stays English
        self.assertEqual(out["headline"], "हिंदी हिंदी हिंदी हिंदी हिंदी")  # the rest is still translated

    def test_service_down_serves_english(self) -> None:
        def post(url, headers, body, timeout):
            return 503, b"{}"

        out = AdvisoryTranslator(GeminiClient("k", "m", post=post), self.cache, GLOSSARY).translate(self.advisory(), "hi")
        self.assertEqual(out["contentLang"], "en")
        self.assertEqual(out["headline"], "Your tomato has early blight")

    def test_mostly_rejected_means_the_whole_advisory_stays_english(self) -> None:
        client, _ = fake_gemini(lambda s: s)  # echoes English: fails the script check
        out = AdvisoryTranslator(client, self.cache, GLOSSARY).translate(self.advisory(), "hi")
        self.assertEqual(out["contentLang"], "en")
        self.assertNotIn("machineTranslated", out)

    def test_no_client_still_serves_cached_sentences_only(self) -> None:
        tr_online = AdvisoryTranslator(fake_gemini(hindi)[0], self.cache, GLOSSARY)
        tr_online.translate(self.advisory(), "hi")
        offline = AdvisoryTranslator(None, self.cache, GLOSSARY)
        self.assertEqual(offline.translate(self.advisory(), "hi")["contentLang"], "hi")
        self.assertEqual(offline.translate(self.advisory(), "en")["contentLang"], "en")

    def test_prewarm_translates_the_standard_sentences_and_reports_the_rest(self) -> None:
        from cropwise_api.advisory.prewarm import prewarm, standard_sentences
        from cropwise_api.advisory.kb import load

        client, calls = fake_gemini(hindi)
        tr = AdvisoryTranslator(client, self.cache, GLOSSARY)
        total = len(standard_sentences(load()))
        done, count = prewarm(tr, ["hi"])["hi"]
        self.assertEqual(count, total)
        self.assertGreater(total, 500)
        self.assertGreater(done / total, 0.95)  # a few short or number-only sentences may stay as they are
        self.assertTrue(all(len(c["batch"]) <= 30 for c in calls))
        first_run = sum(len(c["batch"]) for c in calls)
        prewarm(tr, ["hi"])
        second_run = sum(len(c["batch"]) for c in calls) - first_run
        self.assertLess(second_run, first_run * 0.05, "a second run only retries the sentences that were rejected")

    def test_retry_without_json_mode_on_http_400(self) -> None:
        configs: list[dict] = []

        def post(url, headers, body, timeout):
            cfg = json.loads(body)["generationConfig"]
            configs.append(cfg)
            if "responseMimeType" in cfg:
                return 400, b"{}"
            text = "```json\n{\"0\": \"x\"}\n```"
            return 200, json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]}).encode()

        self.assertEqual(GeminiClient("k", "m", post=post).generate_json("hi"), {"0": "x"})
        self.assertEqual(len(configs), 2)


if __name__ == "__main__":
    unittest.main()
