"""WINTASK-протокол (TASK|N|текст) должен попадать в портал как задача.

Единый источник правды: сообщения ds_cyber из группы WINTASK инжектятся
POST /api/wintask и становятся задачей в MySQL tasks (проект WINTASK).
"""
import unittest

import app

VALID = "TASK|3|Проверить парсер заказов к 20:00"


class ParseWintaskTests(unittest.TestCase):
    def test_parses_valid_line(self):
        d = app.парсить_wintask(VALID)
        self.assertEqual(d, {"номер": "3", "текст": "Проверить парсер заказов к 20:00"})

    def test_trims_whitespace(self):
        d = app.парсить_wintask("  TASK|12| Сделать X  ")
        self.assertEqual(d["номер"], "12")
        self.assertEqual(d["текст"], "Сделать X")

    def test_rejects_wrong_prefix(self):
        with self.assertRaises(ValueError):
            app.парсить_wintask("Заказ 5 сделать")

    def test_rejects_bad_number(self):
        with self.assertRaises(ValueError):
            app.парсить_wintask("TASK|abc|текст")

    def test_rejects_empty_text(self):
        with self.assertRaises(ValueError):
            app.парсить_wintask("TASK|7|   ")

    def test_rejects_extra_pipes_text_kept_verbatim(self):
        # текст может содержать | — берём всё после второго разделителя
        d = app.парсить_wintask("TASK|5|шаг 1 | шаг 2")
        self.assertEqual(d["текст"], "шаг 1 | шаг 2")


class WintaskEndpointTests(unittest.TestCase):
    def test_post_creates_task_and_can_delete(self):
        from fastapi.testclient import TestClient
        client = TestClient(app.app)
        r = client.post("/api/wintask", json={"текст": VALID})
        self.assertEqual(r.status_code, 200, r.text)
        j = r.json()
        self.assertTrue(j.get("ok"), j)
        tid = j["id"]
        # задача видна в списке
        lst = client.get("/api/tasks").json()["tasks"]
        self.assertTrue(any(t["id"] == tid for t in lst))
        # убираем за собой
        d = client.delete(f"/api/tasks/{tid}")
        self.assertIn(d.status_code, (200, 204))

    def test_post_invalid_protocol_400(self):
        from fastapi.testclient import TestClient
        client = TestClient(app.app)
        r = client.post("/api/wintask", json={"текст": "не протокол"})
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
