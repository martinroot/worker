"""Файлы строго привязаны к заказу: счётчик + отметка только при реальной отправке."""
import json
import unittest
from unittest.mock import MagicMock, patch

import tg_notify

ORDER = {
    "id": 5, "source": "workzilla", "external_id": "WZ-1",
    "title": "Тестовый заказ", "price": 1,
    "raw_json": "{}",
    "analysis_json": json.dumps({"details": {"attachments": [
        {"name": "a.jpg", "path": __file__, "size": 5}]}}),
}


class CountColumnTests(unittest.TestCase):
    def test_column_added_when_missing(self):
        cur = MagicMock()
        cur.fetchall.side_effect = [[], None]
        conn = MagicMock()
        conn.cursor.return_value = cur
        with patch.object(tg_notify, "_connect", return_value=conn):
            tg_notify.ensure_files_columns()
        sqls = [" ".join(c[0].split()) for c in cur.calls] if hasattr(cur, "calls") else []
        cur.execute.assert_any_call("SHOW COLUMNS FROM market_projects LIKE 'files_count'")

    def test_idempotent_when_column_exists(self):
        cur = MagicMock()
        cur.fetchall.return_value = [{"Field": "files_count"}]
        conn = MagicMock()
        conn.cursor.return_value = cur
        with patch.object(tg_notify, "_connect", return_value=conn):
            tg_notify.ensure_files_columns()
        # Ни одного ALTER, если колонки уже есть.
        alters = [c for c in cur.execute.call_args_list if "ALTER" in str(c)]
        self.assertEqual(alters, [])


class CountRecordingTests(unittest.TestCase):
    def test_records_count_equal_to_actually_sent(self):
        cur = MagicMock()
        conn = MagicMock()
        conn.cursor.return_value = cur
        with patch.object(tg_notify, "_connect", return_value=conn):
            tg_notify._записать_файлы(7, sent=3, total=3)
        calls = [c for c in cur.execute.call_args_list if "files_count" in str(c)]
        self.assertTrue(calls, "должна быть запись files_count")
        params = calls[0][0][1]
        self.assertIn(3, params)

    def test_does_not_mark_when_nothing_sent(self):
        cur = MagicMock()
        conn = MagicMock()
        conn.cursor.return_value = cur
        with patch.object(tg_notify, "_connect", return_value=conn):
            tg_notify._записать_файлы(7, sent=0, total=0)
        calls = [c for c in cur.execute.call_args_list if "files_count" in str(c)]
        self.assertEqual(calls, [], "0 файлов — не повод ставить отметку")


class DeliveryBindingTests(unittest.TestCase):
    def test_files_use_order_title_as_caption(self):
        """Каждый файл должен быть подписан заказом, чтобы не висел в воздухе."""
        with patch.object(tg_notify, "послать_вложения",
                          return_value={"sent": 1, "failed": 0, "total": 1}) as send, \
             patch.object(tg_notify, "_api", return_value={"ok": True}), \
             patch.object(tg_notify, "_файлы_отправлены", return_value=False), \
             patch.object(tg_notify, "_записать_файлы"):
            tg_notify.доставить_файлы(ORDER, чат="1", токен="t")
        items = send.call_args.kwargs.get("items_override")
        self.assertTrue(items, "файлы должны передаваться с подписями")
        caption = str(items[0].get("caption") or "")
        self.assertIn("WZ-1", caption)
        self.assertIn("Тестовый заказ", caption)

    def test_counts_recorded_after_send(self):
        with patch.object(tg_notify, "послать_вложения",
                          return_value={"sent": 1, "failed": 0, "total": 1}), \
             patch.object(tg_notify, "_api", return_value={"ok": True}), \
             patch.object(tg_notify, "_файлы_отправлены", return_value=False), \
             patch.object(tg_notify, "_записать_файлы") as record:
            tg_notify.доставить_файлы(ORDER, чат="1", токен="t")
        record.assert_called_once()
        self.assertEqual(record.call_args.kwargs["sent"], 1)

    def test_no_files_means_no_count_record(self):
        with patch.object(tg_notify, "_файлы_отправлены", return_value=False), \
             patch.object(tg_notify, "_записать_файлы") as record:
            result = tg_notify.доставить_файлы(
                {"id": 1, "source": "w", "external_id": "WZ-2", "raw_json": "__file__",
                 "analysis_json": "__file__"}, чат="1", токен="t")
        self.assertEqual(result["sent"], 0)
        record.assert_not_called()


if __name__ == "__main__":
    unittest.main()