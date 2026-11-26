"""Оценка агентской выполнимости: число 0–100, отдельно от score."""
import unittest

import mll2
import mll_models
import tg_notify


def item(**kw):
    base = {
        "id": "WZ-1", "score": 70, "verdict": "ready",
        "risks": [], "time": "1 ч", "plan": [], "cost": 1000,
        "questions": [], "reply_draft": "Д" * 40,
        "quote_range_rub": {"min": 500, "max": 1500},
        "customer_risk_score": None, "customer_risk_reasons": [],
        "customer_risk_confidence": "unknown",
        "agentic": 85, "agentic_reason": "всё через API",
    }
    base.update(kw)
    return base


class AgenticFieldTests(unittest.TestCase):
    def test_prompt_asks_for_agentic_score(self):
        p = mll2.build_score_prompt([], 40).lower()
        self.assertIn("агентск", p)
        self.assertIn("agentic", p)

    def test_prompt_defines_numeric_levels(self):
        p = mll2.build_score_prompt([], 40)
        self.assertIn("90–100", p)
        self.assertIn("50–89", p)
        self.assertIn("0–49", p)

    def test_validation_keeps_numeric_agentic(self):
        out = mll_models.validate_pass2_item(item(agentic=72), "WZ-1")
        self.assertIn("agentic", out)
        self.assertEqual(out["agentic"], 72)

    def test_bad_agentic_value_is_rejected(self):
        with self.assertRaises(ValueError):
            mll_models.validate_pass2_item(item(agentic="maybe"), "WZ-1")

    def test_agentic_out_of_range_rejected(self):
        with self.assertRaises(ValueError):
            mll_models.validate_pass2_item(item(agentic=150), "WZ-1")

    def test_agentic_survives_prepare(self):
        out = mll2.prepare_pass2_item(item(agentic=64), "WZ-1", 40, "test-model")
        self.assertEqual(out["agentic"], 64)
        self.assertIn("API", out["agentic_reason"])


class AgenticLabelTests(unittest.TestCase):
    def test_labels_from_numbers(self):
        self.assertEqual(mll2.агент_метка(95), "агент сделает сам")
        self.assertEqual(mll2.агент_метка(90), "агент сделает сам")
        self.assertEqual(mll2.агент_метка(89), "агент + человек")
        self.assertEqual(mll2.агент_метка(50), "агент + человек")
        self.assertEqual(mll2.агент_метка(49), "агент не потянет")

    def test_missing_label(self):
        self.assertEqual(mll2.агент_метка(None), "н/д")


class AgenticCardTests(unittest.TestCase):
    def order(self):
        return {"id": 1, "title": "t", "source": "workzilla", "external_id": "1",
                "price": 100, "raw_json": "{}", "analysis_json": "{}"}

    def test_card_shows_agentic_number(self):
        card = tg_notify.текст_заказа(self.order(), {
            "score": 78, "reply_draft": "Д" * 40,
            "agentic": 89})
        self.assertIn("Агент: 89", card)

    def test_card_shows_dash_when_unknown(self):
        card = tg_notify.текст_заказа(self.order(), {"score": 70})
        self.assertIn("Агент: —", card)


if __name__ == "__main__":
    unittest.main()