"""Кнопка «Передать шлюзу»: хендофф заказа с чисткой чата и закрепом."""
import unittest
from unittest.mock import patch

import chat_handoff
import tg_bot


ORDER = {"id": 46029, "source": "workzilla", "external_id": "WZ-22536582",
         "order_number": "WO-2b3be180", "title": "Извлечение аудиодорожки",
         "price": 500}
CHAT = tg_bot.profile_switch.ORDER_CHAT_ID
OWNER = tg_bot.profile_switch.OWNER_ID
EXEC = "-1004489232913"


class HandoffButtonTests(unittest.TestCase):
    def test_button_appears_on_order_card(self):
        with patch.object(tg_bot.order_assignment, "get_assignment", return_value=None), \
             patch.object(tg_bot.order_profiles, "get", return_value=None):
            keyboard, _assigned = tg_bot._кнопки_заказа(ORDER)
        flat = [b for row in keyboard["inline_keyboard"] for b in row]
        self.assertTrue(any(b["callback_data"] == "handoff:workzilla:WZ-22536582" for b in flat))

    def test_callback_handoff_requires_owner(self):
        text, _ = tg_bot.меню_callback("handoff:workzilla:WZ-22536582", "999", 1, user_id=999)
        self.assertIn("только владелец", text.lower())

    def test_callback_handoff_calls_handoff_and_pins(self):
        with patch.object(tg_bot, "_заказ_по_source", return_value=ORDER), \
             patch.object(chat_handoff, "handoff",
                          return_value={"ok": True, "message_id": 42, "pinned": True,
                                        "cleaned": {"deleted": 3, "failed": 0},
                                        "brief_length": 300}) as handoff:
            text, _ = tg_bot.меню_callback("handoff:workzilla:WZ-22536582", CHAT, 1, user_id=OWNER)
        self.assertIn("42", text)
        self.assertIn("закреп", text.lower())
        self.assertIn("3", text)
        handoff.assert_called_once()

    def test_handoff_failure_is_not_claimed_success(self):
        with patch.object(tg_bot, "_заказ_по_source", return_value=ORDER), \
             patch.object(chat_handoff, "handoff",
                          return_value={"ok": False, "error": "no orders bot token",
                                        "cleaned": {"deleted": 0, "failed": 0}}):
            text, _ = tg_bot.меню_callback("handoff:workzilla:WZ-22536582", CHAT, 1, user_id=OWNER)
        self.assertIn("не передан", text.lower())


if __name__ == "__main__":
    unittest.main()