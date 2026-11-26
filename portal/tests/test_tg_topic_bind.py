"""Кнопки привязки топика к заказу и отображения сессий шлюза."""
import unittest
from unittest.mock import patch

import chat_topics
import order_profiles
import order_topics
import tg_bot

ORDER = {"id": 46029, "source": "workzilla", "external_id": "WZ-22536582",
         "order_number": "WO-2b3be180", "title": "Извлечение аудиодорожки",
         "price": 500}
CHAT = tg_bot.profile_switch.ORDER_CHAT_ID
OWNER = tg_bot.profile_switch.OWNER_ID
READY = {"ok": True, "ready": True, "is_forum": True, "can_manage_topics": True,
         "bot_id": 8392781792, "reason": ""}


class BindButtons(unittest.TestCase):
    def test_bind_button_present(self):
        with patch.object(tg_bot, "_заказ_по_source", return_value=ORDER), \
             patch("chat_topics.forum_status", return_value=READY), \
             patch("chat_topics.get_topic", return_value=None):
            text, kb = tg_bot.меню_callback("topic:workzilla:WZ-22536582", CHAT, 1,
                                            user_id=OWNER)
        datas = [b["callback_data"] for row in kb["inline_keyboard"] for b in row]
        self.assertIn("topic:bind:workzilla:WZ-22536582", datas)

    def test_bind_lists_available_topics_with_sessions(self):
        sessions = [{"thread_id": "164", "session_id": "sid-164", "messages": 7},
                    {"thread_id": "169", "session_id": "sid-169", "messages": 9}]
        with patch.object(tg_bot, "_заказ_по_source", return_value=ORDER), \
             patch("chat_topics.forum_status", return_value=READY), \
             patch("chat_topics.get_topic", return_value=None), \
             patch("order_topics.list_topic_sessions", return_value=sessions):
            text, kb = tg_bot.меню_callback("topic:bind:workzilla:WZ-22536582", CHAT, 1,
                                            user_id=OWNER)
        datas = [b["callback_data"] for row in kb["inline_keyboard"] for b in row]
        self.assertIn("topic:bindto:workzilla:WZ-22536582:164", datas)
        self.assertIn("topic:bindto:workzilla:WZ-22536582:169", datas)

    def test_bind_without_topics_says_what_to_do(self):
        with patch.object(tg_bot, "_заказ_по_source", return_value=ORDER), \
             patch("chat_topics.forum_status", return_value=READY), \
             patch("chat_topics.get_topic", return_value=None), \
             patch("order_topics.list_topic_sessions", return_value=[]):
            text, _ = tg_bot.меню_callback("topic:bind:workzilla:WZ-22536582", CHAT, 1,
                                           user_id=OWNER)
        self.assertIn("Нет топиков", text)

    def test_bindto_reports_session_and_messages(self):
        with patch.object(tg_bot, "_заказ_по_source", return_value=ORDER), \
             patch("order_topics.bind", return_value={
                 "ok": True, "thread_id": 164,
                 "session": {"ok": True, "session_id": "sid-164", "messages": 7}}):
            text, _ = tg_bot.меню_callback(
                "topic:bindto:workzilla:WZ-22536582:164", CHAT, 1, user_id=OWNER)
        self.assertIn("164", text)
        self.assertIn("sid-164", text)
        self.assertIn("7", text)

    def test_bindto_reports_missing_session_honestly(self):
        with patch.object(tg_bot, "_заказ_по_source", return_value=ORDER), \
             patch("order_topics.bind", return_value={
                 "ok": True, "thread_id": 164,
                 "session": {"ok": False, "error": "маршрут не найден"}}):
            text, _ = tg_bot.меню_callback(
                "topic:bindto:workzilla:WZ-22536582:164", CHAT, 1, user_id=OWNER)
        self.assertIn("сессия шлюза не найдена", text.lower())

    def test_bindto_owner_only(self):
        text, _ = tg_bot.меню_callback("topic:bindto:workzilla:WZ-22536582:164",
                                       "999", 1, user_id=999)
        self.assertIn("только владелец", text.lower())


class TopicsMenuSessions(unittest.TestCase):
    def test_menu_shows_session_and_message_count(self):
        rows = [{"source": "workzilla", "external_id": "WZ-22536582",
                 "name": "WO-2b3be180", "message_thread_id": 164, "status": "open"}]
        sessions = [{"thread_id": "164", "session_id": "20261117_220536_5a7edf44",
                     "messages": 7}]
        with patch("chat_topics.forum_status", return_value=READY), \
             patch("chat_topics.list_topics", return_value=rows), \
             patch("order_topics.list_topic_sessions", return_value=sessions):
            text, _ = tg_bot.меню_callback("topics:list", CHAT, 1, user_id=OWNER)
        self.assertIn("20261117_220536", text)
        self.assertIn("сообщений 7", text)

    def test_menu_flags_topics_without_order(self):
        with patch("chat_topics.forum_status", return_value=READY), \
             patch("chat_topics.list_topics", return_value=[]), \
             patch("order_topics.list_topic_sessions",
                   return_value=[{"thread_id": "169", "session_id": "sid-169", "messages": 9}]):
            text, _ = tg_bot.меню_callback("topics:list", CHAT, 1, user_id=OWNER)
        self.assertIn("без привязки", text.lower())
        self.assertIn("169", text)


if __name__ == "__main__":
    unittest.main()