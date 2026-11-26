"""Автотема: тема на каждый готовый заказ без ручного запуска."""
import unittest
from unittest.mock import MagicMock, patch

import auto_topic

ORDER = {"id": 77, "source": "workzilla", "external_id": "WZ-22536582",
         "order_number": "WO-2b3be180", "title": "Извлечение аудиодорожки",
         "price": 500}


def reset_throttle():
    auto_topic._LAST_TRY.clear()


class EnsureTests(unittest.TestCase):
    def setUp(self):
        reset_throttle()
        self.addCleanup(reset_throttle)

    def test_creates_topic_when_missing(self):
        with patch("chat_topics.ensure_schema"), \
             patch("chat_topics.get_topic", return_value=None), \
             patch("chat_topics.create_topic",
                   return_value={"ok": True, "created": True, "thread_id": 555,
                                 "name": "n"}) as create:
            result = auto_topic.ensure_for_order(ORDER)
        self.assertTrue(result["ok"])
        self.assertTrue(result["created"])
        create.assert_called_once()

    def test_reuses_existing_topic_without_new_create(self):
        with patch("chat_topics.ensure_schema"), \
             patch("chat_topics.get_topic",
                   return_value={"message_thread_id": 9, "name": "n", "status": "open"}), \
             patch("chat_topics.create_topic") as create:
            result = auto_topic.ensure_for_order(ORDER)
        self.assertTrue(result["ok"])
        self.assertFalse(result["created"])
        self.assertTrue(result["reused"])
        create.assert_not_called()

    def test_repeats_dont_spam_telegram(self):
        with patch("chat_topics.ensure_schema"), \
             patch("chat_topics.get_topic", return_value=None), \
             patch("chat_topics.create_topic",
                   return_value={"ok": False, "error": "not enough rights"}):
            first = auto_topic.ensure_for_order(ORDER)
            second = auto_topic.ensure_for_order(ORDER)
        self.assertFalse(first["ok"])
        self.assertTrue(second["skipped"])
        self.assertIn("рано", second["reason"])

    def test_missing_order_identity_is_skipped(self):
        result = auto_topic.ensure_for_order({"title": "x"})
        self.assertTrue(result["skipped"])

    def test_reason_from_telegram_is_preserved(self):
        with patch("chat_topics.ensure_schema"), \
             patch("chat_topics.get_topic", return_value=None), \
             patch("chat_topics.create_topic",
                   return_value={"ok": False, "error": "в группе не включены Topics"}):
            result = auto_topic.ensure_for_order(ORDER)
        self.assertIn("Topics", result["error"])


class SweepTests(unittest.TestCase):
    def setUp(self):
        import os
        self._saved = os.environ.get("JOBLOCK_AUTO_TOPICS")
        os.environ["JOBLOCK_AUTO_TOPICS"] = "1"

    def tearDown(self):
        import os
        if self._saved is None:
            os.environ.pop("JOBLOCK_AUTO_TOPICS", None)
        else:
            os.environ["JOBLOCK_AUTO_TOPICS"] = self._saved
    def test_sweep_creates_up_to_limit(self):
        rows = [{"id": i, "source": "workzilla", "external_id": "WZ-%d" % i,
                 "order_number": "N%d" % i, "title": "t%d" % i, "price": 1}
                for i in range(10)]
        cur = MagicMock()
        cur.fetchall.return_value = rows
        conn = MagicMock()
        conn.cursor.return_value = cur

        calls = []

        def ensure(order, **kw):
            calls.append(order["external_id"])
            return {"ok": True, "created": True, "thread_id": 1}

        with patch("offer_drafts._connect", return_value=conn), \
             patch.object(auto_topic, "ensure_for_order", side_effect=ensure):
            result = auto_topic.sweep_ready_orders(limit=3)
        self.assertEqual(result["created"], 3)
        self.assertEqual(len(calls), 3)

    def test_sweep_counts_skipped_and_failed(self):
        rows = [{"id": 1, "source": "w", "external_id": "WZ-1"}]
        cur = MagicMock()
        cur.fetchall.return_value = rows
        conn = MagicMock()
        conn.cursor.return_value = cur

        with patch("offer_drafts._connect", return_value=conn), \
             patch.object(auto_topic, "ensure_for_order",
                          side_effect=[{"ok": False, "skipped": True, "reason": "рано"}]):
            result = auto_topic.sweep_ready_orders(limit=5)
        self.assertEqual(result["skipped"], 1)
        self.assertEqual(result["created"], 0)

    def test_sweep_survives_db_failure(self):
        with patch("offer_drafts._connect", side_effect=RuntimeError("db down")):
            with self.assertRaises(RuntimeError):
                auto_topic.sweep_ready_orders()


if __name__ == "__main__":
    unittest.main()