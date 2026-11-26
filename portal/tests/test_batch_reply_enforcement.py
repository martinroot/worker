"""TDD: reply_draft из batch-оценки всегда содержит обязательную ссылку."""
import unittest

import mll2


class TestBatchReplyEnforcement(unittest.TestCase):
    def test_video_reply_gets_portfolio_link(self):
        out = mll2.enforce_reply_portfolio(
            'Работаю с Seedance для рилсов. Сделаю.',
            'Короткое видео 9:16 с музыкой и закадровым голосом',
        )
        self.assertIn('https://apimedia.live/portfolio/video/', out)

    def test_voice_reply_gets_voice_link(self):
        out = mll2.enforce_reply_portfolio('Есть опыт озвучки. Сделаю.', 'Нужна озвучка')
        self.assertIn('https://apimedia.live/portfolio/voice/', out)

    def test_existing_link_not_duplicated(self):
        text = 'Сделаю. Портфолио: https://apimedia.live/portfolio/video/'
        self.assertEqual(mll2.enforce_reply_portfolio(text, 'рилс'), text)

    def test_coding_reply_unchanged(self):
        text = 'Делал парсеры — hy4-flash. Сделаю.'
        self.assertEqual(mll2.enforce_reply_portfolio(text, 'парсер на Python'), text)


if __name__ == '__main__':
    unittest.main()
