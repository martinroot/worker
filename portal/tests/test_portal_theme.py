"""TDD: единая тема портала injected во все HTML-страницы."""
import unittest

import portal_theme


class TestPortalTheme(unittest.TestCase):
    def test_inject_before_head_close(self):
        html = "<html><head><style>.x{color:red}</style></head><body>x</body></html>"
        out = portal_theme.inject(html)
        self.assertLess(out.index('data-portal-theme'), out.index('</head>'))
        self.assertIn('</body>', out)

    def test_idempotent(self):
        html = "<html><head></head><body>x</body></html>"
        once = portal_theme.inject(html)
        twice = portal_theme.inject(once)
        self.assertEqual(once.count('data-portal-theme'), 1)
        self.assertEqual(twice, once)

    def test_nav_fixed_colors(self):
        css = portal_theme.THEME_CSS
        self.assertIn('.topnav{', css)
        self.assertNotIn('var(--line)', css)
        self.assertIn(':root{', css)


if __name__ == '__main__':
    unittest.main()
