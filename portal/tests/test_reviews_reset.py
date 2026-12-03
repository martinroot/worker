# -*- coding: utf-8 -*-
"""Review cleanup must select review cards only and never touch unrelated work."""
import unittest

import reviews_reset


class ReviewSelectionTest(unittest.TestCase):
    def test_selects_yandex_and_site_reviews(self):
        rows = [
            {"id": 1, "title": "Яндекс карты, разместить 2 отзыва", "description": ""},
            {"id": 2, "title": "Разместить отзыв на сайте", "description": "Отзовик"},
            {"id": 3, "title": "Нужен отзыв на страховую компанию", "description": "СОГАЗ"},
            {"id": 4, "title": "Скрипт на PHP", "description": "Разработка"},
        ]
        self.assertEqual(reviews_reset.отзывные_ids(rows), [1, 2, 3])

    def test_empty_input(self):
        self.assertEqual(reviews_reset.отзывные_ids([]), [])


if __name__ == "__main__":
    unittest.main()
