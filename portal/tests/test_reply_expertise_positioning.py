"""TDD: отклик — модели через запятую под задачу, точечная подкатегория."""
import unittest

import reply_prompt
import expertise_stack


class TestExpertisePositioning(unittest.TestCase):
    def test_models_comma_list_for_task(self):
        p = reply_prompt.REPLY_PROMPT
        self.assertIn('через запятую', p)
        self.assertIn('под задачу', p)
        self.assertIn('агентский', p.lower())

    def test_precise_subcategory(self):
        p = reply_prompt.REPLY_PROMPT
        self.assertIn('ТОЧНО', p)
        self.assertIn('не общую', p)

    def test_registry_header_asks_for_comma_list(self):
        b = expertise_stack.prompt_block('сделать рекламный ролик')
        self.assertIn('через запятую', b)


if __name__ == '__main__':
    unittest.main()
