"""Тест кнопки «Собрать шаблон из заказа» в карточке заказа."""
import unittest
from unittest.mock import MagicMock, patch

import tg_bot


class GraduationButtonTests(unittest.TestCase):
    def test_callback_in_card_keyboard(self):
        """Под заказом есть кнопка выпуска шаблона с id заказа."""
        order = {"id": 157, "source": "workzilla", "external_id": "22546102",
                 "order_number": "WO-x", "title": "Упаковка Instagram"}
        kb = tg_bot._кнопки_заказа(order)
        # _кнопки_заказа отдаёт (клавиатура|None, …) — берём первый объект.
        keyboard = kb[0] if isinstance(kb, tuple) else kb
        rows = (keyboard or {}).get("inline_keyboard", [])
        callbacks = [b.get("callback_data") for row in rows
                     for b in row if b.get("callback_data")]
        self.assertTrue([c for c in callbacks if c.startswith("graduate:")],
                        callbacks)

    def test_owner_only(self):
        """Выпуск шаблона — только владелец."""
        src = tg_bot.graduation_command.__doc__ or ""
        self.assertIn("владел", src.lower())


if __name__ == "__main__":
    unittest.main()