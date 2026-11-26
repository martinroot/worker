"""TDD: ручное сохранение промпта из песочницы."""
import unittest

import reply_test_page


class TestManualPromptSave(unittest.TestCase):
    def test_button_and_handler(self):
        h = reply_test_page.страница()
        self.assertIn('id="rtSaveBtn"', h)
        self.assertIn('rtSavePrompt()', h)
        self.assertIn("apiPrefix+'/api/mll2/reply-settings'", h)
        self.assertIn('rtPromptMsg', h)


if __name__ == '__main__':
    unittest.main()
