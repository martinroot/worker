# -*- coding: utf-8 -*-
"""Feed header must show a human-readable parser heartbeat."""
import unittest

import orders_page


class HeartbeatFormatTest(unittest.TestCase):
    def test_fresh(self):
        self.assertEqual(orders_page.формат_возраста(12), "12 с назад")

    def test_minutes(self):
        self.assertEqual(orders_page.формат_возраста(95), "1 мин 35 с назад")


if __name__ == "__main__":
    unittest.main()
