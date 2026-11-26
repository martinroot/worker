"""Пауза перед возвратом в поиск: вкладка отклика не должна закрываться сразу."""
import unittest
from unittest.mock import patch

import tg_bot


class ResponseHoldBeforeSearchTests(unittest.TestCase):
    def test_hold_defaults_to_ten_seconds(self):
        self.assertEqual(tg_bot._пауза_перед_поиском(), 10)

    def test_hold_reads_env_and_clamps(self):
        with patch.dict("os.environ", {"RESPONSE_HOLD_SECONDS": "30"}):
            self.assertEqual(tg_bot._пауза_перед_поиском(), 30)
        with patch.dict("os.environ", {"RESPONSE_HOLD_SECONDS": "0"}):
            self.assertEqual(tg_bot._пауза_перед_поиском(), 10)
        with patch.dict("os.environ", {"RESPONSE_HOLD_SECONDS": "abc"}):
            self.assertEqual(tg_bot._пауза_перед_поиском(), 10)
        with patch.dict("os.environ", {"RESPONSE_HOLD_SECONDS": "9999"}):
            self.assertEqual(tg_bot._пауза_перед_поиском(), 120)

    def test_sleep_helper_waits_the_hold(self):
        with patch.object(tg_bot.time, "sleep") as sleep:
            tg_bot._подождать_перед_поиском(7)
        sleep.assert_called_once_with(7)


if __name__ == "__main__":
    unittest.main()