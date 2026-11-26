"""TDD: конфиг загрузки портфолио Kwork."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import kwork_portfolio_config as cfg


class TestPortfolioConfig(unittest.TestCase):
    def test_categories_from_kwork_api(self):
        cats = cfg.load_catalog()
        self.assertGreaterEqual(len(cats['categories']), 25)
        self.assertGreaterEqual(len(cats['parentCategories']), 6)

    def test_type_by_category(self):
        self.assertEqual(cfg.type_for(306), 'photo')   # ИИ-генерация изображений
        self.assertEqual(cfg.type_for(300), 'video')   # ИИ-генерация видео
        self.assertEqual(cfg.type_for(20), 'audio')    # Аудиозапись и озвучка
        self.assertEqual(cfg.type_for(73), 'pdf')      # Тексты

    def test_parent_of_category(self):
        self.assertEqual(cfg.parent_for(306), 15)      # Дизайн

    def test_job_schema(self):
        job = {'title': 'Работа', 'category_id': 306,
               'files': ['/path/a.png'], 'cover': '/path/cover.png'}
        cfg.validate_job(job)
        self.assertTrue(cfg.category_exists(306))
        with self.assertRaises(ValueError):
            cfg.validate_job({'title': '', 'category_id': 306, 'files': []})


if __name__ == '__main__':
    unittest.main()
