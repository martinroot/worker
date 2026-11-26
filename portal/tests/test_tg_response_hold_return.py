"""Вкладка отклика держится N секунд до возврата в поиск."""
import unittest
from unittest.mock import patch

import cycle
import tg_bot


class ResponseHoldReturnTests(unittest.TestCase):
    def test_return_to_search_waits_before_switching(self):
        with patch.object(tg_bot, "_подождать_перед_поиском", return_value=10) as wait, \
             patch.object(cycle, "переключить", return_value=True) as switch:
            tg_bot._вернуть_поиск_после_отклика("d" * 32, "-100", "telegram:response_sent")
        wait.assert_called_once_with()
        switch.assert_called_once_with("search", "telegram:response_sent")


if __name__ == "__main__":
    unittest.main()