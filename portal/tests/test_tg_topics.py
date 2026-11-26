"""Кнопки топиков: создание темы заказа, статус форума, отправка в тему."""
import unittest
from unittest.mock import patch

import chat_topics
import order_profiles
import tg_bot

ORDER = {"id": 46029, "source": "workzilla", "external_id": "WZ-22536582",
         "order_number": "WO-2b3be180", "title": "Извлечение аудиодорожки",
         "price": 500}
CHAT = tg_bot.profile_switch.ORDER_CHAT_ID
OWNER = tg_bot.profile_switch.OWNER_ID
READY = {"ok": True, "ready": True, "is_forum": True, "can_manage_topics": True,
         "bot_id": 8392781792, "reason": ""}
EXISTING = {"message_thread_id": 555, "name": "WO-2b3be180", "status": "open",
            "source": "workzilla", "external_id": "WZ-22536582"}


class TopicButtons(unittest.TestCase):
    def test_button_on_order_card(self):
        with patch.object(tg_bot.order_assignment, "get_assignment", return_value=None), \
             patch.object(tg_bot.order_profiles, "get", return_value=None):
            keyboard, _ = tg_bot._кнопки_заказа(ORDER)
        datas = [b["callback_data"] for row in keyboard["inline_keyboard"] for b in row]
        self.assertIn("topic:workzilla:WZ-22536582", datas)

    def test_list_shows_existing_topic_id_and_status(self):
        with patch("chat_topics.forum_status", return_value=READY), \
             patch("chat_topics.list_topics", return_value=[EXISTING]):
            text, kb = tg_bot.меню_callback("topics:list", CHAT, 1, user_id=OWNER)
        self.assertIn("555", text)
        datas = [b["callback_data"] for row in kb["inline_keyboard"] for b in row]
        self.assertTrue(any(d.startswith("topic:open:") for d in datas))

    def test_list_explains_what_to_enable_when_not_forum(self):
        blocked = {"ok": True, "ready": False, "is_forum": False,
                   "can_manage_topics": False, "bot_id": 8392781792,
                   "reason": "в группе не включены Topics"}
        with patch("chat_topics.forum_status", return_value=blocked), \
             patch("chat_topics.list_topics", return_value=[]):
            text, _ = tg_bot.меню_callback("topics:list", CHAT, 1, user_id=OWNER)
        self.assertIn("Topics", text)

    def test_create_topic_owner_only(self):
        text, _ = tg_bot.меню_callback("topic:workzilla:WZ-22536582", "999", 1, user_id=999)
        self.assertIn("только владелец", text.lower())

    def test_make_topic_reports_real_thread(self):
        with patch.object(tg_bot, "_заказ_по_source", return_value=ORDER), \
             patch("chat_topics.forum_status", return_value=READY), \
             patch("chat_topics.get_topic", return_value=None), \
             patch("chat_topics.create_topic",
                   return_value={"ok": True, "thread_id": 555, "name": "n", "created": True}):
            text, _ = tg_bot.меню_callback("topic:make:workzilla:WZ-22536582", CHAT, 1,
                                           user_id=OWNER)
        self.assertIn("555", text)

    def test_make_topic_failure_states_reason(self):
        with patch.object(tg_bot, "_заказ_по_source", return_value=ORDER), \
             patch("chat_topics.forum_status", return_value=READY), \
             patch("chat_topics.get_topic", return_value=None), \
             patch("chat_topics.create_topic",
                   return_value={"ok": False, "error": "в группе не включены Topics"}):
            text, _ = tg_bot.меню_callback("topic:make:workzilla:WZ-22536582", CHAT, 1,
                                           user_id=OWNER)
        self.assertIn("не создана", text.lower())
        self.assertIn("Topics", text)

    def test_existing_topic_shows_actions(self):
        with patch.object(tg_bot, "_заказ_по_source", return_value=ORDER), \
             patch("chat_topics.forum_status", return_value=READY), \
             patch("chat_topics.get_topic", return_value=EXISTING):
            text, kb = tg_bot.меню_callback("topic:workzilla:WZ-22536582", CHAT, 1,
                                            user_id=OWNER)
        datas = [b["callback_data"] for row in kb["inline_keyboard"] for b in row]
        self.assertIn("topic:close:workzilla:WZ-22536582", datas)
        self.assertIn("topic:handoff:workzilla:WZ-22536582", datas)


class TopicHandoffTests(unittest.TestCase):
    def test_handoff_to_topic_reports_thread_and_pins(self):
        with patch.object(tg_bot, "_заказ_по_source", return_value=ORDER), \
             patch("chat_topics.handoff_to_topic",
                   return_value={"ok": True, "thread_id": 555, "message_id": 91,
                                 "topic": {"name": "n"}}):
            text, _ = tg_bot.меню_callback("topic:handoff:workzilla:WZ-22536582",
                                           CHAT, 1, user_id=OWNER)
        self.assertIn("555", text)
        self.assertIn("91", text)

    def test_handoff_failure_not_claimed_success(self):
        with patch.object(tg_bot, "_заказ_по_source", return_value=ORDER), \
             patch("chat_topics.handoff_to_topic",
                   return_value={"ok": False, "error": "топики недоступны"}):
            text, _ = tg_bot.меню_callback("topic:handoff:workzilla:WZ-22536582",
                                           CHAT, 1, user_id=OWNER)
        self.assertIn("не передан", text.lower())

    def test_close_and_reopen_report_result(self):
        with patch("chat_topics.close_topic",
                   return_value={"ok": True, "name": "n", "status": "closed"}):
            text, _ = tg_bot.меню_callback("topic:close:workzilla:WZ-22536582", CHAT, 1,
                                           user_id=OWNER)
        self.assertIn("закрыта", text.lower())

        with patch("chat_topics.reopen_topic",
                   return_value={"ok": True, "name": "n", "status": "open"}):
            text, _ = tg_bot.меню_callback("topic:reopen:workzilla:WZ-22536582", CHAT, 1,
                                           user_id=OWNER)
        self.assertIn("открыта", text.lower())

    def test_send_failure_is_reported(self):
        with patch.object(tg_bot, "_заказ_по_source", return_value=ORDER), \
             patch("chat_topics.send_to_topic",
                   return_value={"ok": False, "error": "топик не создан"}):
            text, _ = tg_bot.меню_callback("topic:send:workzilla:WZ-22536582", CHAT, 1,
                                           user_id=OWNER)
        self.assertIn("не записал", text.lower())


if __name__ == "__main__":
    unittest.main()