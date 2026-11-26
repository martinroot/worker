"""Файлы этапа 2 должны доходить до Telegram, даже если пришли ПОЗЖЕ карточки.

Корень проблемы (18.11): `послать_ready()` отправляет карточку и файлы
ОДНИМ действием, в момент готовности. Но этап 2 (детали + файлы) часто
успевает позже — карточка уже в чате, файлов нет, и досылки не происходит
никогда. Владелец видит заказ без файла, хотя файл на бирже есть.

Правило: отправка файлов — отдельный идемпотентный шаг с отметкой в БД.
"""
import json
import unittest
from unittest.mock import MagicMock, patch

import tg_notify


def row(**kw):
    base = {
        "id": 5, "source": "workzilla", "external_id": "22541521",
        "title": "Заказ", "price": 1000,
        "raw_json": "{}",
        "analysis_json": json.dumps({"details": {
            "fetched_at": "x", "full_description": "ТЗ", "closed": False,
            "attachments": [{"name": "IMG_0554.JPG", "path": __file__,
                             "url": "https://x/a.jpg", "size": 1899519}]}}),
    }
    base.update(kw)
    return base


class DeferredFilesTests(unittest.TestCase):
    def test_files_are_marked_sent_after_successful_send(self):
        with patch.object(tg_notify, "послать_вложения",
                   return_value={"sent": 1, "failed": 0, "total": 1}), \
             patch.object(tg_notify, "_api", return_value={"ok": True}),              patch.object(tg_notify, "_файлы_отправлены", return_value=False),              patch.object(tg_notify, "_записать_файлы"):
            result = tg_notify.доставить_файлы(row(), чат="1", токен="t")
        self.assertTrue(result["ok"])
        self.assertTrue(result["sent"])
        self.assertEqual(result["sent"], 1)

    def test_repeat_call_does_not_send_twice(self):
        """Идемпотентность: второй тик не должен дублировать файл в чате."""
        row2 = row()
        with patch.object(tg_notify, "послать_вложения",
                   return_value={"sent": 1, "failed": 0, "total": 1}) as send, \
             patch.object(tg_notify, "_api", return_value={"ok": True}), \
             patch.object(tg_notify, "_файлы_отправлены", return_value=True):
            result = tg_notify.доставить_файлы(row2, чат="1", токен="t")
        self.assertTrue(result["ok"])
        self.assertTrue(result.get("skipped"))
        send.assert_not_called()

    def test_no_files_is_not_an_error(self):
        row3 = row(analysis_json="{}")
        result = tg_notify.доставить_файлы(row3, чат="1", токен="t")
        self.assertTrue(result["ok"])
        self.assertEqual(result["sent"], 0)

    def test_failed_send_is_not_marked_sent(self):
        """Неудача не должна помечаться доставленной — иначе потеряем файл."""
        row4 = row()
        with patch.object(tg_notify, "послать_вложения",
                   return_value={"sent": 0, "failed": 1, "total": 1}), \
             patch.object(tg_notify, "_api", return_value={"ok": True}),              patch.object(tg_notify, "_файлы_отправлены", return_value=False),              patch.object(tg_notify, "_записать_файлы") as mark:
            result = tg_notify.доставить_файлы(row4, чат="1", токен="t")
        self.assertTrue(result["ok"])
        self.assertGreaterEqual(result["failed"], 1)
        mark.assert_not_called()  # недоставленный файл не помечаем


class MarkerTests(unittest.TestCase):
    def test_marker_roundtrip(self):
        conn = MagicMock()
        cur = MagicMock()
        conn.cursor.return_value = cur
        with patch.object(tg_notify, "_connect", return_value=conn):
            tg_notify._пометить_файлы_отправленными(5)
        self.assertTrue(cur.execute.called)

    def test_marker_reads_false_when_absent(self):
        cur = MagicMock()
        cur.fetchone.return_value = {"files_sent_at": None}
        conn = MagicMock()
        conn.cursor.return_value = cur
        with patch.object(tg_notify, "_connect", return_value=conn):
            self.assertFalse(tg_notify._файлы_отправлены(5))

    def test_marker_reads_true_when_present(self):
        cur = MagicMock()
        cur.fetchone.return_value = {"files_sent_at": "2026-11-18 16:00:00"}
        conn = MagicMock()
        conn.cursor.return_value = cur
        with patch.object(tg_notify, "_connect", return_value=conn):
            self.assertTrue(tg_notify._файлы_отправлены(5))


if __name__ == "__main__":
    unittest.main()