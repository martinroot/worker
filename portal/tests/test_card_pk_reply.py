"""TDD: карточка бота по PK показывает отдельный отклик из БД."""
import unittest
from unittest.mock import patch

import tg_bot


class TestCardByPK(unittest.TestCase):
    def test_kartochka_uses_pk_lookup(self):
        row = {
            'id': 42, 'external_id': 'WZ-1', 'title': 'Логотип',
            'price': 500, 'source': 'workzilla', 'project_url': '',
            'description': 'Логотип для кофейни',
            'analysis_json': '{"pass2":{"reply_draft":"НОВЫЙ отдельный отклик",'
                             '"reply_from_separate_call":true}}',
        }
        with patch.object(tg_bot, '_заказ', return_value=None) as by_ext, \
             patch.object(tg_bot, '_заказ_по_pk', return_value=row) as by_pk:
            card = tg_bot._карточка('42')
        by_pk.assert_called_once_with('42')
        self.assertIn('НОВЫЙ отдельный отклик', card)


if __name__ == '__main__':
    unittest.main()
