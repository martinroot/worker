"""TDD: контракт AJAX-ленты Workzilla (без reload)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import wz_feed_contract as c


class TestWzFeedAjax(unittest.TestCase):
    def test_01_endpoint_is_open_list(self):
        self.assertEqual(c.FEED_ENDPOINT, '/api/order/v6/list/open?hideInsolvoOrders=false')

    def test_02_no_reload_in_parser(self):
        self.assertFalse(c.parser_has_reload(), 'в parser.ts остался reload ленты')

    def test_03_contract_fields(self):
        sample = {'id': 22552863, 'subject': 'Тест', 'description': 'ТЗ',
                  'price': 500, 'modified': 1795187265864, 'files': []}
        card = c.normalize(sample)
        self.assertEqual(card['id'], '22552863')
        self.assertEqual(card['title'], 'Тест')
        self.assertEqual(card['price'], 500)
        self.assertEqual(card['description'], 'ТЗ')

    def test_04_groups_flattened(self):
        data = {'interesting': [{'id': 1, 'subject': 'A'}],
                'other': [{'id': 2, 'subject': 'B'}]}
        items = c.flatten(data)
        self.assertEqual([x['id'] for x in items], [1, 2])


if __name__ == '__main__':
    unittest.main()
