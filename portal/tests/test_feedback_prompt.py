# -*- coding: utf-8 -*-
"""Evaluation prompt must carry good/bad examples into the model."""
import unittest
from unittest.mock import patch

import mll2


class FeedbackPromptTest(unittest.TestCase):
    def test_prompt_contains_positive_and_negative_examples(self):
        good = [{"title": "Отзыв на сайте компании", "description": "реальный опыт"}]
        bad = [{"title": "Установить приложение по qr-коду", "description": "нужен телефон"}]
        with patch("feed_feedback.примеры", return_value=(good, bad)):
            prompt = mll2.build_score_prompt([], 40)
        self.assertIn("ПОЗИТИВНЫЕ ПРИМЕРЫ", prompt)
        self.assertIn("НЕГАТИВНЫЕ ПРИМЕРЫ", prompt)
        self.assertIn("Отзыв на сайте компании", prompt)
        self.assertIn("Установить приложение по qr-коду", prompt)


    def test_prompt_contains_owner_bad_patterns(self):
        prompt = mll2.score_prompt()
        for token in ("заказать карту", "проложите маршрут", "поактивничать",
                      "промокод", "выкуп товаров"):
            self.assertIn(token, prompt)


    def test_prompt_removes_yandex_accounts_and_map_reviews(self):
        prompt = mll2.score_prompt()
        self.assertIn("Яндекс-аккаунты", prompt)
        self.assertIn("отзывы на картах", prompt)
        self.assertNotIn("отзывы на Яндекс.Картах на основе реального опыта", prompt)


if __name__ == "__main__":
    unittest.main()
