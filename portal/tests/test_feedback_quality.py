# -*- coding: utf-8 -*-
"""Feedback-driven feed quality: pure decision logic + prompt examples."""
import unittest

import feed_quality


class FeedbackQualityTest(unittest.TestCase):
    def test_bad_example_blocks_similar_card(self):
        ok, reason = feed_quality.по_примерам(
            {"title": "Установить по qr-коду 4 приложений", "description": ""},
            good=[],
            bad=[{"title": "Установить приложение по qr-коду", "description": ""}],
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "feedback_bad")

    def test_good_example_overrides_static_marker(self):
        card = {"title": "Комментарии на Авито", "description": "честный отзыв"}
        ok, reason = feed_quality.оценка(card, good=[card], bad=[])
        self.assertTrue(ok)
        self.assertEqual(reason, "feedback_good")

    def test_no_examples_keeps_static_gate(self):
        ok, _ = feed_quality.оценка(
            {"title": "Принять звонок по задаче", "description": ""}, good=[], bad=[])
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
