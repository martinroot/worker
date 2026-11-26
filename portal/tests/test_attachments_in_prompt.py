"""TDD: модель видит список приложенных файлов заказа."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mll2


class TestAttachmentsInPrompt(unittest.TestCase):
    def test_01_card_has_attachments(self):
        row = {
            'external_id': 'WZ-1', 'source': 'workzilla', 'title': 'Тест',
            'description': 'ТЗ', 'price': 100,
            'analysis_json': {'details': {'attachments': [
                {'name': 'ППР РУСАЛ 01 02.doc', 'size': 430592},
            ]}},
        }
        card = mll2.pass2_card_from_row(row)
        self.assertEqual(len(card['attachments']), 1)
        self.assertEqual(card['attachments'][0]['name'], 'ППР РУСАЛ 01 02.doc')

    def test_02_prompt_describes_attachments(self):
        card = {
            'external_id': 'WZ-1', 'title': 'Тест', 'description': 'ТЗ',
            'attachments': [
                {'name': 'ППР РУСАЛ 01 02.doc', 'size': 430592, 'path': 'C:/files/a.doc'},
            ],
        }
        prompt = mll2.build_score_prompt([card], 40)
        self.assertIn('ППР РУСАЛ', prompt)
        self.assertIn('0.4', prompt)
        self.assertIn('вложен', prompt.lower())

    def test_03_no_attachments_is_empty(self):
        row = {'external_id': 'WZ-2', 'source': 'workzilla', 'title': 'x',
               'analysis_json': None}
        self.assertEqual(mll2.pass2_card_from_row(row)['attachments'], [])


if __name__ == '__main__':
    unittest.main()
