"""TDD: песочница — заказы со статусом ready («оценка_вайт» в ленте)."""
import unittest

import reply_test_page


class TestSandboxReadyOrders(unittest.TestCase):
    def test_only_ready_with_analysis(self):
        rows = [
            {'external_id': 'R1', 'source': 'workzilla', 'title': 'оценка вайт', 'description': 'd',
             'status': 'ready', 'analysis_json': '{}'},
            {'external_id': 'W1', 'source': 'workzilla', 'title': 'white', 'description': 'd',
             'status': 'white', 'analysis_json': '{}'},
            {'external_id': 'N1', 'source': 'workzilla', 'title': 'новый', 'description': 'd',
             'status': 'new', 'analysis_json': None},
            {'external_id': 'R2', 'source': 'workzilla', 'title': 'без оценки', 'description': 'd',
             'status': 'ready', 'analysis_json': None},
        ]
        orders = reply_test_page.filter_ready_orders(rows, 20)
        self.assertEqual([o['id'] for o in orders], ['R1'])

    def test_real_orders_are_ready(self):
        orders = reply_test_page.recent_orders(20)
        self.assertLessEqual(len(orders), 20)
        for o in orders:
            self.assertEqual(o.get('status'), 'ready')


if __name__ == '__main__':
    unittest.main()
