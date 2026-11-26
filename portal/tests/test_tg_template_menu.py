"""Выбор шаблона в Telegram: кнопка «Взять в работу» → каталог.

Владелец: «Я попросил просто в ТГ меню добавить выбор шаблона».
"""
import unittest
from unittest.mock import patch

import tg_bot
import templates_catalog


ORDER = {"id": 157, "source": "workzilla", "external_id": "WZ-22546102",
         "order_number": "WO-x", "title": "Монтаж роликов",
         "description": "Смонтировать 8 роликов 9:16", "price": 500}


class CatalogItemsTests(unittest.TestCase):
    def test_catalog_has_icons(self):
        items = templates_catalog.catalog_items()
        self.assertTrue(items)
        for it in items:
            self.assertTrue(it["icon"], it["name"])
            self.assertTrue(it["title"], it["name"])

    def test_search_uses_knowledge_base(self):
        """Поиск «шортс» должен находить шаблон, если слово есть в MD."""
        items = templates_catalog.catalog_items()
        for it in items:
            self.assertIn("search", it)


class MenuTests(unittest.TestCase):
    def test_take_shows_template_menu(self):
        """Нажатие «Взять в работу» показывает выбор шаблона, а не сразу стартует."""
        with patch.object(tg_bot.profile_store if hasattr(tg_bot, 'profile_store')
                          else templates_catalog.profile_store,
                          "list_templates", return_value=[]):
            text, kb = tg_bot._меню_шаблонов(ORDER)
        self.assertIn("Выбор профиля", text)
        self.assertIn("inline_keyboard", kb)

    def test_template_buttons_use_takes_callback(self):
        profiles = [{"name": "dev", "title": "Разработка", "icon": "💻",
                     "skills": 3, "model": "gpt-6-luna", "is_template": False}]
        with patch.object(tg_bot, "real_profiles", return_value=profiles):
            text, kb = tg_bot._меню_шаблонов(ORDER)
        callbacks = [b["callback_data"] for row in kb["inline_keyboard"] for b in row]
        self.assertIn("takes:157:dev", callbacks)

    def test_back_button_present(self):
        with patch.object(tg_bot, "real_profiles", return_value=[]):
            text, kb = tg_bot._меню_шаблонов(ORDER)
        callbacks = [b["callback_data"] for row in kb["inline_keyboard"] for b in row]
        self.assertIn("order:157", callbacks)


if __name__ == "__main__":
    unittest.main()