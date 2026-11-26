"""Мост «заказ → тема → сессия шлюза»: сессии по топикам и привязка заказа."""
import json
import sqlite3
import unittest
from unittest.mock import patch

import order_topics
import chat_topics

CHAT = "-1004489232913"
ORDER = {"source": "workzilla", "external_id": "WZ-22536582", "order_number": "WO-1",
         "title": "t", "price": 500}


class SessionDbFixture(unittest.TestCase):
    """Живой state.db в temp-файле: пишем маршрут и проверяем чтение."""

    def setUp(self):
        self.tmp = unittest.mock.MagicMock()
        self.db = None
        self._tmpdir = __import__("tempfile").mkdtemp()
        import pathlib
        self.db = pathlib.Path(self._tmpdir) / "slug" / "state.db"
        self.db.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db)
        cur = conn.cursor()
        cur.execute("CREATE TABLE gateway_routing (scope TEXT, session_key TEXT, "
                    "entry_json TEXT, updated_at REAL)")
        cur.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT)")
        cur.execute("CREATE TABLE sessions (session_id TEXT PRIMARY KEY)")
        conn.commit()
        conn.close()
        self.addCleanup(lambda: __import__("shutil").rmtree(self._tmpdir, ignore_errors=True))

    def _route(self, chat, thread, session_id, n_messages):
        conn = sqlite3.connect(self.db)
        cur = conn.cursor()
        entry = {"session_key": "agent:main:telegram:group:%s:%s" % (chat, thread),
                 "session_id": session_id,
                 "origin": {"chat_id": chat, "thread_id": thread}}
        cur.execute("INSERT INTO gateway_routing VALUES (?,?,?,?)",
                    ("scope", entry["session_key"], json.dumps(entry), 1.0))
        for i in range(n_messages):
            cur.execute("INSERT INTO messages (session_id, role) VALUES (?, 'user')",
                        (session_id,))
        conn.commit()
        conn.close()


class SessionForTopicTests(SessionDbFixture):
    def test_returns_session_and_message_count(self):
        self._route(CHAT, "164", "sid-164", 7)
        with patch.object(order_topics, "profile_state_db", return_value=self.db):
            info = order_topics.session_for_topic(CHAT, 164)
        self.assertTrue(info["ok"])
        self.assertEqual(info["session_id"], "sid-164")
        self.assertEqual(info["messages"], 7)

    def test_unknown_thread_is_not_success(self):
        self._route(CHAT, "164", "sid-164", 7)
        with patch.object(order_topics, "profile_state_db", return_value=self.db):
            info = order_topics.session_for_topic(CHAT, 999)
        self.assertFalse(info["ok"])
        self.assertIn("не найден", info["error"])

    def test_missing_thread_id_fails_fast(self):
        info = order_topics.session_for_topic(CHAT, "")
        self.assertFalse(info["ok"])

    def test_missing_state_db_reports_reason(self):
        import pathlib
        missing = pathlib.Path(self._tmpdir) / "nope" / "state.db"
        with patch.object(order_topics, "profile_state_db", return_value=missing):
            info = order_topics.session_for_topic(CHAT, 164)
        self.assertFalse(info["ok"])
        self.assertIn("не найден", info["error"])

    def test_list_topic_sessions_skips_non_topic_routes(self):
        self._route(CHAT, "164", "sid-164", 7)
        self._route(CHAT, "169", "sid-169", 9)
        # Маршрут без топика (General/личка) не должен попасть в список.
        conn = sqlite3.connect(self.db)
        conn.execute("INSERT INTO gateway_routing VALUES (?,?,?,?)",
                     ("scope", "agent:main:telegram:group:%s:353169388" % CHAT,
                      json.dumps({"session_id": "sid-general",
                                  "origin": {"chat_id": CHAT, "thread_id": None}}), 1.0))
        conn.commit()
        conn.close()
        with patch.object(order_topics, "profile_state_db", return_value=self.db):
            rows = order_topics.list_topic_sessions(CHAT)
        threads = sorted(r["thread_id"] for r in rows)
        self.assertEqual(threads, ["164", "169"])


class BindTests(unittest.TestCase):
    def test_bind_records_topic_and_reports_session(self):
        with patch.object(chat_topics, "ensure_schema"), \
             patch.object(chat_topics, "remember_topic", return_value={"ok": True}) as remember, \
             patch.object(order_topics, "session_for_topic",
                          return_value={"ok": True, "session_id": "sid", "messages": 3}):
            result = order_topics.bind(CHAT, "workzilla", "WZ-1", 164)
        self.assertTrue(result["ok"])
        self.assertEqual(result["thread_id"], 164)
        remember.assert_called_once()
        self.assertEqual(remember.call_args[0][1:], ("workzilla", "WZ-1", 164))


class OrderReportTests(unittest.TestCase):
    def test_report_without_topic_says_so(self):
        with patch.object(chat_topics, "ensure_schema"), \
             patch.object(chat_topics, "get_topic", return_value=None):
            result = order_topics.order_report(ORDER, chat=CHAT)
        self.assertTrue(result["ok"])
        self.assertIsNone(result["topic"])
        self.assertIn("не создана", result["message"])

    def test_report_with_topic_includes_session(self):
        topic = {"message_thread_id": 164, "name": "n", "status": "open",
                 "source": "workzilla", "external_id": "WZ-1"}
        with patch.object(chat_topics, "ensure_schema"), \
             patch.object(chat_topics, "get_topic", return_value=topic), \
             patch.object(order_topics, "session_for_topic",
                          return_value={"ok": True, "session_id": "sid", "messages": 7}):
            result = order_topics.order_report(ORDER, chat=CHAT)
        self.assertTrue(result["ok"])
        self.assertEqual(result["topic"]["message_thread_id"], 164)
        self.assertEqual(result["session"]["session_id"], "sid")


if __name__ == "__main__":
    unittest.main()