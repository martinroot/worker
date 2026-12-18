# -*- coding: utf-8 -*-
"""All members of the orders chat may administer orders, not just the owner."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import profile_switch
import tg_bot


class ChatWideAdminTest(unittest.TestCase):
    def test_profile_manager_authorizes_by_chat_only(self):
        with tempfile.TemporaryDirectory() as td:
            m = profile_switch.GatewayProfileManager(
                profile_root=Path(td), state_file=Path(td) / "active.json",
                hermes_cli="hermes", runner=lambda *a, **k: None)
            self.assertTrue(m._authorized("-1004478446318", "7525923034"))
            self.assertFalse(m._authorized("-1004434028499", "353169388"))

    def test_agree_button_allows_other_chat_member(self):
        with patch.object(tg_bot, "согласиться_с_заказом", return_value=True):
            with patch.object(tg_bot.profile_switch, "ORDER_CHAT_ID", "-1004478446318"):
                text, _ = tg_bot.меню_callback(
                    "agree:workzilla:22696163", "-1004478446318", 1, 7525923034)
        self.assertIn("Согласился", text)


if __name__ == "__main__":
    unittest.main()
