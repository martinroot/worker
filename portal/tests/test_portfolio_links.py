"""Portfolio references passed to the evaluator as full contextual material."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import expertise_stack as es


class TestPortfolioLinks(unittest.TestCase):
    def test_all_four_user_urls_are_preserved(self):
        self.assertEqual(es.PORTFOLIO_URLS, {
            'изображения': 'https://apimedia.live/portfolio/image/',
            'видео': 'https://apimedia.live/portfolio/video/',
            'музыка': 'https://apimedia.live/portfolio/music/',
            'озвучка': 'https://apimedia.live/portfolio/voice/',
        })

    def test_full_context_goes_to_model_for_every_task(self):
        blocks = [es.prompt_block('короткий рилс'),
                  es.prompt_block('озвучить рекламный ролик'),
                  es.prompt_block('собрать парсер')]
        self.assertEqual(blocks[0], blocks[1])
        self.assertEqual(blocks[1], blocks[2])
        for url in es.PORTFOLIO_URLS.values():
            self.assertIn(url, blocks[0])

    def test_instruction_requires_contextual_link_selection(self):
        block = es.prompt_block('')
        self.assertIn('ПОРТФОЛИО', block)
        self.assertIn('ориентируйся по контексту', block.lower())
        self.assertIn('не по точным словам', block.lower())


if __name__ == '__main__':
    unittest.main()
