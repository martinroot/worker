"""Syntax and separation checks for the standalone portal pages."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import execution_page
import orders_page_ui
import templates_page


PAGES = {
    "orders": orders_page_ui.page(),
    "templates": templates_page.page(),
    "execution": execution_page.page(),
}


def script_of(html):
    match = re.search(r"<script[^>]*>(.*?)</script>", html, re.DOTALL | re.IGNORECASE)
    if not match:
        raise AssertionError("page has no inline script")
    return match.group(1)


class PortalPageTests(unittest.TestCase):
    def test_each_page_script_parses(self):
        for name, html in PAGES.items():
            with self.subTest(page=name):
                with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as f:
                    f.write(script_of(html))
                    path = f.name
                try:
                    result = subprocess.run(["node", "--check", path], text=True, capture_output=True, timeout=15)
                    self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
                finally:
                    Path(path).unlink(missing_ok=True)

    def test_navigation_uses_real_url_links_on_every_page(self):
        for name, html in PAGES.items():
            with self.subTest(page=name):
                nav = re.search(r"<nav[^>]*>(.*?)</nav>", html, re.DOTALL)
                self.assertIsNotNone(nav)
                links = re.findall(r"<a\b([^>]*)>(.*?)</a>", nav.group(1), re.DOTALL)
                # Shared navigation currently exposes the seven real portal sections
                # (orders, log, templates, execution, sandbox, settings, Pass 2).
                self.assertEqual(len(links), 7)
                self.assertTrue(all(re.search(r"href=[\"'](?!#)[^\"']+", attrs) for attrs, _ in links))
                self.assertFalse(any("onclick=" in attrs for attrs, _ in links))
                self.assertFalse(any("показатьРаздел" in attrs for attrs, _ in links))

    def test_pages_have_separate_responsibilities(self):
        self.assertIn("api/orders", PAGES["orders"])
        self.assertNotIn("template-card", PAGES["orders"])
        self.assertIn("jobsy/api/templates", PAGES["templates"])
        self.assertNotIn("id=\"orders\"", PAGES["templates"])
        self.assertIn("jobsy/api/orders", PAGES["execution"])
        self.assertIn("id=\"orders\"", PAGES["execution"])

    def test_order_monitor_assigns_an_execution_chat_from_context(self):
        html = PAGES["orders"]
        script = script_of(html)
        for token in ("data-assign", "jobsy/api/portal-orders/assign", "jobsy/api/templates", "assign-description", "execution?order="):
            self.assertIn(token, html + script)
        self.assertIn("source_number", script)
        self.assertIn("/context", script)

    def test_execution_order_row_opens_deep_linked_chat(self):
        html = PAGES["execution"]
        script = script_of(html)
        self.assertIn("data-open-order", script)
        self.assertIn("URLSearchParams", script)
        self.assertIn("openChat", script)
        self.assertIn("history.pushState", script)

    def test_template_settings_are_tabbed_and_publish_trained_version(self):
        html = PAGES["templates"]
        self.assertIn("data-tab=\"settings\"", html)
        self.assertIn("data-tab=\"chat\"", html)
        self.assertIn("/publish", html)
        self.assertIn("context_md", html)
        self.assertIn("toolCatalog", html)

    def test_execution_chat_loads_order_history_stages_and_artifacts(self):
        html = PAGES["execution"]
        script = script_of(html)
        self.assertIn("jobsy/api/orders/", script)
        self.assertIn("CURRENT_DETAIL.messages", script)
        self.assertIn("CURRENT_DETAIL.events", script)
        self.assertIn("CURRENT_DETAIL.artifacts", script)
        self.assertIn('id="stage-list"', html)
        self.assertIn('id="artifact-list"', html)

    def test_template_workbench_can_edit_clone_create_and_chat(self):
        html = PAGES["templates"]
        for token in ("systemPrompt", "contextMd", "saveDraft", "publishTemplate", "cloneTemplate", "newTemplate", "jobsy/api/template-chats", "sendMessage"):
            self.assertIn(token, html)

    def test_execution_actions_are_delegated_not_inline(self):
        html = PAGES["execution"]
        self.assertIn('data-action="assign"', html)
        self.assertIn("b.dataset.action", html)
        self.assertNotIn('onclick="execAssign(', html)
        self.assertNotIn('onclick="execStart(', html)


if __name__ == "__main__":
    unittest.main()
