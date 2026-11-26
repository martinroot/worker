"""TDD: отклик короткий, без пересказа ТЗ, со ссылкой при экспертизе."""
import unittest

import reply_prompt


class TestReplyStyle(unittest.TestCase):
    def test_no_task_retelling(self):
        low = reply_prompt.REPLY_PROMPT.lower()
        self.assertIn('не пересказывай', low)
        self.assertIn('не повторяй', low)
        self.assertNotIn('понял задачу как', low)

    def test_short_recognizable_style(self):
        p = reply_prompt.REPLY_PROMPT
        self.assertIn('Понял задачу. Сделаю.', p)
        self.assertIn('топовые ИИ', p)
        self.assertIn('Строго по ТЗ', p)

    def test_portfolio_link_required_with_expertise(self):
        p = reply_prompt.REPLY_PROMPT
        self.assertIn('ХОТЯ БЫ ОДНА ОБЯЗАТЕЛЬНА', p)
        self.assertIn('ПОРТФОЛИО', p)


if __name__ == '__main__':
    unittest.main()
