"""AUTO-параметр откликов: автоматический запуск без клика владельца.

Владелец: «Добавь еще в настройках Отклики - параметр AUTO». Клик владельца
остаётся разрешением на отправку в Live; AUTO лишь снимает необходимость
дожидаться клика по каждой карточке — режим (test/live) продолжает решать,
отправлять или только заполнять форму.
"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import response_settings


class ResponseAutoTests(unittest.TestCase):
    def test_auto_defaults_to_false_for_every_source(self):
        # профильные настройки, а не боевой файл: иначе тест зависит от того,
        # что владелец выставил в UI, и «падает» на живой конфигурации.
        with tempfile.TemporaryDirectory() as directory:
            settings = response_settings.load_settings(Path(directory) / "nonexistent.json")
        for source, config in settings.items():
            self.assertFalse(config.get("auto"), f"{source}: auto должен быть выключен по умолчанию")

    def test_auto_round_trips_through_save_and_load(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mll_settings.json"
            path.write_text(json.dumps({"responses": {"workzilla": {"mode": "test", "auto": True}}}),
                            encoding="utf-8")
            saved = response_settings.save_settings(
                {"responses": {"workzilla": {"mode": "test", "auto": True}}}, path)
            self.assertTrue(saved["workzilla"]["auto"])
            self.assertEqual(response_settings.load_settings(path)["workzilla"]["mode"], "test")

    def test_auto_is_rejected_for_sources_that_are_not_connected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mll_settings.json"
            with self.assertRaises(ValueError):
                response_settings.save_settings(
                    {"responses": {"kwork": {"mode": "off", "auto": True}}}, path)

    def test_partial_save_preserves_auto_of_untouched_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mll_settings.json"
            path.write_text(json.dumps({"responses": {"workzilla": {"mode": "test", "auto": True}}}),
                            encoding="utf-8")
            saved = response_settings.save_settings({"responses": {"kwork": {"mode": "off", "auto": False}}}, path)
            self.assertTrue(saved["workzilla"]["auto"], "сохранение другой биржи не должно сбрасывать AUTO")

    def test_unknown_auto_value_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mll_settings.json"
            with self.assertRaises(ValueError):
                response_settings.save_settings(
                    {"responses": {"workzilla": {"mode": "test", "auto": "yes"}}}, path)


if __name__ == "__main__":
    unittest.main()