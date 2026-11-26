"""Тесты каталога шаблонов: ручной выбор, иконки, API.

Владелец: «Сделай пока выбор шаблона из каталога ручной. Красивый каталог с
иконками шаблонов».
"""
import asyncio
import json
import unittest
from unittest.mock import patch

import templates_catalog
import templates_catalog_js

ITEMS = [
    {"id": 1, "name": "video-shorts", "title": "Монтаж видео / Shorts",
     "kind": "video", "status": "active", "skills_count": 5,
     "portfolio_count": 1, "orders_count": 1, "model": "openai/gpt-6-luna",
     "description": "Монтаж вертикальных роликов"},
    {"id": 2, "name": "flyer-design", "title": "Листовки",
     "kind": "design", "status": "draft", "skills_count": 1,
     "portfolio_count": 1, "orders_count": 1, "model": "",
     "description": "Рекламные листовки"},
]


class CatalogTests(unittest.TestCase):
    def test_every_kind_has_icon(self):
        """У каждого типа шаблона должна быть иконка и цвет."""
        for kind, meta in templates_catalog.KINDS.items():
            self.assertTrue(meta["icon"], kind)
            self.assertRegex(meta["color"], r"^#[0-9a-f]{6}$", kind)
            self.assertRegex(meta["bg"], r"^#[0-9a-f]{6}$", kind)

    def test_items_carry_icon_and_label(self):
        with patch.object(templates_catalog.profile_store, "list_templates",
                          return_value=ITEMS):
            items = templates_catalog.catalog_items()
        self.assertEqual(len(items), 2)
        for it in items:
            self.assertTrue(it["icon"])
            self.assertTrue(it["kind_label"])
            self.assertIn("color", it)
            self.assertIn("bg", it)

    def test_retired_hidden(self):
        rows = ITEMS + [{"id": 3, "name": "old", "title": "Старый",
                         "kind": "video", "status": "retired"}]
        with patch.object(templates_catalog.profile_store, "list_templates",
                          return_value=rows):
            items = templates_catalog.catalog_items()
        self.assertNotIn("old", [i["name"] for i in items])

    def test_picker_html_has_search_and_cards(self):
        html = templates_catalog.picker_html("12345")
        self.assertIn('id="tplModal"', html)
        self.assertIn('id="tplSearch"', html)
        self.assertIn('id="tplGrid"', html)
        self.assertIn('id="tplGo"', html)
        # выбранный шаблон уходит в /start полем template
        self.assertIn("template", templates_catalog_js.BRIDGE_JS)

    def test_bridge_posts_template(self):
        js = templates_catalog_js.BRIDGE_JS
        self.assertIn("/start", js)
        self.assertIn("JSON.stringify({template: name})", js)

    def test_catalog_is_injected_into_page(self):
        html = "<html><body><p>x</p></body></html>"
        out = templates_catalog_js.inject(html, ITEMS)
        self.assertIn("video-shorts", out)
        self.assertIn("__pickTemplateFor", out)

    def test_status_labels(self):
        for raw in ("active", "draft", "retired"):
            self.assertIn(raw, templates_catalog.STATUS_LABEL)


class ApiTests(unittest.TestCase):
    def test_catalog_api_shape(self):
        import asyncio
        import orders_page
        with patch.object(templates_catalog.profile_store, "list_templates",
                          return_value=ITEMS):
            loop = asyncio.new_event_loop()
            try:
                resp = loop.run_until_complete(orders_page.templates_catalog_api())
            finally:
                loop.close()
        data = json.loads(resp.body)
        self.assertIn("items", data)
        self.assertEqual(len(data["items"]), 2)


if __name__ == "__main__":
    unittest.main()