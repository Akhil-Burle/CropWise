"""Spray passport, weather-risk endpoint and the attention picture. Run from backend/:
    ../ml/.venv/bin/python -m unittest discover -s tests -v
"""
from __future__ import annotations

import io
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from cropwise_api import attention as att  # noqa: E402
from cropwise_api import passport  # noqa: E402
from cropwise_api.advisory import load_knowledge  # noqa: E402
from cropwise_api.config import Settings  # noqa: E402
from cropwise_api.jobs import ModelHost  # noqa: E402
from cropwise_api.main import create_app  # noqa: E402
from cropwise_api.ml.base import ModelInfo  # noqa: E402
from cropwise_api.storage import new_id  # noqa: E402
from test_advisory_api import record  # noqa: E402

TODAY = date(2026, 12, 1)


def spray(days_ago: int, product: str = "Mancozeb 75% WP", kind: str = "chemical", **extra) -> dict:
    return {"product": product, "type": kind, "done_on": TODAY - timedelta(days=days_ago), **extra}


class PassportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.kb = load_knowledge()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def make(self, sprays, **kw):
        base = dict(farmer_name="Ramesh Gowda", place="Hosahalli, Kolar, Karnataka", crop_id="tomato", area=2, area_unit="acre", sprays=sprays, today=TODAY)
        base.update(kw)
        return passport.build(self.kb, self.dir, **base)

    def test_waiting_period_comes_from_the_knowledge_base(self) -> None:
        p = self.make([spray(2, phi_days=0)])  # the farmer's phone said 0, the knowledge base says 7
        self.assertEqual((p["status"], p["safe_from"], p["days_to_safe"]), ("wait", "2026-12-06", 5))
        self.assertIn("NOT safe to harvest before 6 Dec 2026", p["text"])

    def test_safe_when_every_waiting_period_is_over(self) -> None:
        p = self.make([spray(9), spray(20, "Copper oxychloride 50% WP")])
        self.assertEqual(p["status"], "safe")
        self.assertIn("Safe to harvest now (last chemical spray 22 Nov 2026", p["text"])

    def test_the_latest_ending_waiting_period_wins(self) -> None:
        p = self.make([spray(9), spray(3, "Metalaxyl 8% + Mancozeb 64% WP")])  # 14 days -> 11 days left
        self.assertEqual(p["safe_from"], "2026-12-12")

    def test_organic_only_and_none(self) -> None:
        o = self.make([spray(2, "Neem oil", "organic")])
        self.assertEqual((o["status"], o["organic_count"], o["chemical_count"]), ("no_chemical", 1, 0))
        self.assertEqual(self.make([])["status"], "no_chemical")
        self.assertIn("Sprays: none recorded", self.make([])["text"])

    def test_an_unknown_chemical_without_a_waiting_period_is_not_called_safe(self) -> None:
        p = self.make([spray(30, "Some other product", phi_days=None)])
        self.assertEqual(p["status"], "unknown")
        known = self.make([spray(30, "Some other product", phi_days=14)])
        self.assertEqual(known["status"], "safe")

    def test_check_code_detects_any_change(self) -> None:
        p = self.make([spray(2)])
        self.assertTrue(passport.verify(self.dir, p["text"])["valid"])
        for old, new in (("Ramesh", "Suresh"), ("2 acres", "20 acres"), ("wait 7 days", "wait 1 days"), ("NOT safe", "Safe")):
            self.assertIn(old, p["text"])
            self.assertEqual(passport.verify(self.dir, p["text"].replace(old, new))["reason"], "changed")
        self.assertEqual(passport.verify(self.dir, "hello world, this is not a record")["reason"], "not_a_record")

    def test_a_pasted_copy_still_verifies(self) -> None:
        text = self.make([spray(2)])["text"]
        self.assertTrue(passport.verify(self.dir, text.replace("\n", "\r\n") + "\r\n\r\n")["valid"])
        self.assertTrue(passport.verify(self.dir, "\n".join(ln + "  " for ln in text.split("\n")))["valid"])

    def test_another_server_cannot_check_it(self) -> None:
        text = self.make([spray(2)])["text"]
        with tempfile.TemporaryDirectory() as other:
            self.assertEqual(passport.verify(Path(other), text)["reason"], "changed")

    def test_text_fields_cannot_forge_lines(self) -> None:
        p = self.make([spray(2, "Neem\nStatus: Safe to harvest now", "organic")], farmer_name="A\nStatus: Safe")
        self.assertEqual(sum(1 for ln in p["text"].split("\n") if ln.startswith("Status:")), 1)

    def test_qr_holds_the_text(self) -> None:
        p = self.make([spray(2)])
        self.assertTrue(p["qr"].startswith("data:image/svg+xml"))
        import segno
        self.assertGreater(len(p["text"]), 100)
        self.assertTrue(segno.make(p["text"], error="m").version)


class PassportApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        settings = replace(Settings(), storage_dir=Path(self.tmp.name), preload_model=False, soil_reader="unavailable", gemini_api_key="")
        self.app = create_app(settings)
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self.tmp.cleanup()

    def body(self, **kw):
        today = passport.today_india()
        b = {"farmerName": "Ramesh", "place": "Hosahalli", "cropId": "tomato", "area": 1, "areaUnit": "acre",
             "sprays": [{"product": "Mancozeb 75% WP (wettable powder)", "chemicalId": "mancozeb", "type": "chemical", "doneOn": (today - timedelta(days=2)).isoformat()}]}
        b.update(kw)
        return b

    def test_issue_then_verify(self) -> None:
        r = self.client.post("/api/passport", json=self.body())
        self.assertEqual(r.status_code, 200, r.text)
        p = r.json()
        self.assertEqual((p["status"], p["chemicalCount"]), ("wait", 1))
        ok = self.client.post("/api/passport/verify", json={"text": p["text"]}).json()
        self.assertTrue(ok["valid"])
        bad = self.client.post("/api/passport/verify", json={"text": p["text"].replace("Ramesh", "Mahesh")}).json()
        self.assertEqual((bad["valid"], bad["reason"]), (False, "changed"))

    def test_the_key_survives_a_restart(self) -> None:
        text = self.client.post("/api/passport", json=self.body()).json()["text"]
        self.assertTrue(passport.verify(Path(self.tmp.name), text)["valid"])
        self.assertTrue((Path(self.tmp.name) / "passport.key").is_file())

    def test_validation(self) -> None:
        today = passport.today_india()
        far = (today - timedelta(days=400)).isoformat()
        self.assertEqual(self.client.post("/api/passport", json=self.body(sprays=[{"product": "x", "type": "chemical", "doneOn": far}])).status_code, 422)
        self.assertEqual(self.client.post("/api/passport", json=self.body(sprays=[{"product": "x", "type": "chemical", "doneOn": "2026-13-45"}])).status_code, 422)
        self.assertEqual(self.client.post("/api/passport", json=self.body(cropId="moonflower")).status_code, 422)
        self.assertEqual(self.client.post("/api/passport", json=self.body(sprays=[])).status_code, 200)


class RiskApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        settings = replace(Settings(), storage_dir=Path(self.tmp.name), preload_model=False, soil_reader="unavailable", gemini_api_key="")
        self.client = TestClient(create_app(settings))
        self.client.__enter__()

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self.tmp.cleanup()

    def hours(self, wet):
        rows = []
        for d in range(5):
            day = date(2026, 11, 29) + timedelta(days=d)
            for h in range(24):
                rows.append({"time": f"{day}T{h:02d}:00", "tempC": 15, "rhPct": 95 if (d >= 2 and h < wet) else 55, "rainMm": 0})
        return rows

    def test_late_blight_warning(self) -> None:
        rows = self.hours(12)  # the last three days (today and the two to come) are wet
        r = self.client.post("/api/risk", json={"cropId": "potato", "hours": rows, "now": "2026-12-01T09:00"}).json()
        self.assertEqual((r["ruleId"], r["level"], r["phase"]), ("late_blight", "high", "now"))
        self.assertEqual(r["facts"]["wetHours"], [12, 12, 12])

    def test_validation(self) -> None:
        self.assertEqual(self.client.post("/api/risk", json={"cropId": "potato", "hours": self.hours(12)[:10]}).status_code, 422)
        self.assertEqual(self.client.post("/api/risk", json={"cropId": "moonflower", "hours": self.hours(12)}).status_code, 422)


class FakeModel:
    info = ModelInfo("fake", "run", "cpu", 2)
    labels = ["tomato__leaf__early_blight", "tomato__leaf__healthy"]

    def predict(self, image):
        return {"tomato__leaf__early_blight": 0.9, "tomato__leaf__healthy": 0.1}

    def attention(self, image, label):
        heat = np.zeros((32, 32), dtype=np.float32)
        heat[10:20, 10:20] = 1.0
        w, h = image.size
        return heat, (w * 0.1, h * 0.1, w * 0.9, h * 0.9), image.size


class AttentionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        settings = replace(Settings(), storage_dir=Path(self.tmp.name), preload_model=False, soil_reader="unavailable", gemini_api_key="")
        self.app = create_app(settings)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.state = self.app.state.cropwise
        self.state.leaf = ModelHost(settings, lambda _s: FakeModel())

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self.tmp.cleanup()

    def png(self) -> bytes:
        buf = io.BytesIO()
        Image.new("RGB", (200, 100), (30, 120, 40)).save(buf, format="PNG")
        return buf.getvalue()

    def analysis(self) -> str:
        up = self.client.post("/api/uploads", data={"kind": "leaf"}, files={"file": ("x.png", self.png(), "image/png")}).json()["id"]
        aid = new_id("an")
        self.state.repo.save(record(aid, leafUploadId=up))
        return aid

    def test_picture_is_made_once_and_is_a_jpeg(self) -> None:
        aid = self.analysis()
        r = self.client.get(f"/api/analysis/{aid}/attention")
        self.assertEqual((r.status_code, r.headers["content-type"]), (200, "image/jpeg"))
        img = Image.open(io.BytesIO(r.content))
        self.assertEqual(img.size, (200, 100))
        self.assertEqual(self.client.get(f"/api/analysis/{aid}/attention").content, r.content)  # from the saved copy

    def test_url_is_in_the_analysis_and_missing_photo_is_404(self) -> None:
        aid = self.analysis()
        self.assertTrue(self.client.get(f"/api/analysis/{aid}").json()["diagnosis"]["attentionUrl"].endswith(f"/analysis/{aid}/attention"))
        bare = new_id("an")
        self.state.repo.save(record(bare))  # no leaf upload
        self.assertEqual(self.client.get(f"/api/analysis/{bare}/attention").status_code, 404)
        self.assertNotIn("attentionUrl", {k for k, v in self.client.get(f"/api/analysis/{bare}").json()["diagnosis"].items() if v})

    def test_compose_dims_what_the_model_never_sees_and_paints_the_peak(self) -> None:
        photo = Image.new("RGB", (100, 100), (200, 200, 200))
        heat = np.zeros((20, 20), dtype=np.float32)
        heat[8:12, 8:12] = 1
        out = np.asarray(Image.open(io.BytesIO(att.compose(photo, heat, (20, 20, 80, 80)))).convert("RGB")).astype(int)
        self.assertLess(out[5, 5].sum(), out[30, 30].sum() * 0.7)  # outside the view: darker
        self.assertGreater(out[50, 50][0] - out[50, 50][2], 60)  # the peak is red/yellow, not grey

    def test_label_of(self) -> None:
        d = {"cropId": "tomato", "diseaseId": "tomato_early_blight", "isHealthy": False}
        self.assertEqual(att.label_of(d), "tomato__leaf__early_blight")
        self.assertEqual(att.label_of({"cropId": "tomato", "diseaseId": None, "isHealthy": True}), "tomato__leaf__healthy")
        self.assertEqual(att.label_of({"cropId": "chilli", "diseaseId": "chilli_leaf_curl_virus_unspecified", "isHealthy": False}), "chilli__leaf__leaf_curl_virus_unspecified")


if __name__ == "__main__":
    unittest.main()
