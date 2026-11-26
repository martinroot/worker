"""Отклик без пересказа ТЗ + скамность всегда числом."""
import unittest

import mll2
import mll_models
import tg_notify


def order(**kw):
    base = {"id": 1, "source": "workzilla", "external_id": "1", "title": "t",
            "price": 1000, "raw_json": "{}", "analysis_json": "{}"}
    base.update(kw)
    return base


class ReplyPromptTests(unittest.TestCase):
    def setUp(self):
        self.p = mll2.DEFAULT_REPLY_PROMPT.lower()

    def test_prompt_forbids_retelling_the_task(self):
        self.assertIn("не пересказыв", self.p)
        self.assertIn("тз", self.p)

    def test_prompt_is_action_plus_experience_only(self):
        self.assertIn("сделаю", self.p)
        self.assertIn("опыт", self.p)

    def test_prompt_allows_question_but_not_retell(self):
        self.assertIn("вопрос", self.p)


class ScamPromptTests(unittest.TestCase):
    def test_prompt_requires_numeric_scam(self):
        p = mll2.build_score_prompt([], 40)
        low = p.lower()
        self.assertIn("скамность", low)
        self.assertIn("0–100", low)

    def test_prompt_forbids_null_scam(self):
        """Раньше модель пряталась в null — скамность не выводилась."""
        p = mll2.build_score_prompt([], 40)
        low = p.lower()
        self.assertIn("не возвращай null", low)
        self.assertIn("всегда число", low)


class ScamAlwaysShownTests(unittest.TestCase):
    def test_card_shows_zero_scam_when_model_says_zero(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 88, "verdict": "ready", "reply_draft": "Д" * 40,
            "customer_risk_score": 0, "customer_risk_confidence": "high"})
        self.assertIn("Скамность: 0", card)
        self.assertNotIn("Скамность: —", card)

    def test_card_shows_high_scam(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 5, "verdict": "reject", "reply_draft": "Д" * 40,
            "customer_risk_score": 90, "customer_risk_confidence": "high"})
        self.assertIn("Скамность: 90", card)

    def test_card_falls_back_to_dash_only_if_missing(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 70, "verdict": "ready", "reply_draft": "Д" * 40,
            "customer_risk_score": None, "customer_risk_confidence": "unknown"})
        self.assertIn("Скамность: —", card)


class NoTechCodesInCardTests(unittest.TestCase):
    """insufficient_public_data — внутренний код, владельцу он не нужен."""

    def test_tech_code_is_hidden(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 70, "verdict": "ready", "reply_draft": "Д" * 40,
            "customer_risk_score": 5, "customer_risk_confidence": "low",
            "customer_risk_reasons": ["insufficient_public_data"]})
        self.assertNotIn("insufficient_public_data", card)

    def test_real_reason_is_shown(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 5, "verdict": "reject", "reply_draft": "Д" * 40,
            "customer_risk_score": 95, "customer_risk_confidence": "high",
            "customer_risk_reasons": ["просит привести клиентов и принять оплату"]})
        self.assertIn("привести клиентов", card)


class ScamZeroIsNotUnknownTests(unittest.TestCase):
    """0 — это «чисто», а не «нет данных»: карточка не должна путать."""

    def test_zero_is_not_unknown(self):
        self.assertNotEqual(mll2.риск_метка(0), "н/д")

    def test_zero_is_low(self):
        self.assertEqual(mll2.риск_метка(0), "низкий")


if __name__ == "__main__":
    unittest.main()