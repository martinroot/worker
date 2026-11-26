"""Меню «Hermes · история»: профили заказов, их ID и возобновление работы."""
import unittest
from unittest.mock import patch

import order_profiles
import tg_bot


ROW = {"source": "workzilla", "external_id": "WZ-22536582",
       "profile_name": "ord-wo-2b3be180", "template": "webdev",
       "status": "ready", "checkpoint": "шаг 3: сверстал",
       "checkpoint_at": "2026-11-17 19:00:00", "resume_count": 2}


class HistoryMenuTests(unittest.TestCase):
    def test_menu_has_a_history_button(self):
        keyboard = tg_bot.меню_клавиатура()
        labels = [b[0]["text"] for b in keyboard["inline_keyboard"]]
        self.assertTrue(any("истори" in label.lower() for label in labels),
                        "в главном меню нет кнопки истории")

    def test_history_list_shows_order_id_and_checkpoint(self):
        with patch.object(order_profiles, "list_profiles", return_value=[ROW]):
            text, keyboard = tg_bot.меню_callback("history:list", tg_bot.profile_switch.ORDER_CHAT_ID, 1, user_id=tg_bot.profile_switch.OWNER_ID)
        self.assertIn("WZ-22536582", text)
        self.assertIn("ord-wo-2b3be180", text)
        self.assertIn("шаг 3", text)
        flat = [b for row in keyboard["inline_keyboard"] for b in row]
        self.assertTrue(any(b["callback_data"].startswith("history:resume:") for b in flat),
                        "нет кнопки возобновления профиля заказа")

    def test_history_is_owner_only(self):
        with patch.object(order_profiles, "list_profiles", return_value=[ROW]):
            text, _ = tg_bot.меню_callback("history:list", tg_bot.profile_switch.ORDER_CHAT_ID, 1, user_id="intruder")
        self.assertIn("владельц", text.lower())

    def test_resume_callback_switches_the_order_profile(self):
        # Заказ ищем в БД; в тесте подменяем, иначе результат зависит от
        # того, что реально лежит в боевой базе (после вайпа заказа может не быть).
        with patch.object(tg_bot, "_заказ_по_source",
                          return_value={"source": "workzilla", "external_id": "WZ-22536582"}), \
             patch.object(order_profiles, "resume",
                          return_value={"ok": True, "profile": "ord-x", "message": "ok"}) as resume:
            tg_bot.меню_callback("history:resume:workzilla:WZ-22536582", tg_bot.profile_switch.ORDER_CHAT_ID, 1, user_id=tg_bot.profile_switch.OWNER_ID)
        resume.assert_called_once()

    def test_empty_history_says_so_instead_of_empty_menu(self):
        with patch.object(order_profiles, "list_profiles", return_value=[]):
            text, keyboard = tg_bot.меню_callback("history:list", tg_bot.profile_switch.ORDER_CHAT_ID, 1, user_id=tg_bot.profile_switch.OWNER_ID)
        self.assertIn("нет", text.lower())
        self.assertIn("истори", text.lower())


if __name__ == "__main__":
    unittest.main()