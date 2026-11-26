"""Автотемы по умолчанию ВЫКЛЮЧЕНЫ: топики создаёт только бот по команде.

Владелец (18.11): «Нужно создавать чаты заказы в топиках пока только из бота.
Сейчас реализованы отклики на 1-й бирже. Дальше будет подтверждение заказов
и уже из подтверждённых заказов будут организованы топики».
"""
import os
import unittest
from unittest.mock import MagicMock, patch

import auto_topic


def _drop_flag():
    """Убирает флаг автотем, возвращает прежнее значение."""
    return os.environ.pop("JOBLOCK_AUTO_TOPICS", None)


def _put_flag(saved):
    if saved is None:
        os.environ.pop("JOBLOCK_AUTO_TOPICS", None)
    else:
        os.environ["JOBLOCK_AUTO_TOPICS"] = saved


class EnabledFlagTests(unittest.TestCase):
    def test_disabled_by_default(self):
        saved = _drop_flag()
        try:
            self.assertFalse(auto_topic.enabled())
        finally:
            _put_flag(saved)

    def test_env_flag_turns_it_on(self):
        with patch.dict(os.environ, {"JOBLOCK_AUTO_TOPICS": "1"}):
            self.assertTrue(auto_topic.enabled())

    def test_sweep_refuses_when_disabled(self):
        saved = _drop_flag()
        try:
            result = auto_topic.sweep_ready_orders(limit=5)
        finally:
            _put_flag(saved)
        self.assertEqual(result["created"], 0)
        self.assertIn("выключены", result["reason"])

    def test_sweep_works_when_enabled(self):
        with patch.dict(os.environ, {"JOBLOCK_AUTO_TOPICS": "1"}), \
             patch.object(auto_topic, "ensure_for_order",
                          return_value={"ok": True, "created": True, "thread_id": 1}):
            cur = MagicMock()
            cur.fetchall.return_value = [{"id": 1, "source": "w", "external_id": "WZ-1"}]
            conn = MagicMock()
            conn.cursor.return_value = cur
            with patch("offer_drafts._connect", return_value=conn):
                result = auto_topic.sweep_ready_orders(limit=3)
        self.assertEqual(result["created"], 1)


if __name__ == "__main__":
    unittest.main()