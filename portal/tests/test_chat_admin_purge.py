"""Полная чистка чата силами бота-админа: чужие сообщения, права, диапазон."""
import unittest
from unittest.mock import patch

import chat_handoff


CHAT = "-1004489232913"


class FakeCursor:
    def __init__(self, rows=None, columns=None):
        self.rows = rows or []
        self.columns = columns or []
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((" ".join(sql.split()), params))

    def fetchall(self):
        # SHOW COLUMNS должен возвращать непусто, чтобы миграция не падала.
        if self.columns:
            return self.columns
        return self.rows


class FakeConn:
    def __init__(self, rows=None, columns=None):
        self.fake = FakeCursor(rows, columns)

    def cursor(self):
        return self.fake

    def close(self):
        pass


def conn_with(rows=None):
    # SHOW COLUMNS LIKE ... — колонки уже есть, миграция не запускается.
    calls = {"n": 0}

    class C:
        def __init__(self):
            self.rows = rows or []
            self.calls = []
            self.first = True

        def execute(self, sql, params=None):
            self.calls.append((" ".join(sql.split()), params))

        def fetchall(self):
            return [{"Field": "from_id"}] if self.first else self.rows

    class Conn:
        def __init__(self):
            self.c = C()

        def cursor(self):
            self.c.first = False
            return self.c

        def close(self):
            pass

    return Conn()


class AdminRightsTests(unittest.TestCase):
    def test_admin_bot_can_delete_all(self):
        with patch.object(chat_handoff, "_api", side_effect=[
                {"ok": True, "result": {"id": 7}},
                {"ok": True, "result": {"status": "administrator", "can_delete_messages": True}}]):
            info = chat_handoff.bot_can_delete_all(CHAT)
        self.assertTrue(info["can_delete_all"])
        self.assertEqual(info["bot_id"], 7)

    def test_plain_member_cannot_delete_others(self):
        with patch.object(chat_handoff, "_api", side_effect=[
                {"ok": True, "result": {"id": 7}},
                {"ok": True, "result": {"status": "member", "can_delete_messages": None}}]):
            info = chat_handoff.bot_can_delete_all(CHAT)
        self.assertFalse(info["can_delete_all"])

    def test_admin_without_delete_permission_is_not_allowed(self):
        with patch.object(chat_handoff, "_api", side_effect=[
                {"ok": True, "result": {"id": 7}},
                {"ok": True, "result": {"status": "administrator", "can_delete_messages": False}}]):
            info = chat_handoff.bot_can_delete_all(CHAT)
        self.assertFalse(info["can_delete_all"])

    def test_getme_failure_is_not_success(self):
        with patch.object(chat_handoff, "_api", return_value={"ok": False, "error": "boom"}):
            info = chat_handoff.bot_can_delete_all(CHAT)
        self.assertFalse(info["ok"])
        self.assertFalse(info["can_delete_all"])


class PurgeTests(unittest.TestCase):
    def test_purge_all_scope_deletes_others_messages(self):
        conn = conn_with([{"message_id": 10}, {"message_id": 11}])
        deleted = []

        def api(method, payload, token=None, timeout=20):
            if method == "deleteMessage":
                deleted.append(payload["message_id"])
                return {"ok": True}
            return {"ok": True}

        with patch.object(chat_handoff, "_connect", return_value=conn), \
             patch.object(chat_handoff, "_api", side_effect=api), \
             patch.object(chat_handoff, "ensure_schema"):
            result = chat_handoff.clean_history(CHAT, scope="all")
        self.assertEqual(sorted(deleted), [10, 11])
        self.assertEqual(result["deleted"], 2)

    def test_mine_scope_uses_ours_only_query(self):
        captured = {}

        class C:
            def __init__(self):
                self.first = False

            def execute(self, sql, params=None):
                captured["sql"] = sql

            def fetchall(self):
                return []

        class Conn:
            def cursor(self):
                return C()

            def close(self):
                pass

        with patch.object(chat_handoff, "_connect", return_value=Conn()), \
             patch.object(chat_handoff, "_api", return_value={"ok": True}), \
             patch.object(chat_handoff, "ensure_schema"):
            chat_handoff.clean_history(CHAT, scope="mine")
        self.assertIn("is_ours=1", captured["sql"])

    def test_keep_last_leaves_newest(self):
        conn = conn_with([{"message_id": i} for i in (13, 12, 11)])
        deleted = []

        def api(method, payload, token=None, timeout=20):
            if method == "deleteMessage":
                deleted.append(payload["message_id"])
            return {"ok": True}

        with patch.object(chat_handoff, "_connect", return_value=conn), \
             patch.object(chat_handoff, "_api", side_effect=api), \
             patch.object(chat_handoff, "ensure_schema"):
            result = chat_handoff.clean_history(CHAT, keep_last=2)
        self.assertEqual(deleted, [11])

    def test_sweep_deletes_unknown_ids_below_top(self):
        conn = conn_with([{"message_id": 100}])
        deleted = []

        def api(method, payload, token=None, timeout=20):
            if method == "deleteMessage":
                mid = payload["message_id"]
                deleted.append(mid)
                # 99 и 98 существуют, 97 и ниже — нет.
                return {"ok": mid >= 98}
            return {"ok": True}

        with patch.object(chat_handoff, "_connect", return_value=conn), \
             patch.object(chat_handoff, "_api", side_effect=api), \
             patch.object(chat_handoff, "ensure_schema"):
            result = chat_handoff.clean_history(CHAT, sweep=10)
        self.assertIn(99, deleted)
        self.assertIn(98, deleted)
        self.assertEqual(result["swept"], 2)
        # Итог = журнал (100) + досбор (99, 98).
        self.assertEqual(result["deleted"], 3)

    def test_sweep_stops_after_miss_limit(self):
        conn = conn_with([{"message_id": 100}])

        def api(method, payload, token=None, timeout=20):
            if method == "deleteMessage":
                return {"ok": False}
            return {"ok": True}

        with patch.object(chat_handoff, "_connect", return_value=conn), \
             patch.object(chat_handoff, "_api", side_effect=api), \
             patch.object(chat_handoff, "ensure_schema"):
            result = chat_handoff.clean_history(CHAT, sweep=100)
        self.assertEqual(result["swept"], 0)

    def test_failed_deletes_counted_not_raised(self):
        conn = conn_with([{"message_id": 10}, {"message_id": 11}])
        with patch.object(chat_handoff, "_connect", return_value=conn), \
             patch.object(chat_handoff, "_api",
                          return_value={"ok": False, "error": "message can't be deleted"}), \
             patch.object(chat_handoff, "ensure_schema"):
            result = chat_handoff.clean_history(CHAT)
        self.assertEqual(result["deleted"], 0)
        self.assertEqual(result["failed"], 2)


class ObserveTests(unittest.TestCase):
    def test_observe_marks_message_as_not_ours(self):
        captured = {}

        class C:
            def execute(self, sql, params=None):
                captured["params"] = params
                captured["sql"] = sql

            def fetchall(self):
                return []

        class Conn:
            def cursor(self):
                return C()

            def close(self):
                pass

        with patch.object(chat_handoff, "_connect", return_value=Conn()), \
             patch.object(chat_handoff, "ensure_schema"):
            chat_handoff.observe_message(CHAT, 555, from_id=42)
        # chat_id, message_id, from_id, is_ours
        self.assertEqual(captured["params"][1:3], (555, 42))
        self.assertEqual(captured["params"][3], 0)


if __name__ == "__main__":
    unittest.main()