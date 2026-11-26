"""TDD: опции запуска нового пейплайна при выборе 'empty'."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tg_bot


ORDER = {
    'id': 7, 'external_id': 'WZ-TEST', 'source': 'workzilla',
    'title': 'Тест', 'external_id': 'WZ-TEST',
}


class TestEmptyLaunchOptions(unittest.TestCase):
    def test_01_empty_shows_two_extra_options(self):
        """При выборе empty показываем 'С нуля' и 'Собрать из базы'."""
        with patch.object(tg_bot, 'real_profiles', return_value=[
            {'name': 'empty', 'icon': '🗂', 'skills': 1, 'is_template': False},
        ]):
            txt, kb = tg_bot._меню_шаблонов(ORDER)
        data = [b[0]['callback_data'] for b in kb['inline_keyboard']]
        labels = [b[0]['text'] for b in kb['inline_keyboard']]
        self.assertTrue(any('С нуля' in x for x in labels), labels)
        self.assertTrue(any('из базы' in x.lower() for x in labels), labels)
        self.assertTrue(any(d.startswith('fresh:') for d in data), data)
        self.assertTrue(any(d.startswith('frombase:') for d in data), data)

    def test_02_non_empty_has_no_extra(self):
        with patch.object(tg_bot, 'real_profiles', return_value=[
            {'name': 'pdf-edit-pro', 'icon': '📄', 'skills': 5, 'is_template': True},
        ]):
            _, kb = tg_bot._меню_шаблонов(ORDER)
        data = [b[0]['callback_data'] for b in kb['inline_keyboard']]
        self.assertFalse(any(d.startswith('fresh:') for d in data))

    def test_03_fresh_callback_dispatches_to_empty(self):
        """'С нуля' = тот же dispatch с шаблоном empty."""
        txt, kb = tg_bot._меню_сбора(ORDER, mode='fresh')
        self.assertIn('MLL', txt)
        self.assertIn('файл', txt.lower())

    def test_04_frombase_lists_relevant_skills(self):
        with patch.dict('sys.modules', {'skill_library': __import__('unittest.mock', fromlist=['MagicMock']).MagicMock()}) as mods:
            sl = mods['skill_library']
            sl.search.return_value = [
                {'name': 'pdf-pro', 'source': 'clawhub', 'description': 'PDF'},
                {'name': 'seo-audit', 'source': 'clawhub', 'description': 'SEO'},
            ]
            sl.ensure_schema.return_value = None
            with patch('pipeline_composer.compose', return_value={
                'skills': ['pdf-pro'], 'pipeline': ['a'], 'checks': ['c'],
                'score': {'match': 90, 'technical': 90, 'ready': 90}, 'source': 'mll'}):
                txt, kb = tg_bot._меню_сбора(ORDER, mode='frombase')
        flat = ' '.join(b[0]['text'] for b in kb['inline_keyboard'])
        self.assertIn('pdf-pro', flat)


if __name__ == '__main__':
    unittest.main()
