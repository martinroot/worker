# -*- coding: utf-8 -*-
"""Good/Bad callbacks must persist labels and update the card status."""
import unittest
from unittest.mock import patch

import tg_bot


class FeedbackCallbackTest(unittest.TestCase):
    def test_bad_callback_persists_and_marks_black(self):
        with patch.object(tg_bot.profile_switch, "ORDER_CHAT_ID", "-1004478446318"):
            with patch("feed_feedback.сохранить", return_value=True) as saved:
                with patch.object(tg_bot, "отметить_фидбек", return_value=True) as marked:
                    text, kb = tg_bot.меню_callback(
                        "fb:bad:workzilla:22697027", "-1004478446318", 1, 353169388)
        self.assertTrue(saved.called)
        self.assertTrue(marked.called)
        self.assertIn("Bad", text)


if __name__ == "__main__":
    unittest.main()
