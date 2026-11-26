"""TDD: песочница отзывов — список заказов и правка промпта замечаниями."""
import unittest

import reply_test_page


class TestReplySandbox(unittest.TestCase):
    def test_page_has_order_select(self):
        h = reply_test_page.страница()
        self.assertIn('replyTestOrder', h)
        self.assertIn('replyTestNotes', h)
        self.assertIn('rtFixPrompt()', h)
        self.assertIn('ready orders loaded', h.lower())

    def test_recent_orders_helper(self):
        orders = reply_test_page.recent_orders(limit=20)
        self.assertLessEqual(len(orders), 20)
        for o in orders:
            self.assertIn('id', o)
            self.assertIn('title', o)
            self.assertIn('description', o)


if __name__ == '__main__':
    unittest.main()
