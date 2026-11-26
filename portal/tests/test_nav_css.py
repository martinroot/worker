"""TDD: меню одинаково и стилизовано на всех страницах."""
import unittest

import mll2_page
import reply_test_page
import portal_nav
import portal_theme


class TestNavCss(unittest.TestCase):
    def test_central_theme_has_nav_css(self):
        css = portal_theme.THEME_CSS
        self.assertIn('.topnav{', css)
        self.assertIn('.navtab{', css)
        for var in ('--line', '--card', '--fg', '--blue'):
            self.assertIn(var + ':', css)

    def test_no_nav_css_leaked_into_page_body(self):
        for mod in (mll2_page, reply_test_page):
            h = mod.страница()
            body = h[h.find('<body'):]
            self.assertNotIn('.topnav{', body)

    def test_active_tab_marked(self):
        self.assertIn('class="navtab on" href="mll"', mll2_page.страница())
        self.assertIn('class="navtab on" href="reply-test"', reply_test_page.страница())


if __name__ == '__main__':
    unittest.main()
