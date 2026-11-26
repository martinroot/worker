"""TDD: реестр стека для оценщика откликов."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import expertise_stack as es


class TestExpertiseStack(unittest.TestCase):
    def test_01_all_categories(self):
        self.assertEqual(set(es.CATEGORIES),
                         {'изображения', 'видео', 'музыка', 'текст', 'озвучка', 'кодинг'})

    def test_02_video_task_picks_video_models(self):
        names = es.relevant('Смонтировать шортс 9:16, нужны видео и озвучка')
        flat = ' '.join(names).lower()
        self.assertIn('seedance', flat)
        self.assertIn('eleven', flat)

    def test_03_logo_task_picks_vector(self):
        names = es.relevant('Сделать векторный логотип и брендбук')
        flat = ' '.join(names).lower()
        self.assertIn('recraft', flat)
        self.assertIn('vector', flat)

    def test_04_coding_task_picks_models(self):
        names = es.relevant('Написать парсер и автоматизацию, Python')
        flat = ' '.join(names).lower()
        self.assertIn('claude', flat)

    def test_05_block_is_compact(self):
        block = es.prompt_block('Сделать логотип')
        self.assertLessEqual(len(block), 6000)
        self.assertIn('РЕЕСТР ИНСТРУМЕНТОВ', block)


if __name__ == '__main__':
    unittest.main()
