# -*- coding: utf-8 -*-
"""Live parser ingest (/api/ingest) must publish new cards to Telegram."""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app


class IngestRawPublishTest(unittest.TestCase):
    def test_new_card_is_published(self):
        client = TestClient(app.app)
        with patch("ingest.ingest", return_value={"ok": True, "new": True, "number": "1"}):
            with patch("tg_notify.послать_сырую_карточку") as publish:
                response = client.post("/api/ingest", json={
                    "source": "workzilla", "external_id": "RAW-TEST-1",
                    "title": "Тест потока", "description": "Проверка", "price": 100,
                })
        self.assertEqual(response.status_code, 200)
        publish.assert_called_once()

    def test_existing_card_is_not_republished(self):
        client = TestClient(app.app)
        with patch("ingest.ingest", return_value={"ok": True, "new": False, "number": "1"}):
            with patch("tg_notify.послать_сырую_карточку") as publish:
                response = client.post("/api/ingest", json={
                    "source": "workzilla", "external_id": "RAW-TEST-1",
                    "title": "Тест потока", "description": "Проверка", "price": 100,
                })
        self.assertEqual(response.status_code, 200)
        publish.assert_not_called()


if __name__ == "__main__":
    unittest.main()
