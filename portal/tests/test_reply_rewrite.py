"""Отклик заказчику: короткий, человеческий, как пишут живые фрилансеры."""
import unittest

import mll2
import tg_notify


def order():
    return {"id": 1, "title": "Заказ", "source": "workzilla",
            "external_id": "1", "price": 5000, "raw_json": "{}",
            "analysis_json": "{}"}


class ReplyPromptTests(unittest.TestCase):
    def setUp(self):
        self.p = mll2.DEFAULT_REPLY_PROMPT.lower()

    def test_prompt_is_human_action_first(self):
        for required in ("есть опыт", "сделаю", "фрилансер"):
            self.assertIn(required, self.p)

    def test_prompt_shows_short_examples(self):
        for required in ("парсеры", "wordpress", "фотошоп"):
            self.assertIn(required, self.p)

    def test_prompt_forbids_padding(self):
        self.assertIn("не пересказыв", self.p)
        self.assertIn("не описывай задачу, этапы, стек", self.p)

    def test_prompt_asks_for_info_on_vague_orders(self):
        self.assertIn("размыт", self.p)
        self.assertIn("детал", self.p)

    def test_prompt_handles_scam_orders(self):
        self.assertIn("не смогу помочь", self.p)

    def test_prompt_keeps_hard_safety_rules(self):
        for required in ("пароль", "не выдумывай"):
            self.assertIn(required, self.p)


class NumericLabelTests(unittest.TestCase):
    def test_agentic_labels_from_0_100(self):
        self.assertEqual(mll2.агент_метка(90), "агент сделает сам")
        self.assertEqual(mll2.агент_метка(50), "агент + человек")
        self.assertEqual(mll2.агент_метка(10), "агент не потянет")
        self.assertEqual(mll2.агент_метка(None), "н/д")

    def test_scam_labels_from_0_100(self):
        self.assertEqual(mll2.риск_метка(90), "высокий")
        self.assertEqual(mll2.риск_метка(50), "средний")
        self.assertEqual(mll2.риск_метка(10), "низкий")
        self.assertEqual(mll2.риск_метка(None), "н/д")


class TelegramOutputTests(unittest.TestCase):
    def test_card_shows_three_numbers(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 78, "verdict": "ready", "reply_draft": "Д" * 40,
            "customer_risk_score": 20, "customer_risk_confidence": "low",
            "customer_risk_reasons": [],
            "agentic": 89})
        self.assertIn("Оценка: 78", card)
        self.assertIn("Скамность: 20", card)
        self.assertIn("Агент: 89", card)

    def test_card_shows_dashes_for_unknown(self):
        card = tg_notify.текст_заказа(order(), {"score": 78,
                                                "reply_draft": "Д" * 40})
        self.assertIn("Скамность: —", card)
        self.assertIn("Агент: —", card)

    def test_reject_is_not_advertised_as_ready(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 0, "verdict": "reject", "reply_draft": "Д" * 40,
            "customer_risk_score": 100, "customer_risk_confidence": "high",
            "customer_risk_reasons": ["оформить карту на себя"]})
        self.assertIn("не подходит", card.lower())
        self.assertNotIn("готов взять агентом", card.lower())

    def test_reply_shows_word_count(self):
        card = tg_notify.текст_заказа(order(), {
            "score": 78, "reply_draft": "Добрый день! Готов выполнить."})
        self.assertIn("Ответ заказчику", card)
        self.assertIn("слов", card)


if __name__ == "__main__":
    unittest.main()