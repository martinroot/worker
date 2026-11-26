"""Проверка кнопок чистки истории и передачи шлюзу в разделе «история»."""
import unittest
from unittest.mock import patch

import chat_handoff
import order_profiles
import tg_bot

ROW = {"source": "workzilla", "external_id": "WZ-22536582",
       "profile_name": "ord-wo-2b3be180", "template": "text", "status": "ready",
       "checkpoint": "шаг 2: ждём материал", "resume_count": 1}
CHAT = tg_bot.profile_switch.ORDER_CHAT_ID
OWNER = tg_bot.profile_switch.OWNER_ID


class HistoryActions(unittest.TestCase):
    def test_keyboard_has_handoff_and_clean(self):
        with patch.object(order_profiles, "list_profiles", return_value=[ROW]):
            _text, kb = tg_bot.меню_callback("history:list", CHAT, 1, user_id=OWNER)
        flat = [b for row in kb["inline_keyboard"] for b in row]
        datas = [b["callback_data"] for b in flat]
        self.assertIn("history:handoff:workzilla:WZ-22536582", datas)
        self.assertIn("history:clean", datas)

    def test_clean_is_owner_only(self):
        text, _ = tg_bot.меню_callback("history:clean", "999", 1, user_id=999)
        self.assertIn("только владелец", text.lower())

    def test_clean_reports_actual_deletions(self):
        with patch.object(chat_handoff, "ensure_schema"), \
             patch.object(chat_handoff, "tracked_messages", return_value=[1, 2, 3]), \
             patch.object(chat_handoff, "clean_history",
                          return_value={"ok": True, "deleted": 3, "failed": 0}), \
             patch.object(order_profiles, "list_profiles", return_value=[ROW]):
            text, _ = tg_bot.меню_callback("history:clean", CHAT, 1, user_id=OWNER)
        self.assertIn("3", text)
        self.assertIn("удалены", text.lower())

    def test_clean_does_not_touch_foreign_messages(self):
        with patch.object(chat_handoff, "ensure_schema"), \
             patch.object(chat_handoff, "tracked_messages", return_value=[1]), \
             patch.object(chat_handoff, "clean_history",
                          return_value={"ok": True, "deleted": 1, "failed": 0}) as clean, \
             patch.object(order_profiles, "list_profiles", return_value=[ROW]):
            tg_bot.меню_callback("history:clean", CHAT, 1, user_id=OWNER)
        clean.assert_called_once()
        self.assertEqual(clean.call_args.kwargs.get("scope"), "mine")

    def test_history_handoff_delegates_with_real_result(self):
        with patch.object(tg_bot, "_передать_шлюзу",
                          return_value=("🛰 ok message_id 42 закреплено", None)) as deleg:
            text, _ = tg_bot.меню_callback(
                "history:handoff:workzilla:WZ-22536582", CHAT, 1, user_id=OWNER)
        deleg.assert_called_once_with("workzilla", "WZ-22536582", CHAT, OWNER)
        self.assertIn("42", text)


if __name__ == "__main__":
    unittest.main()