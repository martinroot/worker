"""Кнопка массового создания тем и автотемы в меню."""
import unittest
from unittest.mock import patch

import tg_bot

CHAT = tg_bot.profile_switch.ORDER_CHAT_ID
OWNER = tg_bot.profile_switch.OWNER_ID
READY = {"ok": True, "ready": True, "is_forum": True, "can_manage_topics": True,
         "bot_id": 8392781792, "reason": ""}


class MakeAll(unittest.TestCase):
    def test_button_present_in_topics_menu(self):
        with patch("chat_topics.forum_status", return_value=READY), \
             patch("chat_topics.list_topics", return_value=[]), \
             patch("order_topics.list_topic_sessions", return_value=[]):
            _t, kb = tg_bot.меню_callback("topics:list", CHAT, 1, user_id=OWNER)
        datas = [b["callback_data"] for row in kb["inline_keyboard"] for b in row]
        self.assertIn("topics:makeall", datas)

    def test_makeall_is_owner_only(self):
        text, _ = tg_bot.меню_callback("topics:makeall", "999", 1, user_id=999)
        self.assertIn("только владелец", text.lower())

    def test_makeall_reports_real_counts(self):
        with patch("auto_topic.sweep_ready_orders",
                   return_value={"ok": True, "created": 4, "skipped": 1, "failed": 0,
                                 "scanned": 5}):
            text, _ = tg_bot.меню_callback("topics:makeall", CHAT, 1, user_id=OWNER)
        self.assertIn("Создано тем: 4", text)
        self.assertIn("Просмотрено готовых заказов: 5", text)


if __name__ == "__main__":
    unittest.main()