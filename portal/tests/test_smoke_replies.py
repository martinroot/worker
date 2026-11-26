"""TDD: проверки качества отклика для smoke-прогона."""
import unittest

import smoke_replies


class TestSmokeChecks(unittest.TestCase):
    def test_no_task_retelling(self):
        text = 'Понял задачу: нужен реферат о свободе слова. Сделаю.'
        issues = smoke_replies.check_reply(text, 'Написать реферат о свободе слова')
        self.assertIn('пересказ ТЗ', issues)

    def test_good_short_reply_passes(self):
        text = ('Понял задачу. Сделаю. Работаю с GPT 6 Astra, сверю факты. Строго по ТЗ.\n'
                'Портфолио: https://apimedia.live/portfolio/image/art/')
        issues = smoke_replies.check_reply(text, 'Написать текст и иллюстрацию')
        self.assertEqual(issues, [])

    def test_banned_model_is_flagged(self):
        text = 'Понял задачу. Сделаю. Работаю с gpt-6.1-sol. Строго по ТЗ.'
        issues = smoke_replies.check_reply(text, 'Написать парсер')
        self.assertIn('запрещённая модель', issues)

    def test_missing_portfolio_for_generative_task(self):
        text = 'Понял задачу. Сделаю. Работаю с Kling AI. Строго по ТЗ.'
        issues = smoke_replies.check_reply(text, 'Сделать рекламное видео')
        self.assertIn('нет ссылки на портфолио', issues)

    def test_no_greeting(self):
        text = 'Здравствуйте! Понял задачу. Сделаю.'
        issues = smoke_replies.check_reply(text, 'Написать статью')
        self.assertIn('приветствие', issues)

    def test_no_meta_reasoning_about_self_or_data(self):
        text = ('Похожих работ в предоставленной информации нет — не буду приписывать '
                'себе портфолио. Сделаю. Использую Blender.')
        issues = smoke_replies.check_reply(text, 'Настроить кузов в BeamNG')
        self.assertIn('мета-рассуждение', issues)

    def test_no_secretary_tone(self):
        text = ('Понял задачу. Сделаю. В предоставленных материалах фото нет, '
                'поэтому уточните версию кузова.')
        issues = smoke_replies.check_reply(text, 'Сделать кузов')
        self.assertIn('мета-рассуждение', issues)


if __name__ == '__main__':
    unittest.main()
