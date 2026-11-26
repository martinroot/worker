"""Топики заказов: права, создание, закрытие, отправка в тему, хендофф."""
import unittest
from unittest.mock import patch

import chat_topics


CHAT = "-1004489232913"
ORDER = {"id": 77, "source": "workzilla", "external_id": "WZ-22536582",
         "order_number": "WO-2b3be180", "title": "Извлечение аудиодорожки",
         "price": 500}


class FakeCursor:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((" ".join(sql.split()), params))

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


class FakeConn:
    def __init__(self, rows=None):
        self.fake = FakeCursor(rows)

    def cursor(self):
        return self.fake

    def close(self):
        pass


def api_map(mapping):
    """Мок chat_handoff._api: method -> результат."""
    calls = []

    def _api(method, payload, token=None, timeout=20):
        calls.append((method, payload))
        return mapping.get(method, {"ok": True, "result": {}})

    return _api, calls


class ForumStatusTests(unittest.TestCase):
    def test_not_a_forum_blocks_with_reason(self):
        _api, _ = api_map({"getChat": {"ok": True, "result": {"is_forum": False}},
                           "getMe": {"ok": True, "result": {"id": 7}},
                           "getChatMember": {"ok": True, "result": {"status": "administrator",
                                                                   "can_manage_topics": True}}})
        with patch("chat_handoff._api", side_effect=_api):
            info = chat_topics.forum_status(CHAT)
        self.assertFalse(info["ready"])
        self.assertIn("Topics", info["reason"])

    def test_forum_but_no_permission_blocks_with_reason(self):
        _api, _ = api_map({"getChat": {"ok": True, "result": {"is_forum": True}},
                           "getMe": {"ok": True, "result": {"id": 7}},
                           "getChatMember": {"ok": True, "result": {"status": "administrator",
                                                                   "can_manage_topics": False}}})
        with patch("chat_handoff._api", side_effect=_api):
            info = chat_topics.forum_status(CHAT)
        self.assertFalse(info["ready"])
        self.assertIn("Управление темами", info["reason"])

    def test_ready_when_forum_and_permission(self):
        _api, _ = api_map({"getChat": {"ok": True, "result": {"is_forum": True}},
                           "getMe": {"ok": True, "result": {"id": 7}},
                           "getChatMember": {"ok": True, "result": {"status": "administrator",
                                                                   "can_manage_topics": True}}})
        with patch("chat_handoff._api", side_effect=_api):
            info = chat_topics.forum_status(CHAT)
        self.assertTrue(info["ready"])

    def test_non_admin_cannot_manage_topics(self):
        _api, _ = api_map({"getChat": {"ok": True, "result": {"is_forum": True}},
                           "getMe": {"ok": True, "result": {"id": 7}},
                           "getChatMember": {"ok": True, "result": {"status": "member"}}})
        with patch("chat_handoff._api", side_effect=_api):
            info = chat_topics.forum_status(CHAT)
        self.assertFalse(info["ready"])


class TopicNameTests(unittest.TestCase):
    def test_name_has_number_and_title(self):
        name = chat_topics.topic_name(ORDER)
        self.assertIn("WO-2b3be180", name)
        self.assertIn("Извлечение аудиодорожки", name)

    def test_name_respects_telegram_limit(self):
        name = chat_topics.topic_name({"source": "w", "external_id": "WZ-1",
                                       "order_number": "N1", "title": "я" * 500})
        self.assertLessEqual(len(name), chat_topics.TOPIC_NAME_LIMIT)

    def test_name_falls_back_to_external_id(self):
        name = chat_topics.topic_name({"source": "w", "external_id": "WZ-42", "title": ""})
        self.assertIn("WZ-42", name)


class CreateTopicTests(unittest.TestCase):
    def test_create_calls_api_and_remembers(self):
        _api, calls = api_map({
            "getChat": {"ok": True, "result": {"is_forum": True}},
            "getMe": {"ok": True, "result": {"id": 7}},
            "getChatMember": {"ok": True, "result": {"status": "administrator",
                                                    "can_manage_topics": True}},
            "createForumTopic": {"ok": True, "result": {"message_thread_id": 555, "name": "x"}},
        })
        conn = FakeConn()
        with patch("chat_handoff._api", side_effect=_api), \
             patch.object(chat_topics, "_connect", return_value=conn), \
             patch.object(chat_topics, "ensure_schema"), \
             patch.object(chat_topics, "get_topic", return_value=None):
            result = chat_topics.create_topic(CHAT, ORDER)
        self.assertTrue(result["ok"])
        self.assertEqual(result["thread_id"], 555)
        self.assertTrue(result["created"])
        self.assertIn("createForumTopic", [c[0] for c in calls])

    def test_create_refuses_when_not_forum(self):
        _api, calls = api_map({
            "getChat": {"ok": True, "result": {"is_forum": False}},
            "getMe": {"ok": True, "result": {"id": 7}},
            "getChatMember": {"ok": True, "result": {"status": "administrator",
                                                    "can_manage_topics": True}},
        })
        conn = FakeConn()
        with patch("chat_handoff._api", side_effect=_api), \
             patch.object(chat_topics, "_connect", return_value=conn), \
             patch.object(chat_topics, "ensure_schema"), \
             patch.object(chat_topics, "get_topic", return_value=None):
            result = chat_topics.create_topic(CHAT, ORDER)
        self.assertFalse(result["ok"])
        self.assertNotIn("createForumTopic", [c[0] for c in calls])
        self.assertFalse(result["is_forum"])

    def test_create_reuses_existing_topic(self):
        with patch.object(chat_topics, "ensure_schema"), \
             patch.object(chat_topics, "get_topic",
                          return_value={"message_thread_id": 9, "name": "n", "status": "open"}):
            result = chat_topics.create_topic(CHAT, ORDER)
        self.assertTrue(result["ok"])
        self.assertEqual(result["thread_id"], 9)
        self.assertFalse(result["created"])
        self.assertTrue(result["reused"])

    def test_create_requires_order_identity(self):
        result = chat_topics.create_topic(CHAT, {"title": "x"})
        self.assertFalse(result["ok"])


class TopicLifecycleTests(unittest.TestCase):
    def test_close_updates_status(self):
        _api, calls = api_map({"closeForumTopic": {"ok": True, "result": True}})
        with patch("chat_handoff._api", side_effect=_api), \
             patch.object(chat_topics, "get_topic",
                          return_value={"message_thread_id": 9, "name": "n"}), \
             patch.object(chat_topics, "set_status") as set_status:
            result = chat_topics.close_topic(CHAT, "workzilla", "WZ-1")
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "closed")
        set_status.assert_called_once()

    def test_close_without_topic_fails(self):
        with patch.object(chat_topics, "get_topic", return_value=None):
            result = chat_topics.close_topic(CHAT, "workzilla", "WZ-1")
        self.assertFalse(result["ok"])

    def test_reopen_updates_status(self):
        _api, _ = api_map({"reopenForumTopic": {"ok": True, "result": True}})
        with patch("chat_handoff._api", side_effect=_api), \
             patch.object(chat_topics, "get_topic",
                          return_value={"message_thread_id": 9, "name": "n"}), \
             patch.object(chat_topics, "set_status"):
            result = chat_topics.reopen_topic(CHAT, "workzilla", "WZ-1")
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "open")

    def test_rename_truncates_and_updates_db(self):
        _api, calls = api_map({"editForumTopic": {"ok": True, "result": True}})
        conn = FakeConn()
        with patch("chat_handoff._api", side_effect=_api), \
             patch.object(chat_topics, "get_topic",
                          return_value={"message_thread_id": 9, "name": "old"}), \
             patch.object(chat_topics, "_connect", return_value=conn):
            result = chat_topics.rename_topic(CHAT, "workzilla", "WZ-1", "новое имя")
        self.assertTrue(result["ok"])
        self.assertEqual(result["name"], "новое имя")


class SendToTopicTests(unittest.TestCase):
    def test_send_includes_thread_id(self):
        _api, calls = api_map({"sendMessage": {"ok": True, "result": {"message_id": 77}}})
        with patch("chat_handoff._api", side_effect=_api), \
             patch.object(chat_topics, "get_topic",
                          return_value={"message_thread_id": 555, "name": "n"}), \
             patch.object(__import__("chat_handoff"), "remember_message"):
            result = chat_topics.send_to_topic(CHAT, "workzilla", "WZ-1", "привет")
        self.assertTrue(result["ok"])
        self.assertEqual(result["thread_id"], 555)
        payload = [c[1] for c in calls if c[0] == "sendMessage"][0]
        self.assertEqual(payload["message_thread_id"], 555)

    def test_send_without_topic_fails(self):
        with patch.object(chat_topics, "get_topic", return_value=None):
            result = chat_topics.send_to_topic(CHAT, "workzilla", "WZ-1", "x")
        self.assertFalse(result["ok"])


class HandoffToTopicTests(unittest.TestCase):
    def test_handoff_creates_topic_then_sends_brief(self):
        with patch.object(chat_topics, "ensure_schema"), \
             patch.object(chat_topics, "create_topic",
                          return_value={"ok": True, "thread_id": 555, "name": "n"}), \
             patch("chat_handoff.clean_history") as clean, \
             patch.object(chat_topics, "send_to_topic",
                          return_value={"ok": True, "message_id": 9}) as send:
            result = chat_topics.handoff_to_topic(ORDER, {"score": 80}, chat=CHAT)
        self.assertTrue(result["ok"])
        self.assertEqual(result["thread_id"], 555)
        clean.assert_called_once()
        send.assert_called_once()
        brief = send.call_args[0][3]
        self.assertIn("WO-2b3be180", brief)

    def test_handoff_fails_loudly_when_topic_unavailable(self):
        with patch.object(chat_topics, "ensure_schema"), \
             patch.object(chat_topics, "create_topic",
                          return_value={"ok": False, "error": "в группе не включены Topics"}):
            result = chat_topics.handoff_to_topic(ORDER, chat=CHAT)
        self.assertFalse(result["ok"])
        self.assertIn("Topics", result["error"])


if __name__ == "__main__":
    unittest.main()