"""Хендофф заказа в шлюз-чат: чистка истории, выжимка, закреп."""
import unittest
from unittest.mock import patch

import chat_handoff


ORDER = {"id": 77, "source": "workzilla", "external_id": "WZ-22536582",
         "order_number": "WO-2b3be180", "title": "Извлечение аудиодорожки",
         "description": "Нужно извлечь аудиодорожку из видео и сохранить в mp3.",
         "price": 500}


class FakeCursor:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.calls = []
        self.rowcount = 1

    def execute(self, sql, params=None):
        self.calls.append((" ".join(sql.split()), params))

    def fetchall(self):
        return self.rows


class FakeConn:
    def __init__(self, rows=None):
        self.fake = FakeCursor(rows)

    def cursor(self):
        return self.fake

    def close(self):
        pass


class BriefTests(unittest.TestCase):
    def test_brief_has_order_id_title_and_budget(self):
        text = chat_handoff.build_brief(ORDER)
        self.assertIn("WZ-22536582", text)
        self.assertIn("Извлечение аудиодорожки", text)
        self.assertIn("500", text)

    def test_brief_escapes_html_from_customer_text(self):
        text = chat_handoff.build_brief(
            {"source": "workzilla", "external_id": "WZ-1", "title": "<script>x</script>",
             "description": "a & b", "price": 100})
        self.assertNotIn("<script>", text)
        self.assertIn("&lt;script&gt;", text)
        self.assertIn("a &amp; b", text)

    def test_long_brief_is_truncated(self):
        text = chat_handoff.build_brief(
            {"source": "w", "external_id": "WZ-2", "title": "t",
             "description": "я" * 3000, "price": 1})
        self.assertLess(len(text), 1200)

    def test_brief_includes_score_and_risks_when_present(self):
        text = chat_handoff.build_brief(
            ORDER, {"score": 82, "risks": ["нет доступов", "срок короткий"]})
        self.assertIn("82/100", text)
        self.assertIn("нет доступов", text)


class CleanTests(unittest.TestCase):
    def test_clean_deletes_only_our_messages(self):
        conn = FakeConn([{"message_id": 11}, {"message_id": 12}])
        calls = []

        def api(method, payload, token=None, timeout=20):
            calls.append((method, payload))
            return {"ok": True}

        with patch.object(chat_handoff, "_connect", return_value=conn), \
             patch.object(chat_handoff, "_api", side_effect=api), \
             patch.object(chat_handoff, "ensure_schema"):
            result = chat_handoff.clean_history("-100", keep_last=0)
        self.assertEqual(result["deleted"], 2)
        self.assertEqual([c[0] for c in calls], ["deleteMessage", "deleteMessage"])

    def test_clean_keeps_last_n_messages(self):
        # 11,12,13 — но фейк-курсор отдаёт их в DESC-порядке, как реальный запрос.
        conn = FakeConn([{"message_id": i} for i in (13, 12, 11)])
        calls = []

        def api(method, payload, token=None, timeout=20):
            calls.append(payload["message_id"])
            return {"ok": True}

        with patch.object(chat_handoff, "_connect", return_value=conn), \
             patch.object(chat_handoff, "_api", side_effect=api), \
             patch.object(chat_handoff, "ensure_schema"):
            result = chat_handoff.clean_history("-100", keep_last=2)
        self.assertEqual(result["deleted"], 1)
        self.assertEqual(calls, [11])

    def test_failed_deletes_are_counted_not_raised(self):
        conn = FakeConn([{"message_id": 11}, {"message_id": 12}])
        with patch.object(chat_handoff, "_connect", return_value=conn), \
             patch.object(chat_handoff, "_api", return_value={"ok": False, "error": "48h"}), \
             patch.object(chat_handoff, "ensure_schema"):
            result = chat_handoff.clean_history("-100")
        self.assertEqual(result["deleted"], 0)
        self.assertEqual(result["failed"], 2)

    def test_no_token_means_no_send(self):
        with patch.object(chat_handoff, "orders_token", return_value=""):
            result = chat_handoff.send_message("-100", "hi")
        self.assertFalse(result.get("ok"))


class HandoffTests(unittest.TestCase):
    def test_handoff_sends_then_pins(self):
        calls = []

        def api(method, payload, token=None, timeout=20):
            calls.append(method)
            if method == "sendMessage":
                return {"ok": True, "result": {"message_id": 555}}
            return {"ok": True, "result": True}

        with patch.object(chat_handoff, "_api", side_effect=api), \
             patch.object(chat_handoff, "ensure_schema"), \
             patch.object(chat_handoff, "remember_message"), \
             patch.object(chat_handoff, "clean_history", return_value={"ok": True, "deleted": 0, "failed": 0}) as clean:
            result = chat_handoff.handoff(ORDER, chat="-100")
        self.assertTrue(result["ok"])
        self.assertEqual(result["message_id"], 555)
        self.assertIn("pinChatMessage", calls)
        clean.assert_called_once()
        self.assertEqual(result["pinned"], True)

    def test_handoff_reports_send_failure_without_pinning(self):
        with patch.object(chat_handoff, "_api", return_value={"ok": False, "error": "boom"}), \
             patch.object(chat_handoff, "ensure_schema"), \
             patch.object(chat_handoff, "clean_history", return_value={"ok": True, "deleted": 0, "failed": 0}):
            result = chat_handoff.handoff(ORDER, chat="-100")
        self.assertFalse(result["ok"])
        self.assertIn("boom", result["error"])

    def test_handoff_can_skip_cleaning(self):
        with patch.object(chat_handoff, "_api", return_value={"ok": True, "result": {"message_id": 1}}), \
             patch.object(chat_handoff, "ensure_schema"), \
             patch.object(chat_handoff, "remember_message"), \
             patch.object(chat_handoff, "clean_history") as clean:
            chat_handoff.handoff(ORDER, chat="-100", clean=False)
        clean.assert_not_called()


if __name__ == "__main__":
    unittest.main()