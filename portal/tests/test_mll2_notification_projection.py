import json
import unittest
from unittest.mock import patch

import mll2
import tg_notify


class _Cursor:
    def __init__(self, row):
        self.row = row
        self.rows = []
        self.sql = ""

    def execute(self, sql, params=None):
        self.sql = sql
        if sql.lstrip().upper().startswith("SELECT"):
            selected = sql.split("FROM", 1)[0].split("SELECT", 1)[1]
            columns = [part.strip().split()[-1].strip("`") for part in selected.split(",")]
            self.rows = [{key: self.row[key] for key in columns if key in self.row}]

    def fetchall(self):
        return self.rows

    def close(self):
        pass


class _Connection:
    def __init__(self, row):
        self.cur = _Cursor(row)

    def cursor(self, *args):
        return self.cur

    def close(self):
        pass


class Pass2NotificationProjectionTests(unittest.TestCase):
    def test_ready_notification_query_includes_source_and_apply_metadata(self):
        row = {
            "id": 10,
            "source": "workzilla",
            "external_id": "WZ-12345",
            "title": "Fix website form",
            "description": "Client brief",
            "price": 1200,
            "order_number": None,
            "project_url": "https://client.work-zilla.com/freelancer/12345",
            "raw_json": json.dumps({"customer_profile": {
                "profile_url": "https://client.work-zilla.com/profile/123",
                "rating": 4.8,
                "review_count": 12,
                "verified": True,
            }}),
            "analysis_json": "{}",
        }
        connections = []

        def connect(*args, **kwargs):
            connection = _Connection(row)
            connections.append(connection)
            return connection

        model_output = {
            "content": json.dumps([{
                "id": "WZ-12345",
                "score": 85,
                "verdict": "ready",
                "risks": [],
                "time": "2h",
                "plan": [],
                "questions": [],
                "reply_draft": "Добрый день! Готов взяться за форму сайта, уточню детали доступа.",
                "quote_range_rub": {"min": 500, "max": 1200},
                "customer_risk_score": 3,
                "customer_risk_reasons": ["verified_profile"],
                "customer_risk_confidence": "medium",
            }]),
            "usage": {"prompt_tokens": 10, "completion_tokens": 10},
            "cost_usd": 0.00001,
            "model": "openai/gpt-6-luna",
        }
        sent = []
        captured_cards = []

        def evaluate_batch(cards, model=None):
            captured_cards.extend(cards)
            return model_output

        def notify(order, pass2):
            sent.append((order.copy(), pass2.copy()))
            return True

        with (
            patch("pymysql.connect", side_effect=connect),
            patch.object(mll2, "оценить_батч", side_effect=evaluate_batch),
            patch.object(mll2, "лог_запись"),
            patch.object(tg_notify, "послать_ready", side_effect=notify),
        ):
            mll2.прогон()

        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][0].get("source"), "workzilla")
        self.assertEqual(captured_cards[0]["customer_profile"]["rating"], 4.8)
        self.assertEqual(
            sent[0][1]["reply_draft"],
            "Добрый день! Готов взяться за форму сайта, уточню детали доступа.",
        )
        self.assertEqual(sent[0][1]["customer_risk_score"], 3)
        keyboard = tg_notify.клавиатура_отклика(sent[0][0])
        self.assertEqual(keyboard["inline_keyboard"][0][0]["callback_data"], "apply:10")
        self.assertEqual(keyboard["inline_keyboard"][0][1]["callback_data"], "train:10")


if __name__ == "__main__":
    unittest.main()
