"""429/5xx от OpenRouter не должны ронять цикл оценки: ретрай с паузой."""
import json
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

import mll2

DRAFT = "Д" * 40
ITEM = {
    "id": "1", "score": 50, "verdict": "ready", "risks": [], "time": "",
    "plan": [], "cost": None, "questions": [], "reply_draft": DRAFT,
    "quote_range_rub": None, "customer_risk_score": None,
    "customer_risk_reasons": [], "customer_risk_confidence": "unknown",
}
BODY = json.dumps({"choices": [{"message": {"content": json.dumps([ITEM])}}]}).encode("utf-8")


def http_error(code):
    return urllib.error.HTTPError("http://x", code, "err", {}, None)


class RetryTests(unittest.TestCase):
    def test_429_is_retried_then_succeeds(self):
        calls = []

        def fake(req, timeout=None):
            calls.append(1)
            if len(calls) < 3:
                raise http_error(429)
            return MagicMock(read=lambda: BODY,
                             __enter__=lambda s: s, __exit__=lambda s, *a: False)

        with patch("urllib.request.urlopen", side_effect=fake), \
             patch("mll2.time.sleep"), patch("mll2._ключ", return_value="t"):
            r = mll2.оценить_батч([{"external_id": "1"}], "m")
        self.assertEqual(len(calls), 3)
        self.assertIn("content", r)

    def test_body_level_429_is_retried(self):
        """OpenRouter отдаёт 200 с error.code=429 — ретрай нужен и здесь."""
        calls = []

        def fake(req, timeout=None):
            calls.append(1)
            if len(calls) < 2:
                return MagicMock(read=lambda: b'{"error":{"code":429,"message":"rate"}}',
                                 __enter__=lambda s: s, __exit__=lambda s, *a: False)
            return MagicMock(read=lambda: BODY,
                             __enter__=lambda s: s, __exit__=lambda s, *a: False)

        with patch("urllib.request.urlopen", side_effect=fake), \
             patch("mll2.time.sleep"), patch("mll2._ключ", return_value="t"):
            r = mll2.оценить_батч([{"external_id": "1"}], "m")
        self.assertEqual(len(calls), 2)
        self.assertIn("content", r)

    def test_gives_up_after_max_attempts(self):
        with patch("urllib.request.urlopen", side_effect=http_error(429)), \
             patch("mll2.time.sleep"), patch("mll2._ключ", return_value="t"):
            with self.assertRaises(urllib.error.HTTPError):
                mll2.оценить_батч([{"external_id": "1"}], "m")

    def test_400_is_not_retried(self):
        calls = []

        def fake(req, timeout=None):
            calls.append(1)
            raise http_error(400)

        with patch("urllib.request.urlopen", side_effect=fake), \
             patch("mll2.time.sleep"), patch("mll2._ключ", return_value="t"):
            with self.assertRaises(urllib.error.HTTPError):
                mll2.оценить_батч([{"external_id": "1"}], "m")
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()