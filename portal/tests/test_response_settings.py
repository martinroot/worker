import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

import response_settings
import settings_page


class ResponseSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "settings.json"
        self.client = None

    def tearDown(self):
        self.temp.cleanup()

    def test_missing_settings_default_workzilla_test_and_other_sources_off(self):
        settings = response_settings.load_settings(self.path)
        self.assertEqual(settings["workzilla"]["mode"], "test")
        self.assertEqual(settings["kwork"]["mode"], "off")
        self.assertEqual(settings["fl"]["mode"], "off")
        self.assertEqual(settings["insolvo"]["mode"], "off")
        self.assertEqual(settings["freelance_ru"]["mode"], "off")
        self.assertEqual(settings["profi_ru"]["mode"], "off")

    def test_partial_save_preserves_unmentioned_sources_and_other_portal_settings(self):
        original = {
            "биржи": {"workzilla": True, "kwork": False},
            "mll": {"model": "safe-existing-setting"},
            "mll2": {"batch": 2},
            "bid_reply": {"prompt": "keep"},
        }
        self.path.write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")
        saved = response_settings.save_settings(
            {"workzilla": {"mode": "live"}}, self.path)
        on_disk = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved["workzilla"]["mode"], "live")
        self.assertEqual(saved["kwork"]["mode"], "off")
        self.assertEqual(on_disk["биржи"], original["биржи"])
        self.assertEqual(on_disk["mll"], original["mll"])
        self.assertEqual(on_disk["mll2"], original["mll2"])
        self.assertEqual(on_disk["bid_reply"], original["bid_reply"])

    def test_invalid_marketplace_or_mode_is_rejected_without_partial_write(self):
        original = {"mll": {"batch": 2}}
        self.path.write_text(json.dumps(original), encoding="utf-8")
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            response_settings.save_settings({"workzilla": {"mode": "send-all"}}, self.path)
        self.assertEqual(self.path.read_bytes(), before)
        with self.assertRaises(ValueError):
            response_settings.save_settings({"unknown": {"mode": "test"}}, self.path)
        self.assertEqual(self.path.read_bytes(), before)

    def test_non_workzilla_cannot_be_enabled(self):
        original = {"responses": {"workzilla": {"mode": "test"}, "kwork": {"mode": "off"}}}
        self.path.write_text(json.dumps(original), encoding="utf-8")
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            response_settings.save_settings({"kwork": {"mode": "live"}}, self.path)
        self.assertEqual(self.path.read_bytes(), before)

    def test_settings_page_contains_responses_section(self):
        self.assertIn('id="responses-settings"', settings_page.страница())
        self.assertIn("Отклики", settings_page.страница())
        self.assertIn("Workzilla", settings_page.страница())

    def test_settings_api_get_post_readback_and_rejects_unknown_source(self):
        app = FastAPI()
        settings_page.install(app)
        with patch.object(response_settings, "SETTINGS_PATH", self.path), \
             patch("offer_drafts.latest_response_check", return_value=None):
            with TestClient(app) as client:
                response = client.get("/api/settings/responses")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["responses"]["workzilla"]["mode"], "test")
                posted = client.post("/api/settings/responses", json={
                    "responses": {"workzilla": {"mode": "live"}}
                })
                self.assertEqual(posted.status_code, 200)
                self.assertEqual(client.get("/api/settings/responses").json()
                                 ["responses"]["workzilla"]["mode"], "live")
                invalid = client.post("/api/settings/responses", json={
                    "responses": {"unknown": {"mode": "live"}}
                })
                self.assertEqual(invalid.status_code, 400)


if __name__ == "__main__":
    unittest.main()
