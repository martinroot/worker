"""TDD: оценщик получает ВЕСЬ стек и ВСЕ ссылки, выбирает по контексту сам."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import expertise_stack as es


class TestFullStackToModel(unittest.TestCase):
    def test_01_block_has_all_categories(self):
        block = es.prompt_block('любая задача')
        for cat in es.CATEGORIES:
            self.assertIn(cat, block)
        for model in ('Nano Banana 2 Pro', 'Seedance', 'Suno V6',
                      'GPT 6 Astra', 'Eleven Labs', 'claude-opus-5.5'):
            self.assertIn(model, block)

    def test_02_block_has_all_portfolio_links(self):
        block = es.prompt_block('что угодно')
        for url in es.PORTFOLIO_URLS.values():
            self.assertIn(url, block)

    def test_03_model_chooses_by_context_not_keywords(self):
        block = es.prompt_block('')
        self.assertIn('ориентируйся по контексту', block.lower())
        self.assertIn('ПОРТФОЛИО', block)

    def test_04_same_block_for_any_task(self):
        self.assertEqual(es.prompt_block('видео'), es.prompt_block('парсер'))


if __name__ == '__main__':
    unittest.main()
