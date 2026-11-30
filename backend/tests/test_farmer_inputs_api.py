"""The API side of the farmer's extra inputs: POST advisory, the product list, pack-label identification, and
several leaf photos averaged in one analysis. No real model and no OCR: a fake classifier and a fake reader.
Run from backend/:  ../ml/.venv/bin/python -m unittest discover -s tests -v
"""
from __future__ import annotations

import io
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from cropwise_api.config import Settings  # noqa: E402
from cropwise_api.jobs import ModelHost  # noqa: E402
from cropwise_api.main import create_app  # noqa: E402
from cropwise_api.ml.base import ModelInfo  # noqa: E402
from cropwise_api.storage import new_id  # noqa: E402
from test_advisory_api import record  # noqa: E402

LABELS = ["tomato__leaf__early_blight", "tomato__leaf__late_blight", "tomato__leaf__healthy", "potato__leaf__late_blight"]


def png(colour: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), colour).save(buf, format="PNG")
    return buf.getvalue()


class ColourModel:
    """Red photos look like early blight, blue ones like late blight."""

    info = ModelInfo("fake", "run", "cpu", len(LABELS))
    labels = LABELS

    def predict(self, image: Image.Image) -> dict[str, float]:
        r, _, b = image.convert("RGB").getpixel((0, 0))
        if r > b:
            return dict(zip(LABELS, [0.80, 0.15, 0.04, 0.01]))
        return dict(zip(LABELS, [0.30, 0.65, 0.04, 0.01]))


class FakeReader:
    name = "fake-ocr"

    def __init__(self, lines_by_rotation: dict[int, list[str]]) -> None:
        self.lines = lines_by_rotation
        self.calls: list[int] = []

    def read(self, data, mime):  # pragma: no cover - not used here
        raise NotImplementedError

    def read_text(self, data: bytes, mime: str, degrees: int = 0) -> list[str]:
        self.calls.append(degrees)
        return self.lines.get(degrees, ["KEEP OUT OF REACH OF CHILDREN"])


class FarmerInputApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        settings = replace(Settings(), storage_dir=Path(self.tmp.name), preload_model=False, soil_reader="unavailable", gemini_api_key="")
        self.app = create_app(settings)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.state = self.app.state.cropwise
        self.id = new_id("an")
        self.state.repo.save(record(self.id))

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self.tmp.cleanup()

    def upload(self, kind: str, data: bytes) -> str:
        r = self.client.post("/api/uploads", data={"kind": kind}, files={"file": ("x.png", data, "image/png")})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["id"]

    # ------------------------------------------------------------------ advice with the farmer's inputs
    def test_post_advisory_uses_sprays_harvest_tank_and_own_product(self) -> None:
        body = {
            "area": 1, "areaUnit": "acre", "spread": "most", "harvestInDays": 14, "tankL": 20,
            "ownProduct": "chlorothalonil",
            "sprays": [{"product": "Mancozeb 75% WP (wettable powder)", "type": "chemical", "daysAgo": 4}],
        }
        r = self.client.post(f"/api/analysis/{self.id}/advisory", json=body)
        self.assertEqual(r.status_code, 200, r.text)
        a = r.json()
        self.assertEqual(a["ownProduct"]["status"], "use_it")
        self.assertEqual(a["chemical"]["activeIngredient"], "Chlorothalonil 75% WP")
        self.assertEqual(a["chemical"]["tank"]["tankSizeL"], 20)
        self.assertIsNotNone(a["chemical"]["waitUntil"])  # mancozeb 4 days ago, 10-day interval
        self.assertEqual(a["harvestInDays"], 14)
        self.assertEqual(a["spraysUsed"], 1)
        self.assertTrue(a["planNotes"])

    def test_organic_only_and_nearby_reach_the_engine(self) -> None:
        r = self.client.post(f"/api/analysis/{self.id}/advisory", json={"organicOnly": True, "nearby": ["bees"]}).json()
        self.assertIsNone(r["chemical"])
        self.assertEqual(r["chemicalUnavailableReason"], "organic_only")
        used = {i["id"]: i["used"] for i in r["inputs"]}
        self.assertTrue(used["organic_only"] and used["nearby"])
        self.assertEqual(self.client.post(f"/api/analysis/{self.id}/advisory", json={"nearby": ["lava"]}).status_code, 422)
        plain = self.client.post(f"/api/analysis/{self.id}/advisory", json={"nearby": ["livestock"]}).json()
        self.assertEqual(len(plain["chemical"]["nearbyWarnings"]), 1)

    def test_typed_product_names_are_matched(self) -> None:
        sprays = [{"product": f"Mancozeb 75% WP {i}", "type": "chemical", "daysAgo": d} for i, d in enumerate((30, 20, 10))]
        a = self.client.post(f"/api/analysis/{self.id}/advisory", json={"sprays": sprays}).json()
        self.assertNotIn("Mancozeb", a["chemical"]["activeIngredient"])  # three times already: the season limit

    def test_post_advisory_validates_input(self) -> None:
        url = f"/api/analysis/{self.id}/advisory"
        self.assertEqual(self.client.post(url, json={"harvestInDays": -1}).status_code, 422)
        self.assertEqual(self.client.post(url, json={"tankL": 1}).status_code, 422)
        self.assertEqual(self.client.post(url, json={"sprays": [{"product": "x", "type": "magic", "daysAgo": 1}]}).status_code, 422)
        self.assertEqual(self.client.post(url, json={}).status_code, 200)

    # ------------------------------------------------------------------ products
    def test_product_list(self) -> None:
        items = self.client.get("/api/products").json()
        self.assertIn("mancozeb", {p["id"] for p in items})
        self.assertTrue(all(p["resistanceCode"].startswith(("FRAC", "IRAC")) for p in items))

    def test_identify_typed_text(self) -> None:
        r = self.client.post("/api/products/identify", json={"text": "Endosulfan 35% EC", "cropId": "tomato"}).json()
        self.assertEqual(r["status"], "banned")
        self.assertTrue(r["message"].startswith("Do not use this."))
        ok = self.client.post("/api/products/identify", json={"text": "Mancozeb 75% WP", "cropId": "tomato"}).json()
        self.assertEqual((ok["status"], ok["chemicalId"]), ("matched", "mancozeb"))

    def test_identify_reads_a_sideways_label(self) -> None:
        reader = FakeReader({90: ["DITHANE", "Mancozeb 75%", "WP Fungicide"]})
        self.state.soil_reader = reader
        uid = self.upload("label", png((200, 200, 200)))
        r = self.client.post("/api/products/identify", json={"uploadId": uid, "cropId": "tomato"}).json()
        self.assertEqual(r["chemicalId"], "mancozeb")
        self.assertEqual(reader.calls, [0, 90])

    def test_identify_without_ocr_says_so(self) -> None:
        uid = self.upload("label", png((200, 200, 200)))
        r = self.client.post("/api/products/identify", json={"uploadId": uid}).json()
        self.assertEqual(r["status"], "unreadable")
        self.assertIn("not available", r["message"])

    def test_identify_rejects_other_upload_kinds(self) -> None:
        uid = self.upload("leaf", png((200, 0, 0)))
        self.assertEqual(self.client.post("/api/products/identify", json={"uploadId": uid}).status_code, 422)

    # ------------------------------------------------------------------ several photos
    def _analyse(self, colours: list[tuple[int, int, int]]) -> dict:
        self.state.leaf = ModelHost(self.state.settings, lambda _s: ColourModel())
        self.state.jobs._leaf = self.state.leaf
        ids = [self.upload("leaf", png(c)) for c in colours]
        body = {"farmId": "farm-1", "cropId": "tomato", "growthStage": "fruiting", "area": 1, "areaUnit": "acre",
                "leafUploadId": ids[0], "extraLeafUploadIds": ids[1:]}
        r = self.client.post("/api/analysis", json=body)
        self.assertEqual(r.status_code, 202, r.text)
        job = r.json()["jobId"]
        for _ in range(100):
            status = self.client.get(f"/api/analysis/jobs/{job}").json()
            if status["state"] in ("completed", "failed"):
                break
            time.sleep(0.05)
        self.assertEqual(status["state"], "completed", status)
        return self.client.get(f"/api/analysis/jobs/{job}/result").json()["diagnosis"]

    def test_photos_are_averaged(self) -> None:
        one = self._analyse([(200, 0, 0)])
        self.assertEqual((one["photoCount"], one["photosAgree"]), (1, None))
        agree = self._analyse([(200, 0, 0), (210, 0, 0)])
        self.assertEqual((agree["diseaseId"], agree["photoCount"], agree["photosAgree"]), ("tomato_early_blight", 2, True))
        mixed = self._analyse([(200, 0, 0), (0, 0, 200), (0, 0, 210)])
        self.assertEqual(mixed["diseaseId"], "tomato_late_blight")  # (0.80+0.30+0.30)/3 < (0.15+0.65+0.65)/3
        self.assertFalse(mixed["photosAgree"])

    def test_extra_photos_need_a_first_photo(self) -> None:
        uid = self.upload("leaf", png((200, 0, 0)))
        body = {"farmId": "farm-1", "cropId": "tomato", "growthStage": "fruiting", "area": 1, "areaUnit": "acre",
                "soilUploadId": None, "extraLeafUploadIds": [uid]}
        r = self.client.post("/api/analysis", json=body)
        self.assertEqual(r.status_code, 422)


if __name__ == "__main__":
    unittest.main()
