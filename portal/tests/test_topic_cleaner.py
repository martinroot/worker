"""Очистка топика: удалить сообщения, но НЕ сам топик.

`DeleteTopicHistoryRequest` удаляет топик целиком (проверено живьём: топик 442
исчез после «очистки»). Для повторного запуска нужен именно clear истории:
`DeleteHistory(peer, max_id, revoke=True)` — чистит сообщения, топик остаётся.
"""
from __future__ import annotations

import unittest

import topic_cleaner as tc


class DecisionTests(unittest.TestCase):
    def test_empty_topic_is_kept(self):
        self.assertTrue(tc.should_clear(topic_id=5, message_ids_=[]))

    def test_topic_with_messages_is_cleared_not_deleted(self):
        self.assertFalse(tc.is_delete_request())

    def test_clear_uses_revoke(self):
        """revoke=True → сообщения удаляются у всех, топик живёт."""
        self.assertTrue(tc.clear_payload(peer="p", max_id=42)["revoke"])

    def test_clear_payload_has_max_id(self):
        payload = tc.clear_payload(peer="p", max_id=42)
        self.assertEqual(payload["max_id"], 42)
        self.assertEqual(payload["peer"], "p")

    def test_clear_payload_never_targets_topic_id(self):
        """Нельзя передавать top_msg_id в очистку — это удаляет топик."""
        payload = tc.clear_payload(peer="p", max_id=1)
        self.assertNotIn("top_msg_id", payload)


class ParseTests(unittest.TestCase):
    def test_parses_message_ids_from_topic_listing(self):
        ids = tc.message_ids([{"id": 10}, {"id": 11}, {"id": 12}])
        self.assertEqual(ids, [10, 11, 12])

    def test_skips_empty_entries(self):
        ids = tc.message_ids([{"id": 1}, {}, {"id": 2}])
        self.assertEqual(ids, [1, 2])

    def test_handles_none(self):
        self.assertEqual(tc.message_ids(None), [])


class ParseTests(unittest.TestCase):
    def test_parses_message_ids(self):
        ids = tc.message_ids([{"id": 10}, {"id": 11}, {"id": 12}])
        self.assertEqual(ids, [10, 11, 12])

    def test_skips_garbage(self):
        self.assertEqual(tc.message_ids([{"id": 1}, {}, {"id": 2}]), [1, 2])

    def test_handles_none(self):
        self.assertEqual(tc.message_ids(None), [])

    def test_max_id_picks_highest(self):
        """Опорная точка очистки — САМОЕ СВЕЖЕЕ сообщение топика."""
        self.assertEqual(tc.max_id_of([{"id": 5}, {"id": 99}, {"id": 42}]), 99)

    def test_max_id_empty_is_zero(self):
        self.assertEqual(tc.max_id_of([]), 0)


class OrderingTests(unittest.TestCase):
    def test_card_goes_first(self):
        self.assertTrue(tc.CARD_FIRST)


if __name__ == "__main__":
    unittest.main()