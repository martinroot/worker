"""Live regressions for separate, link-driven portal pages."""
import re
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BASE = "http://195.63.128.99:8080/portal"
AUTH = "Basic YWRtaW46OTU2OTE2"


def get(path):
    try:
        request = Request(BASE + path, headers={"Authorization": AUTH, "Cache-Control": "no-cache"})
        with urlopen(request, timeout=8) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")


class SeparatePortalPagesTests(unittest.TestCase):
    def test_pages_have_independent_urls(self):
        expected = {
            "/": "Заказы",
            "/collector": "Лог сборщиков",
            "/templates": "Шаблоны",
            "/execution": "Исполнение заказов",
        }
        for path, title in expected.items():
            with self.subTest(path=path):
                status, html = get(path)
                self.assertEqual(status, 200, html[:250])
                self.assertIn(title, html)

    def test_top_navigation_uses_real_anchors_not_inline_global_handlers(self):
        status, html = get("/")
        self.assertEqual(status, 200)
        nav = re.search(r"<nav[^>]*class=[\"'][^\"']*topnav[^\"']*[\"'][^>]*>(.*?)</nav>", html, re.S)
        self.assertIsNotNone(nav, "top navigation is missing")
        links = re.findall(r"<a\b([^>]*)>(.*?)</a>", nav.group(1), re.S)
        self.assertEqual(len(links), 4)
        self.assertTrue(all(re.search(r"href=[\"'](?!#)[^\"']+", attrs) for attrs, _ in links))
        self.assertFalse(any("onclick=" in attrs for attrs, _ in links))


if __name__ == "__main__":
    unittest.main(verbosity=2)
