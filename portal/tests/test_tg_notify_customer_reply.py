import unittest

import tg_notify


class TelegramCustomerReplyTests(unittest.TestCase):
    def test_ready_card_replaces_risks_plan_questions_with_answer_and_customer_risk(self):
        order = {
            "source": "kwork",
            "external_id": "KW-12345",
            "title": "Fix a form",
            "price": 300,
            "description": "Brief",
        }
        pass2 = {
            "score": 82,
            "time": "3-6 часов при штатном ходе",
            "cost": 500,
            "risks": ["internal risk"],
            "plan": ["internal plan"],
            "questions": ["internal question"],
            "reply_draft": "Добрый день! Готов взяться за форму и уточню, есть ли SSH-доступ.",
            "customer_risk_score": 7,
            "customer_risk_confidence": "medium",
            "customer_risk_reasons": ["low_review_history"],
        }
        text = tg_notify.текст_заказа(order, pass2)
        self.assertIn("Ответ заказчику", text)
        self.assertIn(pass2["reply_draft"], text)
        self.assertIn("Скамность: 7", text)
        self.assertIn("low_review_history", text)
        for old_heading in ("⚠️ Риски:", "📋 План:", "❓ Вопросы заказчику:"):
            self.assertNotIn(old_heading, text)

    def test_unknown_customer_risk_is_not_fabricated_as_a_number(self):
        text = tg_notify.текст_заказа(
            {"source": "workzilla", "external_id": "WZ-12345", "title": "Task", "description": "Brief"},
            {"score": 70, "reply_draft": "Добрый день! Готов изучить задачу и уточнить детали.",
             "customer_risk_score": None, "customer_risk_confidence": "unknown",
             "customer_risk_reasons": ["insufficient_public_data"]},
        )
        self.assertIn("Скамность: —", text)
        self.assertNotIn("5/10", text)

    def test_long_brief_and_reply_stay_within_telegram_limit_and_escape_html(self):
        order = {"source": "profi_ru", "external_id": "PR-12345", "title": "<Task>",
                 "price": 500, "description": "Описание & данные " * 1000,
                 "project_url": "https://profi.ru/backoffice/n.php?o=12345"}
        pass2 = {"score": 90, "reply_draft": "Ответ <готов> & проверен. " * 45,
                 "customer_risk_score": 2, "customer_risk_confidence": "low",
                 "customer_risk_reasons": ["positive_history"]}
        text = tg_notify.текст_заказа(order, pass2)
        self.assertLessEqual(len(text), 4096)
        self.assertIn("&lt;Task&gt;", text)
        self.assertIn("&amp;", text)
        self.assertIn("сокращено", text)


if __name__ == "__main__":
    unittest.main()
