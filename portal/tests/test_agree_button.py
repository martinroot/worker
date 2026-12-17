# -*- coding: utf-8 -*-
"""Feed messages must carry an agree button with a working callback."""
import unittest
from unittest.mock import patch

import tg_bot
import tg_notify


class AgreeButtonTest(unittest.TestCase):
    def test_keyboard_has_agree_button(self):
        kb = tg_notify.клавиатура_согласия({
            "source": "workzilla", "external_id": "22699999"})
        button = kb["inline_keyboard"][0][0]
        self.assertEqual(button["text"], "✅ Согласиться")
        self.assertEqual(button["callback_data"], "agree:workzilla:22699999")

    def test_callback_marks_agreement_for_owner(self):
        with patch.object(tg_bot, "согласиться_с_заказом", return_value=True) as mark:
            with patch.object(tg_bot.profile_switch, "ORDER_CHAT_ID", "-1004478446318"):
                with patch.object(tg_bot.profile_switch, "OWNER_ID", "353169388"):
                    text, _ = tg_bot.меню_callback(
                        "agree:workzilla:22699999", "-1004478446318", 1, 353169388)
        mark.assert_called_once_with("workzilla", "22699999")
        self.assertIn("Согласился", text)

    def test_callback_rejects_non_owner(self):
        with patch.object(tg_bot.profile_switch, "ORDER_CHAT_ID", "-1004478446318"):
            with patch.object(tg_bot.profile_switch, "OWNER_ID", "353169388"):
                text, _ = tg_bot.меню_callback(
                    "agree:workzilla:22699999", "-1004478446318", 1, 999)
        self.assertIn("только владелец", text.lower())


if __name__ == "__main__":
    unittest.main()
