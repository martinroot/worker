# -*- coding: utf-8 -*-
"""Feed cards carry Good/Bad feedback buttons next to the reply action."""
import unittest

import tg_notify


class FeedbackButtonsTest(unittest.TestCase):
    def test_keyboard_has_reply_good_bad(self):
        kb = tg_notify.клавиатура_согласия({
            "source": "workzilla", "external_id": "22697027"})
        row = kb["inline_keyboard"][0]
        texts = [b["text"] for b in row]
        data = [b["callback_data"] for b in row]
        self.assertIn("Откликнуться", texts)
        self.assertIn("Good", texts)
        self.assertIn("Bad", texts)
        self.assertIn("fb:good:workzilla:22697027", data)
        self.assertIn("fb:bad:workzilla:22697027", data)


if __name__ == "__main__":
    unittest.main()
