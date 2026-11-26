"""Portfolio URLs are supplied in full; the evaluator selects by meaning."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import expertise_stack as es


class TestPortfolioContext(unittest.TestCase):
    def test_all_four_urls_are_always_in_prompt_block(self):
        for description in ('short-form social clip', 'automate an invoice parser', ''):
            block = es.prompt_block(description)
            for url in (
                'https://apimedia.live/portfolio/image/',
                'https://apimedia.live/portfolio/video/',
                'https://apimedia.live/portfolio/music/',
                'https://apimedia.live/portfolio/voice/',
            ):
                self.assertIn(url, block)

    def test_model_is_told_to_choose_semantically_without_exact_terms(self):
        block = es.prompt_block('задача синонимами, без точных слов')
        self.assertIn('ПОРТФОЛИО', block)
        self.assertIn('по контексту', block.lower())
        self.assertIn('синонимам', block.lower())

    def test_portfolio_context_is_not_filtered_by_task_keywords(self):
        self.assertEqual(es.prompt_block('ролик'), es.prompt_block('парсер'))


if __name__ == '__main__':
    unittest.main()
