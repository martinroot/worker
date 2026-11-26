"""Этап 2: свежие заказы обогащаются ПЕРВЫМИ, и 502 Telegram не теряет файл."""
import unittest
from unittest.mock import MagicMock, patch

import attach_send
import enrich_details


class PendingOrderPriorityTests(unittest.TestCase):
    """Новый заказ не должен ждать 49 старых — файл нужен сразу."""

    def test_newest_orders_are_batched_first(self):
        cur = MagicMock()
        cur.fetchall.return_value = [
            {"id": 1, "analysis_json": None, "external_id": "1"},
            {"id": 2, "analysis_json": None, "external_id": "2"},
        ]
        conn = MagicMock()
        conn.cursor.return_value = cur
        with patch.object(enrich_details, "_connect", return_value=conn):
            enrich_details.pending_orders(limit=5)
        sql = " ".join(cur.execute.call_args[0][0].split()).upper()
        self.assertIn("DESC", sql, "свежие заказы должны идти первыми")


class RetryableUploadTests(unittest.TestCase):
    """502/503 — сбой шлюза, запрос не дошёл: повтор безопасен."""

    def test_502_is_retryable(self):
        err = _http_error(502)
        with patch("urllib.request.urlopen", side_effect=err), \
             patch("builtins.print"):
            self.assertEqual(attach_send._multipart("t", "sendPhoto", {}, []), "retry")

    def test_503_is_retryable(self):
        err = _http_error(503)
        with patch("urllib.request.urlopen", side_effect=err), \
             patch("builtins.print"):
            self.assertEqual(attach_send._multipart("t", "sendPhoto", {}, []), "retry")

    def test_504_is_not_retried(self):
        """Шлюз-таймаут: запрос мог дойти — повтор дал бы дубль."""
        err = _http_error(504)
        with patch("urllib.request.urlopen", side_effect=err), \
             patch("builtins.print"):
            self.assertIsNone(attach_send._multipart("t", "sendPhoto", {}, []))

    def test_400_is_false(self):
        err = _http_error(400)
        with patch("urllib.request.urlopen", side_effect=err), \
             patch("builtins.print"):
            self.assertIs(attach_send._multipart("t", "sendPhoto", {}, []), False)


class PhotoRetryTests(unittest.TestCase):
    """sendPhoto с 502 повторяется один раз, а не теряет файл."""

    def test_photo_retried_once_after_502(self):
        calls = []

        def fake(token, method, fields, files):
            calls.append(method)
            if len(calls) == 1:
                return "retry"
            return True

        with patch.object(attach_send, "_multipart", side_effect=fake), \
             patch("builtins.print"):
            result = attach_send.послать_вложения("t", "1", [{"path": __file__, "name": "x.jpg"}])
        self.assertEqual(result["sent"], 1)
        self.assertEqual(calls.count("sendPhoto"), 2)

    def test_not_retried_twice(self):
        calls = []

        def fake(token, method, fields, files):
            calls.append(method)
            return "retry"

        with patch.object(attach_send, "_multipart", side_effect=fake), \
             patch("builtins.print"):
            result = attach_send.послать_вложения("t", "1", [{"path": __file__, "name": "x.jpg"}])
        self.assertEqual(result["sent"], 0)
        self.assertLessEqual(calls.count("sendPhoto"), 2)


def _http_error(code):
    import urllib.error
    import io
    return urllib.error.HTTPError("http://x", code, "err", {}, io.BytesIO(b"{")) 


if __name__ == "__main__":
    unittest.main()