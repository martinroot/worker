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
        self.assertEqual(button["text"], "Откликнуться")
        self.assertEqual(button["callback_data"], "agree:workzilla:22699999")
        black = kb["inline_keyboard"][1][0]
        self.assertEqual(black["text"], "🚫 Блек")
        self.assertEqual(black["callback_data"], "black:workzilla:22699999")

    def test_callback_marks_agreement_for_owner(self):
        with patch.object(tg_bot, "согласиться_с_заказом", return_value=True) as mark:
            with patch.object(tg_bot, "откликнуться_после_согласия", return_value=(True, "")):
                with patch.object(tg_bot.profile_switch, "ORDER_CHAT_ID", "-1004478446318"):
                    with patch.object(tg_bot.profile_switch, "OWNER_ID", "353169388"):
                        text, _ = tg_bot.меню_callback(
                            "agree:workzilla:22699999", "-1004478446318", 1, 353169388)
        mark.assert_called_once_with("workzilla", "22699999")
        self.assertIn("Отклик оставлен", text)

    def test_callback_adds_to_black_candidates(self):
        with patch.object(tg_bot, "добавить_в_блек", return_value=True) as add:
            with patch.object(tg_bot.profile_switch, "ORDER_CHAT_ID", "-1004478446318"):
                with patch.object(tg_bot.profile_switch, "OWNER_ID", "353169388"):
                    text, _ = tg_bot.меню_callback(
                        "black:workzilla:22699999", "-1004478446318", 1, 353169388)
        add.assert_called_once_with("workzilla", "22699999")
        self.assertIn("блек", text.lower())

    def test_callback_rejects_wrong_chat(self):
        with patch.object(tg_bot.profile_switch, "ORDER_CHAT_ID", "-1004478446318"):
            with patch.object(tg_bot.profile_switch, "OWNER_ID", "353169388"):
                text, _ = tg_bot.меню_callback(
                    "agree:workzilla:22699999", "-1004434028499", 1, 353169388)
        self.assertIn("только владелец", text.lower())


if __name__ == "__main__":
    unittest.main()
