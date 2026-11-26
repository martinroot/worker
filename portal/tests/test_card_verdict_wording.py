"""Карточка не должна врать: отклонённый заказ не «готов взять агентом»."""
import unittest

import tg_notify


def order():
    return {"id": 1, "source": "workzilla", "external_id": "1", "title": "t",
            "price": 100, "raw_json": "{}", "analysis_json": "{}"}


class ScoreLineTests(unittest.TestCase):
    def test_reject_says_not_suitable(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 0, "verdict": "reject",
            "reply_draft": "Д" * 40})
        self.assertIn("не подходит", card.lower())
        self.assertNotIn("готов взять агентом", card.lower())

    def test_ready_says_agent_can_take(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 80, "verdict": "ready",
            "reply_draft": "Д" * 40})
        self.assertIn("готов взять агентом", card.lower())

    def test_low_score_without_verdict_is_not_ready(self):
        card = tg_notify.текст_заказа(order(), {"score": 12,
                                               "reply_draft": "Д" * 40})
        self.assertNotIn("готов взять агентом", card.lower())

    def test_high_risk_gets_warning_not_just_score(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 0, "verdict": "reject",
            "customer_risk_score": 10, "customer_risk_confidence": "high",
            "customer_risk_reasons": ["оформить карту на себя"],
            "reply_draft": "Д" * 40})
        self.assertIn("скам", card.lower())
        self.assertIn("не подходит", card.lower())


if __name__ == "__main__":
    unittest.main()