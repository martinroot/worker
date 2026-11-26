"""Под заказом в Telegram — кнопка «Взять в работу», а не «Обучить профиль».

Владелец: «В ТЕЛЕГРАМЕ ПОД ЗАКАЗОМ — вместо ОБУЧИТЬ ПРОФИЛЬ ВЫВОДИМ КНОПКУ,
КОТОРАЯ ВСЕ ДЕЛАЕТ!»
"""
import unittest
from unittest.mock import patch

import tg_notify


ORDER = {
    "id": 4760, "source": "workzilla", "external_id": "22542454",
    "order_number": "WO-abc", "title": "Листовка", "price": 1000,
    "raw_json": "{}", "analysis_json": "{}",
    "project_url": "https://client.work-zilla.com/freelancer/22542454",
}


def callbacks(keyboard):
    return [b["callback_data"] for row in (keyboard or {}).get("inline_keyboard", [])
            for b in row]


class TakeToWorkButtonTests(unittest.TestCase):
    def test_has_take_to_work_button(self):
        kb = tg_notify.клавиатура_отклика(ORDER, draft_id="a" * 32)
        self.assertTrue([c for c in callbacks(kb) if c.startswith("take:")])

    def test_no_train_button(self):
        """«Обучить профиль» больше не показываем — кнопка должна делать всё."""
        kb = tg_notify.клавиатура_отклика(ORDER, draft_id="a" * 32)
        self.assertFalse([c for c in callbacks(kb) if c.startswith("train:")])

    def test_no_train_button_without_draft(self):
        kb = tg_notify.клавиатура_отклика(ORDER)
        self.assertFalse([c for c in callbacks(kb) if c.startswith("train:")])

    def test_take_button_carries_order_id(self):
        kb = tg_notify.клавиатура_отклика(ORDER)
        self.assertIn("take:4760", callbacks(kb))

    def test_respond_button_still_present(self):
        """Откликнуться на бирже остаётся — это другое действие."""
        kb = tg_notify.клавиатура_отклика(ORDER, draft_id="a" * 32)
        self.assertTrue([c for c in callbacks(kb) if c.startswith("respond:")])

    def test_callback_length_is_valid(self):
        kb = tg_notify.клавиатура_отклика(ORDER, draft_id="a" * 32)
        for row in kb["inline_keyboard"]:
            for b in row:
                self.assertLessEqual(len(b["callback_data"].encode()), 64)


class HandlerTests(unittest.TestCase):
    """Callback take:<id> запускает полный цикл и отвечает владельцу."""

    def test_handler_exists(self):
        self.assertTrue(hasattr(tg_notify, "взять_в_работу"))

    def test_handler_reports_profile_and_topic(self):
        text = tg_notify.взять_в_работу(ORDER, profile="ord-wo-1", topic_id=600)
        self.assertIn("ord-wo-1", text)
        self.assertIn("600", text)


class HintTextTests(unittest.TestCase):
    def test_hint_mentions_take_button_not_train(self):
        html = open("tg_bot.py", encoding="utf-8").read()
        self.assertNotIn("🧠 Обучить профиль» будут прямо под ТЗ", html)


if __name__ == "__main__":
    unittest.main()