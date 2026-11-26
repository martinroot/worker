"""Глобальный предохранитель BID_MODE должен быть настраиваемым из UI.

17.11: владелец включил Live у Workzilla в «Откликах», а надпись осталась
«Общий предохранитель BID_MODE: test». Причина: `bids.BID_MODE` читался
только из переменной окружения при импорте, и выставить его из портала было
нельзя — Live был недостижим в принципе.

Правило: предохранитель хранится в настройках портала, читается в рантайме
(без рестарта), а переход в live требует явного подтверждения — по умолчанию
он остаётся test/off, и «сама» биржа его не поднимет.
"""
import json
import tempfile
import unittest
from pathlib import Path

import response_settings


class GlobalModeTests(unittest.TestCase):
    def _path(self, directory, payload=None):
        path = Path(directory) / "mll_settings.json"
        if payload is not None:
            path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_defaults_to_test_when_nothing_is_set(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._path(directory)
            self.assertEqual(response_settings.global_mode(path), "test")

    def test_env_is_the_fallback_only_when_settings_are_silent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._path(directory)
            self.assertEqual(
                response_settings.global_mode(path, env={"FABRA_BID_MODE": "live"}),
                "live")

    def test_settings_win_over_env(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._path(directory, {"responses_global_mode": "test"})
            self.assertEqual(
                response_settings.global_mode(path, env={"FABRA_BID_MODE": "live"}),
                "test")

    def test_round_trip_live(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._path(directory)
            saved = response_settings.set_global_mode("live", path, confirm_live=True)
            self.assertEqual(saved, "live")
            self.assertEqual(response_settings.global_mode(path), "live")

    def test_live_requires_explicit_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._path(directory)
            with self.assertRaises(ValueError):
                response_settings.set_global_mode("live", path, confirm_live=False)
            self.assertEqual(response_settings.global_mode(path), "test")

    def test_unknown_mode_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._path(directory)
            with self.assertRaises(ValueError):
                response_settings.set_global_mode("turbo", path)

    def test_untouched_responses_survive_a_global_mode_change(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._path(directory, {"responses": {"workzilla": {"mode": "live", "auto": True}}})
            response_settings.set_global_mode("live", path, confirm_live=True)
            settings = response_settings.load_settings(path)
            self.assertEqual(settings["workzilla"]["mode"], "live")
            self.assertTrue(settings["workzilla"]["auto"])


if __name__ == "__main__":
    unittest.main()