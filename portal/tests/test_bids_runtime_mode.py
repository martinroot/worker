"""`BID_MODE` должен читаться в рантайме, а не только из env при импорте.

17.11: владелец выставил Live у Workzilla в UI, а `bids.BID_MODE` остался
`test`, потому что значение бралось из `FABRA_BID_MODE` один раз при импорте
модуля. Из-за этого Live был недостижим без рестарта и правки окружения.
"""
import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bids
import response_settings


class RuntimeBidModeTests(unittest.TestCase):
    def test_effective_mode_reads_portal_setting(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mll_settings.json"
            response_settings.set_global_mode("live", path, confirm_live=True)
            with patch.object(response_settings, "SETTINGS_PATH", path):
                self.assertEqual(bids.effective_mode(), "live")

    def test_setting_wins_over_env(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mll_settings.json"
            response_settings.set_global_mode("test", path)
            with patch.object(response_settings, "SETTINGS_PATH", path), \
                 patch.dict(os.environ, {"FABRA_BID_MODE": "live"}):
                self.assertEqual(bids.effective_mode(), "test")

    def test_falls_back_to_env_when_settings_are_silent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mll_settings.json"
            with patch.object(response_settings, "SETTINGS_PATH", path), \
                 patch.dict(os.environ, {"FABRA_BID_MODE": "live"}):
                self.assertEqual(bids.effective_mode(), "live")

    def test_module_level_mode_reflects_the_setting(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mll_settings.json"
            response_settings.set_global_mode("live", path, confirm_live=True)
            with patch.object(response_settings, "SETTINGS_PATH", path):
                self.assertEqual(bids.current_mode(), "live")


if __name__ == "__main__":
    unittest.main()