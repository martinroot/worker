"""Создание профиля заказа из шаблона — на карточке заказа."""
import unittest
from unittest.mock import MagicMock, patch

import order_profiles
import tg_bot


ORDER = {"id": 77, "source": "workzilla", "external_id": "WZ-22536582",
         "order_number": "WO-2b3be180", "title": "Сайт", "description": "Нужен сайт",
         "price": 500, "status": "ready"}
CHAT = "-1004478446318"
OWNER = "353169388"


class OrderProfileButtonTests(unittest.TestCase):
    def test_order_card_offers_profile_creation_from_template(self):
        with patch.object(tg_bot.order_assignment, "get_assignment", return_value=None), \
             patch.object(tg_bot.order_profiles, "get", return_value=None):
            keyboard, _assigned = tg_bot._кнопки_заказа(ORDER)
        flat = [b for row in keyboard["inline_keyboard"] for b in row]
        self.assertTrue(any(b["callback_data"].startswith("order_profile:") for b in flat),
                        "на карточке нет кнопки создания профиля заказа")

    def test_template_picker_lists_real_profiles(self):
        profiles = [{"name": "webdev", "model": "gpt", "skills": 2},
                    {"name": "text", "model": "glm", "skills": 1}]
        with patch.object(tg_bot.profile_switch.MANAGER, "profiles", return_value=profiles), \
             patch.object(tg_bot, "_заказ_по_pk", return_value=ORDER):
            text, keyboard = tg_bot.меню_callback("order_profile:77", CHAT, 1, user_id=OWNER)
        flat = [b for row in keyboard["inline_keyboard"] for b in row]
        labels = " ".join(b["text"] for b in flat)
        self.assertIn("webdev", labels)
        self.assertIn("text", labels)
        self.assertTrue(any(b["callback_data"].startswith("order_profile_make:") for b in flat))

    def test_creating_profile_is_owner_only(self):
        with patch.object(order_profiles, "provision") as provision:
            text, _ = tg_bot.меню_callback("order_profile_make:77:webdev", CHAT, 1, user_id="x")
        self.assertIn("только владелец", text.lower())
        provision.assert_not_called()

    def test_create_calls_provision_with_the_chosen_template(self):
        with patch.object(tg_bot, "_заказ_по_pk", return_value=ORDER), \
             patch.object(order_profiles, "provision", return_value={"ok": True, "profile": "ord-x", "message": "готово"}) as provision, \
             patch.object(tg_bot, "_послать"):
            text, _ = tg_bot.меню_callback("order_profile_make:77:webdev", CHAT, 1, user_id=OWNER)
        provision.assert_called_once()
        self.assertEqual(provision.call_args.args[1], "webdev")

    def test_failure_is_reported_and_nothing_is_switched(self):
        with patch.object(tg_bot, "_заказ_по_pk", return_value=ORDER), \
             patch.object(order_profiles, "provision", return_value={"ok": False, "message": "занято"}), \
             patch.object(tg_bot.profile_switch.MANAGER, "switch") as switch, \
             patch.object(tg_bot, "_послать"):
            text, _ = tg_bot.меню_callback("order_profile_make:77:webdev", CHAT, 1, user_id=OWNER)
        self.assertIn("занято", text)
        switch.assert_not_called()


if __name__ == "__main__":
    unittest.main()