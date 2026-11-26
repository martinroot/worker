"""Кнопка полной чистки чата ботом-админом (включая чужие сообщения)."""
import unittest
from unittest.mock import patch

import chat_handoff
import order_profiles
import tg_bot

ROW = {"source": "workzilla", "external_id": "WZ-22536582",
       "profile_name": "ord-wo-2b3be180", "template": "text", "status": "ready",
       "checkpoint": "шаг 2", "resume_count": 1}
CHAT = tg_bot.profile_switch.ORDER_CHAT_ID
OWNER = tg_bot.profile_switch.OWNER_ID


class PurgeButton(unittest.TestCase):
    def test_keyboard_has_separate_purge_button(self):
        with patch.object(order_profiles, "list_profiles", return_value=[ROW]):
            _t, kb = tg_bot.меню_callback("history:list", CHAT, 1, user_id=OWNER)
        datas = [b["callback_data"] for row in kb["inline_keyboard"] for b in row]
        self.assertIn("history:clean", datas)
        self.assertIn("history:purge", datas)

    def test_purge_owner_only(self):
        text, _ = tg_bot.меню_callback("history:purge", "999", 1, user_id=999)
        self.assertIn("только владелец", text.lower())

    def test_purge_refuses_when_bot_not_admin(self):
        with patch.object(chat_handoff, "ensure_schema"), \
             patch.object(chat_handoff, "bot_can_delete_all",
                          return_value={"ok": True, "can_delete_all": False, "status": "member",
                                        "bot_id": 7}), \
             patch.object(order_profiles, "list_profiles", return_value=[ROW]), \
             patch.object(chat_handoff, "clean_history") as clean:
            text, _ = tg_bot.меню_callback("history:purge", CHAT, 1, user_id=OWNER)
        self.assertIn("недоступна", text.lower())
        clean.assert_not_called()

    def test_purge_reports_counts_when_admin(self):
        with patch.object(chat_handoff, "ensure_schema"), \
             patch.object(chat_handoff, "bot_can_delete_all",
                          return_value={"ok": True, "can_delete_all": True, "status": "administrator",
                                        "bot_id": 7}), \
             patch.object(chat_handoff, "clean_history",
                          return_value={"ok": True, "deleted": 12, "failed": 3,
                                        "known": 15, "swept": 4}), \
             patch.object(order_profiles, "list_profiles", return_value=[ROW]):
            text, _ = tg_bot.меню_callback("history:purge", CHAT, 1, user_id=OWNER)
        self.assertIn("12", text)
        self.assertIn("4", text)
        self.assertIn("3", text)
        self.assertIn("админ", text.lower())


if __name__ == "__main__":
    unittest.main()