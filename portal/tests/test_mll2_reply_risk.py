import unittest

import mll2
import mll_models


class Pass2ReplyRiskTests(unittest.TestCase):
    def setUp(self):
        self.item = {
            "id": "KW-12345",
            "score": 82,
            "verdict": "ready",
            "time": "3-6 часов при штатном ходе",
            "cost": 500,
            "risks": [],
            "plan": [],
            "questions": ["Нужен безопасный SSH-доступ"],
            "reply_draft": "Добрый день! Готов взяться за доработку сайта по указанному ТЗ.",
            "quote_range_rub": {"min": 500, "max": 1200},
            "customer_risk_score": None,
            "customer_risk_reasons": ["insufficient_public_data"],
            "customer_risk_confidence": "unknown",
        }

    def test_pass2_validator_accepts_reply_and_unknown_customer_risk(self):
        validator = getattr(mll_models, "validate_pass2_item", None)
        self.assertTrue(callable(validator), "Pass 2 customer/reply validator is missing")
        result = validator(self.item, "KW-12345")
        self.assertEqual(result["reply_draft"], self.item["reply_draft"])
        self.assertIsNone(result["customer_risk_score"])
        self.assertEqual(result["customer_risk_confidence"], "unknown")

    def test_pass2_validator_rejects_customer_risk_outside_zero_to_hundred(self):
        validator = getattr(mll_models, "validate_pass2_item", None)
        self.assertTrue(callable(validator), "Pass 2 customer/reply validator is missing")
        invalid = dict(self.item, customer_risk_score=101)
        with self.assertRaisesRegex(ValueError, "customer_risk_score"):
            validator(invalid, "KW-12345")

    def test_pass2_validator_allows_missing_reply_from_batch(self):
        validator = getattr(mll_models, "validate_pass2_item", None)
        invalid = dict(self.item)
        invalid.pop("reply_draft", None)
        result = validator(invalid, "KW-12345")
        self.assertEqual(result["reply_draft"], "Сделаю.")

    def test_pass2_card_normalizes_decimal_price_before_json_encoding(self):
        from decimal import Decimal
        row={"external_id":"WZ-DECIMAL-1","source":"workzilla","title":"Task",
             "description":"Full brief","price":Decimal("1500.50"),"project_url":"",
             "raw_json":"{}"}
        card=mll2.pass2_card_from_row(row)
        self.assertEqual(card["price"],1500.5)
        prompt=mll2.build_score_prompt([card],40)
        self.assertIn("1500.5",prompt)

    def test_pass2_card_from_database_row_includes_public_customer_profile(self):
        import json
        row = {
            "external_id": "KW-12345", "source": "kwork", "title": "Доработать сайт",
            "description": "Проверить форму", "price": 300,
            "project_url": "https://kwork.ru/projects/12345",
            "raw_json": json.dumps({"customer_profile": {"rating": 4.8, "review_count": 12, "verified": True},
                                     "customer_activity": "reviewing_prices"}),
        }
        builder = getattr(mll2, "pass2_card_from_row", None)
        self.assertTrue(callable(builder), "Pass 2 row-to-card adapter is missing")
        card = builder(row)
        self.assertEqual(card["source"], "kwork")
        self.assertEqual(card["customer_profile"]["rating"], 4.8)
        self.assertEqual(card["customer_activity"], "reviewing_prices")

    def test_prepare_pass2_persists_reply_risk_and_quote_fields(self):
        prepare = getattr(mll2, "prepare_pass2_item", None)
        self.assertTrue(callable(prepare), "Pass 2 result projection is missing")
        result = prepare(self.item, "KW-12345", 40, "openai/gpt-6-luna")
        self.assertNotIn("reply_draft", result)
        self.assertIsNone(result["customer_risk_score"])
        self.assertEqual(result["customer_risk_reasons"], ["insufficient_public_data"])
        self.assertEqual(result["quote_range_rub"], {"min": 500, "max": 1200})
        self.assertEqual(result["model"], "openai/gpt-6-luna")

    def test_pass2_prompt_contains_order_specific_customer_and_reply_context(self):
        card = {
            "external_id": "KW-12345",
            "title": "Доработать сайт",
            "description": "Нужно поправить форму и проверить сайт https://example.test",
            "price": 300,
            "source": "kwork",
            "project_url": "https://kwork.ru/projects/12345",
            "customer_activity": "reviewing_prices",
            "customer_profile": {
                "profile_url": "https://kwork.ru/user/public-handle",
                "rating": 4.8,
                "review_count": 12,
                "completed_count": 9,
                "projects_posted": 44,
                "hire_rate_percent": 77,
                "verified": True,
            },
        }
        prompt = mll2.build_score_prompt([card], 40)
        self.assertNotIn("reply_draft", prompt)
        self.assertIn("reviewing_prices", prompt)
        self.assertIn("reviewing_prices не является самостоятельным основанием для повышения customer_risk_score", prompt)
        self.assertIn("price_score", prompt)
        self.assertIn("price_comment", prompt)
        self.assertIn("customer_risk_score", prompt)
        self.assertIn("4.8", prompt)
        self.assertIn("44", prompt)
        self.assertIn("77", prompt)
        self.assertIn("300", prompt)
        self.assertIn("SSH", prompt)


    def test_pass2_risk_is_persisted_to_linked_customer_account(self):
        from unittest.mock import patch
        pass2 = {"customer_risk_score": 8, "customer_risk_confidence": "medium",
                 "customer_risk_reasons": ["off_platform_payment_request"]}
        with patch("customer_store.init_db"), patch("customer_store.update_project_risk", return_value=True) as update:
            result = mll2.persist_customer_risk(321, pass2)
        self.assertTrue(result)
        update.assert_called_once_with(321, 8, "medium", ["off_platform_payment_request"])

    def test_unknown_customer_risk_does_not_write_account_score(self):
        from unittest.mock import patch
        with patch("customer_store.update_project_risk") as update:
            result = mll2.persist_customer_risk(321, {"customer_risk_score": None})
        self.assertFalse(result)
        update.assert_not_called()


    def test_kwork_reply_length_is_checked_in_separate_call(self):
        short = dict(self.item, reply_draft="Добрый день, готов взяться.")
        result = mll2.prepare_pass2_item(short, "KW-12345", 40, "openai/gpt-6-luna", source="kwork")
        self.assertNotIn("reply_draft", result)


if __name__ == "__main__":
    unittest.main()
