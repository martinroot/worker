"""TDD: отдельный пункт «Тест отзывов» на портале."""
import unittest

import app
import portal_nav
import reply_test_page


class TestReplyTestPage(unittest.TestCase):
    def test_nav_has_item(self):
        self.assertIn('reply-test', portal_nav.render_nav('reply-test'))

    def test_page_has_model_prompt_task_and_result(self):
        page = reply_test_page.страница()
        for marker in ('replyTestModel', 'replyTestPrompt', 'replyTestTask',
                       'replyTestResult', 'Проверить'):
            self.assertIn(marker, page)

    def test_endpoint_exists(self):
        paths = {r.path for r in app.app.routes}
        self.assertIn('/reply-test', paths)
        self.assertIn('/api/reply-test/run', paths)


if __name__ == '__main__':
    unittest.main()
