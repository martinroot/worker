"""Тесты раздела «Профили» на портале.

Владелец: «нам нужно на портале полный разбор профилей-шаблонов. MD / Скилы /
Агенты / Портфолио / Заказы / Итерации-обучений. Сделай прям раздел большой,
для работы».
"""
import asyncio
import json
import unittest
from unittest.mock import patch

import profiles_page


class PageTests(unittest.TestCase):
    def test_page_has_all_six_sections(self):
        html = profiles_page.HTML
        for pane in ("pane-md", "pane-skills", "pane-agents",
                     "pane-portfolio", "pane-orders", "pane-iterations"):
            self.assertIn('id="%s"' % pane, html)
        for tab in ("MD", "Скилы", "Агенты", "Портфолио", "Заказы", "Итерации"):
            self.assertIn(">%s<" % tab, html)

    def test_nav_has_profiles_not_sandbox(self):
        from portal_nav import render_nav
        nav = render_nav("profiles")
        self.assertIn("Профили", nav)
        self.assertIn("profiles", nav)
        self.assertNotIn("Песочница", nav)

    def test_page_is_russian_and_light(self):
        self.assertIn('lang="ru"', profiles_page.HTML)
        self.assertIn('data-bs-theme="light"', profiles_page.HTML)


class ApiTests(unittest.TestCase):
    def _call(self, coro):
        return json.loads(asyncio.get_event_loop().run_until_complete(coro).body)

    def test_error_on_unknown_template(self):
        with patch.object(profiles_page.profile_store, "dossier",
                          return_value=None):
            r = asyncio.get_event_loop().run_until_complete(
                profiles_page.api_get("nope"))
        self.assertEqual(r.status_code, 404)

    def test_sync_without_profile_dir_reports_honestly(self):
        with patch.object(profiles_page, "_profile_dir", return_value=None), \
             patch.object(profiles_page.profile_store, "get",
                          return_value={"id": 1, "name": "x"}), \
             patch.object(profiles_page.profile_store, "update",
                          return_value={"ok": True}):
            out = self._call(profiles_page.api_sync("x"))
        self.assertTrue(out["ok"])
        self.assertEqual(out["imported"], 0)
        self.assertFalse(out["synced"])

    def test_import_skills_without_dir_refuses(self):
        with patch.object(profiles_page, "_profile_dir", return_value=None):
            r = asyncio.get_event_loop().run_until_complete(
                profiles_page.api_import_skills("nope"))
        self.assertEqual(r.status_code, 404)


class SkillParseTests(unittest.TestCase):
    def test_parses_frontmatter(self):
        text = ("---\nname: flyer-a4\ndescription: Листовка А4\n---\n\n"
                "## Шаги\n1. Собрать бриф\n")
        name, desc, body = profiles_page._parse_skill_md(text)
        self.assertEqual(name, "flyer-a4")
        self.assertEqual(desc, "Листовка А4")
        self.assertIn("## Шаги", body)
        self.assertNotIn("---", body)

    def test_handles_missing_frontmatter(self):
        name, desc, body = profiles_page._parse_skill_md("# Просто текст\n")
        self.assertEqual(name, "")
        self.assertEqual(desc, "")
        self.assertIn("Просто текст", body)


if __name__ == "__main__":
    unittest.main()