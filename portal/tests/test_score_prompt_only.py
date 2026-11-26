"""TDD: отдельный редактируемый промпт оценки (без отзыва)."""
import unittest

import mll2


class TestScorePromptOnly(unittest.TestCase):
    def test_score_prompt_has_no_reply_instructions(self):
        p = mll2.build_score_prompt([{'external_id': 'WZ-1', 'source': 'workzilla',
                                      'title': 'Ролик', 'description': 'Видео'}], 40)
        self.assertNotIn('Ответ заказчику', p)
        self.assertNotIn('НАСТРАИВАЕМЫЙ ПРОМПТ', p)
        self.assertNotIn('Сделаю.', p)

    def test_editable_score_prompt_setting_exists(self):
        self.assertTrue(hasattr(mll2, 'score_prompt'))
        self.assertIsInstance(mll2.score_prompt(), str)
        self.assertIn('оцен', mll2.score_prompt().lower())

    def test_score_prompt_uses_saved_setting(self):
        p = mll2.build_score_prompt([{'external_id': 'WZ-1', 'source': 'workzilla',
                                      'title': 'Сайт', 'description': 'Форма'}], 40)
        self.assertIn(mll2.score_prompt(), p)


if __name__ == '__main__':
    unittest.main()
