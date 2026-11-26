"""Тесты нового меню: Открытые заказы с пагинацией, В работе, Каталог агентов.

Владелец: «Ready-заказы… нужно поменять. Открытые заказы с пагинацией. И в
работе заказы. То что в работе нужно уметь сделать из сессии рабочей сразу
шаблон… на выходе каталог агентов под выполнение. Переработай меню и
управление. Заказы > выполнение > сдача > создание шаблона и заказов,
просмотр истории заказов».
"""
import unittest
from unittest.mock import patch

import tg_bot


class MenuTests(unittest.TestCase):
    def test_root_has_new_sections(self):
        kb = tg_bot.меню_клавиатура()
        flat = [b["callback_data"] for row in kb["inline_keyboard"] for b in row]
        self.assertIn("orders:open:0", flat)
        self.assertIn("orders:work", flat)
        self.assertIn("agents:catalog", flat)
        self.assertIn("orders:history", flat)
        self.assertNotIn("menu:orders", flat)

    def test_open_orders_have_pagination(self):
        rows = [{"id": i, "external_id": "WZ-%d" % i, "title": "t",
                 "price": 100, "source": "workzilla", "analysis_json": "{}"}
                for i in range(12)]
        with patch.object(tg_bot, "_open_orders",
                          side_effect=lambda o=0, l=5: rows[o:o+l]),              patch.object(tg_bot.order_views, "count_open", return_value=12):
            text, kb = tg_bot._меню_открытых(0, limit=5)
        callbacks = [b.get("callback_data") for r in kb["inline_keyboard"]
                     for b in (r if isinstance(r, list) else [r])
                     if isinstance(b, dict)]
        self.assertIn("orders:open:5", callbacks)
        self.assertNotIn("orders:open:0", callbacks)

    def test_pagination_next_page(self):
        rows = [{"id": i, "external_id": "WZ-%d" % i, "title": "t",
                 "price": 0, "source": "workzilla", "analysis_json": "{}"}
                for i in range(10)]
        with patch.object(tg_bot, "_open_orders",
                          side_effect=lambda o=0, l=5: rows[o:o+l]),              patch.object(tg_bot.order_views, "count_open", return_value=10):
            text, kb = tg_bot._меню_открытых(5, limit=5)
        callbacks = [b.get("callback_data") for r in kb["inline_keyboard"]
                     for b in (r if isinstance(r, list) else [r])
                     if isinstance(b, dict)]
        self.assertIn("orders:open:0", callbacks)

    def test_work_orders_have_template_action(self):
        rows = [{"id": 5, "external_id": "WZ-5", "title": "Монтаж роликов",
                 "source": "workzilla", "analysis_json": "{}"}]
        with patch.object(tg_bot, "_work_orders", return_value=rows):
            text, kb = tg_bot._меню_в_работе()
        flat = [b.get("callback_data") for r in kb["inline_keyboard"]
                for b in (r if isinstance(r, list) else [r])
                if isinstance(b, dict) and b.get("callback_data")]
        self.assertTrue(any(x.startswith("fromsession:") for x in flat))
        self.assertTrue(any(x.startswith("order:") for x in flat))

    def test_work_orders_empty_is_honest(self):
        with patch.object(tg_bot, "_work_orders", return_value=[]):
            text, kb = tg_bot._меню_в_работе()
        self.assertIn("В работе", text)


class DBAccessTests(unittest.TestCase):
    def test_open_orders_query_uses_white_and_ready(self):
        text = "".join(tg_bot._OPEN_SQL)
        self.assertIn("white", text)
        self.assertIn("ready", text)
        self.assertNotIn("black", text)

    def test_work_orders_query_uses_in_work_statuses(self):
        text = "".join(tg_bot._WORK_SQL)
        self.assertIn("active", text)
        self.assertIn("running", text)


if __name__ == "__main__":
    unittest.main()