# -*- coding: utf-8 -*-
"""Agree button must stop the feed and click Workzilla agreement, no draft."""
import unittest
from unittest.mock import patch

import tg_bot


class AgreeClickResponseTest(unittest.TestCase):
    def test_agree_stops_feed_and_clicks_button(self):
        order = {"id": 1, "source": "workzilla", "external_id": "22696927",
                 "title": "Отзыв", "description": "Нужен отзыв", "status": "new"}
        with patch.object(tg_bot, "согласиться_с_заказом", return_value=True):
            with patch.object(tg_bot, "_заказ_по_source", return_value=order):
                with patch("response_isolation.остановить_всё", return_value={"готово": True}):
                    with patch("cycle.переключить", return_value=True) as switch:
                        with patch("subprocess.run") as run:
                            run.return_value.returncode = 0
                            run.return_value.stdout = '{"ok":true,"verified":true}'
                            run.return_value.stderr = ""
                            with patch.object(tg_bot.profile_switch, "ORDER_CHAT_ID", "-1004478446318"):
                                text, _ = tg_bot.меню_callback(
                                    "agree:workzilla:22696927", "-1004478446318", 1, 353169388)
        self.assertTrue(any(c.args[0] == "respond" for c in switch.call_args_list))
        self.assertTrue(any("wz-agree.ts" in str(c.args) for c in run.call_args_list))
        self.assertIn("отклик", text.lower())


    def test_failed_agreement_reports_reason(self):
        with patch.object(tg_bot, "согласиться_с_заказом", return_value=True):
            with patch.object(tg_bot, "откликнуться_после_согласия",
                              return_value=(False, "order_unavailable")):
                with patch.object(tg_bot.profile_switch, "ORDER_CHAT_ID", "-1004478446318"):
                    text, _ = tg_bot.меню_callback(
                        "agree:workzilla:22646765", "-1004478446318", 1, 353169388)
        self.assertIn("не оставлен", text.lower())
        self.assertIn("недоступен", text.lower())


if __name__ == "__main__":
    unittest.main()
