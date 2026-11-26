"""Один заказ = один ЧИСТЫЙ топик.

Владелец: «каждый новый заказ — с чистого листа, чтобы топики контекст не
пересекался».

Очистка топика ненадёжна (DeleteTopicHistory уносит топик целиком,
DeleteMessages не всегда виден из get_messages). Поэтому правило простое:
если топик есть, но не пуст — создаём НОВЫЙ. Чистый по построению.
"""
from __future__ import annotations

import unittest

import topic_cleaner as tc


class EmptyCheckTests(unittest.TestCase):
    def test_empty_topic_is_clean(self):
        self.assertTrue(tc.is_empty([]))

    def test_topic_with_messages_is_not_clean(self):
        self.assertFalse(tc.is_empty([{"id": 1}]))

    def test_none_is_not_clean(self):
        """Не знаем состояние — считаем грязным, дублей не будет."""
        self.assertFalse(tc.is_empty(None))


class DecisionTests(unittest.TestCase):
    def test_reuse_only_when_empty(self):
        self.assertTrue(tc.can_reuse(topic_id=5, messages=[]))

    def test_recreate_when_dirty(self):
        self.assertFalse(tc.can_reuse(topic_id=5, messages=[{"id": 1}]))

    def test_create_when_no_topic(self):
        self.assertFalse(tc.can_reuse(topic_id=None, messages=[]))


class SafetyTests(unittest.TestCase):
    def test_never_deletes_topic_by_default(self):
        """Удаление топика — только явное действие, не побочный эффект."""
        self.assertFalse(tc.is_delete_request())

    def test_delete_uses_topic_marker(self):
        """Если удаляем топик — нужен id его первого сообщения."""
        payload = tc.delete_topic_payload(peer="p", topic_msg_id=42)
        self.assertEqual(payload["top_msg_id"], 42)
        self.assertEqual(payload["peer"], "p")


class PinTests(unittest.TestCase):
    def test_pin_payload(self):
        payload = tc.pin_payload(peer="p", message_id=77)
        self.assertEqual(payload["id"], 77)

    def test_pin_silent(self):
        self.assertTrue(tc.pin_payload(peer="p", message_id=1)["silent"])


class CardFirstTests(unittest.TestCase):
    def test_card_is_first(self):
        self.assertTrue(tc.CARD_FIRST)

    def test_pin_is_enabled(self):
        self.assertTrue(tc.PIN_CARD)


if __name__ == "__main__":
    unittest.main()