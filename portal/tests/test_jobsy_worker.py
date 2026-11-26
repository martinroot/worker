"""Тесты supervised Jobsy-воркера (P0): чистая логика + живая идемпотентность.

Live-часть требует поднятых Jobsy (:8000) и Dagi (:8791); без них — skip.
"""
from __future__ import annotations

import json
import socket
import sys
import time
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import jobsy_worker as W  # noqa: E402

JOBSY_UP = False
try:
    with socket.create_connection(("127.0.0.1", 8000), timeout=2):
        JOBSY_UP = True
except OSError:
    pass


class PureLogicTests(unittest.TestCase):
    def test_qa_pass_with_artifact_and_text(self):
        verdict, _ = W.qa_decision(
            "Готово: продающий текст для кофейни Синтетик написан, файл приложен.",
            [{"filename": "kofe.txt", "size_bytes": 412}],
            "Напиши продающий текст для кофейни Синтетик и сохрани в файл kofe.txt")
        self.assertEqual(verdict, "pass")

    def test_qa_no_artifact_thin_text_is_fail(self):
        verdict, note = W.qa_decision("коротко", [], "бриф про кофе и текст")
        self.assertEqual(verdict, "fail")
        self.assertIn("артефакт", note)

    def test_qa_done_without_artifact_never_passes(self):
        verdict, _ = W.qa_decision("х" * 500, [], "полный бриф заказа на текст")
        self.assertEqual(verdict, "revise")  # даже длинный текст без файла — не готов PASS

    def test_qa_irrelevant_text_never_passes(self):
        # короткий посторонний текст → fail; длинный посторонний → revise (не PASS)
        self.assertEqual(W.qa_decision("Посторонний текст про погоду.",
                                       [], "Напиши продающий текст для кофейни Синтетик и сохрани в файл kofe.txt")[0], "fail")
        self.assertEqual(W.qa_decision("Совершенно посторонний текст про погоду за окном и дожди. " * 20,
                                       [], "Напиши продающий текст для кофейни Синтетик и сохрани в файл kofe.txt")[0], "revise")

    def test_stalled_detection(self):
        now = 1_000_000.0
        self.assertTrue(W.is_stalled("running", now - 901, None, now_s=now, stall_s=900))
        self.assertTrue(W.is_stalled("running", now - 2000, now - 1000, now_s=now, stall_s=900))
        self.assertFalse(W.is_stalled("running", now - 100, None, now_s=now, stall_s=900))
        self.assertFalse(W.is_stalled("done", now - 901, None, now_s=now, stall_s=900))
        self.assertFalse(W.is_stalled("running", None, None, now_s=now, stall_s=900))

    def test_build_brief(self):
        title, description = W.build_brief({
            "number": "X", "job": "copywriter", "client": "QA",
            "payload": {"title": "Текст", "description": "Напиши текст о кофе"}})
        self.assertEqual(title, "copywriter")
        self.assertIn("Напиши текст о кофе", description)


@unittest.skipUnless(JOBSY_UP, "jobsy :8000 не поднят")
class LiveIdempotencyTests(unittest.TestCase):
    """Идемпотентность assign и переиспользование сессии child-а."""

    SRC = "QA-IDEMP-%d" % int(time.time())

    def test_assign_twice_one_child(self):
        s1, r1 = W.jobsy("POST", "/api/portal-orders/assign", {
            "source_number": self.SRC, "slug": "copywriter",
            "title": "QA идемпотентность", "description": "QA brief для идемпотентности"})
        self.assertEqual(s1, 201)
        self.assertTrue(r1.get("created"))
        s2, r2 = W.jobsy("POST", "/api/portal-orders/assign", {
            "source_number": self.SRC, "slug": "copywriter",
            "title": "QA идемпотентность", "description": "QA brief для идемпотентности"})
        self.assertEqual(s2, 200)
        self.assertFalse(r2.get("created"))
        self.assertEqual(r1["order"]["number"], r2["order"]["number"])
        # у child-а ровно один набор метаданных portal_order_number
        s3, r3 = W.jobsy("GET", "/api/orders/%s" % r1["order"]["number"])
        self.assertEqual(s3, 200)
        self.assertEqual((r3.get("order") or {}).get("metadata", {}).get("portal_order_number"), self.SRC)


if __name__ == "__main__":
    unittest.main(verbosity=2)
