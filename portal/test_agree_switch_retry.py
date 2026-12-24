# -*- coding: utf-8 -*-
"""Agree must retry the respond switch once after a worker-stop race."""
import unittest
from unittest.mock import patch

import tg_bot


class AgreeSwitchRetryTest(unittest.TestCase):
    def test_switch_retried_once(self):
        order = {"id": 1, "source": "workzilla", "external_id": "22697134",
                 "title": "Каталог", "description": "ТЗ"}
        with patch.object(tg_bot, "_заказ_по_source", return_value=order):
            with patch("response_isolation.остановить_всё", return_value={"готово": True}):
                with patch("cycle.переключить", side_effect=[False, True]) as switch:
                    with patch("cycle.режим_и_фокус", return_value=("search", "")):
                        with patch("time.sleep"):
                            with patch("subprocess.run") as run:
                                run.return_value.returncode = 0
                                run.return_value.stdout = '{"ok":true,"accept":0}'
                                run.return_value.stderr = ""
                                ok, _ = tg_bot.откликнуться_после_согласия(
                                    "workzilla", "22697134", "-1004478446318", 353169388)
        self.assertTrue(ok)
        self.assertEqual(switch.call_count, 3)


if __name__ == "__main__":
    unittest.main()
