"""TDD: batch-оценка не генерирует reply_draft — он приходит отдельным вызовом."""
import unittest

import mll2


CARD = [{
    'external_id': 'WZ-999001', 'source': 'workzilla',
    'title': 'Клип 9:16 для соцсетей', 'description': 'Смонтировать рилс с музыкой и голосом',
    'price': 500,
}]


class TestBatchNoReply(unittest.TestCase):
    def test_batch_prompt_contains_all_four_urls(self):
        prompt = mll2.build_score_prompt(CARD, 40)
        for url in (
            'https://apimedia.live/portfolio/image/',
            'https://apimedia.live/portfolio/video/',
            'https://apimedia.live/portfolio/music/',
            'https://apimedia.live/portfolio/voice/',
        ):
            self.assertIn(url, prompt)

    def test_batch_prompt_does_not_ask_for_reply_draft(self):
        prompt = mll2.build_score_prompt(CARD, 40)
        self.assertNotIn('reply_draft', prompt)

    def test_catalog_is_passed_to_evaluator(self):
        prompt = mll2.build_score_prompt(CARD, 40)
        self.assertIn('ПОРТФОЛИО', prompt)
        self.assertIn('video/ads', prompt)
        self.assertIn('по контексту', prompt.lower())


if __name__ == '__main__':
    unittest.main()
