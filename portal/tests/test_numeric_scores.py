"""Три числовые оценки 0–100 в карточке: Оценка, Скамность, Агент."""
import unittest

import mll2
import mll_models
import tg_notify


def order(**kw):
    base = {"id": 1, "source": "workzilla", "external_id": "1", "title": "t",
            "price": 100, "raw_json": "{}", "analysis_json": "{}"}
    base.update(kw)
    return base


class NumericScamTests(unittest.TestCase):
    def test_scam_is_0_100(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 78, "reply_draft": "Д" * 40,
            "customer_risk_score": 20, "customer_risk_confidence": "low",
            "customer_risk_reasons": []})
        self.assertIn("Скамность: 20", card)

    def test_zero_scam_is_shown_as_zero(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 78, "reply_draft": "Д" * 40,
            "customer_risk_score": 0, "customer_risk_confidence": "high",
            "customer_risk_reasons": []})
        self.assertIn("Скамность: 0", card)

    def test_scam_100_is_max(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 0, "verdict": "reject", "reply_draft": "Д" * 40,
            "customer_risk_score": 100, "customer_risk_confidence": "high",
            "customer_risk_reasons": ["оформить карту на себя"]})
        self.assertIn("Скамность: 100", card)
        self.assertIn("не подходит", card.lower())

    def test_unknown_scam_is_dash(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 78, "reply_draft": "Д" * 40})
        self.assertIn("Скамность: —", card)


class NumericAgenticTests(unittest.TestCase):
    def test_agentic_is_numeric(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 78, "reply_draft": "Д" * 40,
            "agentic": 89})
        self.assertIn("Агент: 89", card)

    def test_agentic_zero(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 0, "verdict": "reject", "reply_draft": "Д" * 40,
            "agentic": 0})
        self.assertIn("Агент: 0", card)

    def test_agentic_unknown(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 78, "reply_draft": "Д" * 40})
        self.assertIn("Агент: —", card)

    def test_agentic_label_from_number(self):
        self.assertEqual(mll2.агент_метка(90), "агент сделает сам")
        self.assertEqual(mll2.агент_метка(50), "агент + человек")
        self.assertEqual(mll2.агент_метка(10), "агент не потянет")
        self.assertEqual(mll2.агент_метка(None), "н/д")


class NumericScoreTests(unittest.TestCase):
    def test_score_line_is_bare_number(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 78, "verdict": "ready", "reply_draft": "Д" * 40})
        self.assertIn("Оценка: 78", card)
        self.assertNotIn("Оценка: 78/100", card)


class ValidationTests(unittest.TestCase):
    def base(self, **kw):
        item = {
            "id": "W-1", "score": 78, "verdict": "ready",
            "risks": [], "time": "", "plan": [], "cost": None,
            "questions": [], "reply_draft": "Д" * 40,
            "quote_range_rub": None, "customer_risk_score": 20,
            "customer_risk_reasons": [], "customer_risk_confidence": "low",
            "agentic": 89,
        }
        item.update(kw)
        return item

    def test_accepts_0_100_scam(self):
        out = mll_models.validate_pass2_item(self.base(customer_risk_score=0), "W-1")
        self.assertEqual(out["customer_risk_score"], 0)

    def test_accepts_100_scam(self):
        out = mll_models.validate_pass2_item(self.base(customer_risk_score=100), "W-1")
        self.assertEqual(out["customer_risk_score"], 100)

    def test_rejects_scam_above_100(self):
        with self.assertRaises(ValueError):
            mll_models.validate_pass2_item(self.base(customer_risk_score=101), "W-1")

    def test_rejects_negative_scam(self):
        with self.assertRaises(ValueError):
            mll_models.validate_pass2_item(self.base(customer_risk_score=-1), "W-1")

    def test_accepts_numeric_agentic(self):
        out = mll_models.validate_pass2_item(self.base(agentic=55), "W-1")
        self.assertEqual(out["agentic"], 55)

    def test_rejects_agentic_above_100(self):
        with self.assertRaises(ValueError):
            mll_models.validate_pass2_item(self.base(agentic=101), "W-1")

    def test_agentic_null_is_allowed(self):
        out = mll_models.validate_pass2_item(self.base(agentic=None), "W-1")
        self.assertIsNone(out["agentic"])


if __name__ == "__main__":
    unittest.main()