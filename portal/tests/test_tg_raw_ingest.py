# -*- coding: utf-8 -*-
"""Every newly parsed order must reach Telegram without MLL filtering."""
import unittest
from unittest.mock import patch

import tg_notify


class RawIngestNotificationTest(unittest.TestCase):
    def test_raw_card_text_has_key_fields(self):
        text = tg_notify.текст_сырой_карточки({
            "source": "workzilla", "external_id": "22699999",
            "title": "Нужен отзыв", "price": 500,
            "description": "Описание", "url": "https://example.com/order",
        })
        self.assertIn("22699999", text)
        self.assertIn("Нужен отзыв", text)
        self.assertIn("500", text)
        self.assertIn("https://example.com/order", text)

    def test_raw_card_is_sent_to_configured_chat(self):
        with patch.object(tg_notify, "_конфиг", return_value=("token", "chat-id")):
            with patch.object(tg_notify, "_api") as api:
                ok = tg_notify.послать_сырую_карточку({
                    "source": "workzilla", "external_id": "22699999",
                    "title": "Нужен отзыв", "price": 500,
                })
        self.assertTrue(ok)
        method, payload = api.call_args.args
        self.assertEqual(method, "sendMessage")
        self.assertEqual(payload["chat_id"], "chat-id")
        self.assertIn("22699999", payload["text"])


if __name__ == "__main__":
    unittest.main()
