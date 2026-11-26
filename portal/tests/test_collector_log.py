"""QA-тесты для модуля лога сборщиков (collector_log.py).

Все тесты только читают данные — ничего не пишут в биржах и не меняют статусы.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import collector_log


class СборщикСтруктураТесты(unittest.TestCase):
    """собирать() возвращает ожидаемую схему."""

    def test_собирать_возвращает_словарь_с_ключами(self):
        результат = collector_log.собирать()
        self.assertIsInstance(результат, dict)
        for ключ in ("wz_entries", "wz_pull_alive", "parser_alive",
                     "records", "feeds", "logs", "собран_в"):
            self.assertIn(ключ, результат, f"отсутствует ключ {ключ}")

    def test_wz_entries_int(self):
        результат = collector_log.собирать()
        self.assertIsInstance(результат["wz_entries"], int)
        self.assertGreaterEqual(результат["wz_entries"], 0)

    def test_records_список_с_полями(self):
        результат = collector_log.собирать()
        self.assertIsInstance(результат["records"], list)
        if результат["records"]:
            запись = результат["records"][0]
            for поле in ("wid", "status", "fetched_at", "error", "messages", "title"):
                self.assertIn(поле, запись)

    def test_feeds_список(self):
        результат = collector_log.собирать()
        self.assertIsInstance(результат["feeds"], list)

    def test_logs_словарь_с_источниками(self):
        результат = collector_log.собирать()
        self.assertIsInstance(результат["logs"], dict)
        # attendu: workzilla, kwork, insolvo, sandbox
        for источник in ("workzilla", "kwork", "insolvo", "sandbox"):
            self.assertIn(источник, результат["logs"])

    def test_алфы_булевы(self):
        результат = collector_log.собирать()
        self.assertIsInstance(результат["wz_pull_alive"], bool)
        self.assertIsInstance(результат["parser_alive"], bool)


class ЧтениеФайловТесты(unittest.TestCase):
    """Вспомогательные функции чтения работают с реальными и временными файлами."""

    def test_читать_json_реальный_wz_cache(self):
        результат = collector_log._читать_json(
            Path(r"C:/sites/joblock/portal/wz_cache.json"), {})
        self.assertIsInstance(результат, dict)
        self.assertGreaterEqual(len(результат), 0)

    def test_читать_json_отсутствующий_файл_даёт_по_умолчанию(self):
        with tempfile.TemporaryDirectory() as tmp:
            путь = Path(tmp) / "нет_такого.json"
            результат = collector_log._читать_json(путь, {"заглушка": 1})
            self.assertEqual(результат, {"заглушка": 1})

    def test_хвост_файла_возвращает_строки(self):
        with tempfile.TemporaryDirectory() as tmp:
            путь = Path(tmp) / "test.jsonl"
            путь.write_text("a\nb\nc\n", encoding="utf-8")
            хвост = collector_log._хвост_файла(путь, 2)
            self.assertEqual(хвост, ["b", "c"])

    def test_хвост_файла_отсутствующий(self):
        with tempfile.TemporaryDirectory() as tmp:
            путь = Path(tmp) / "missing.jsonl"
            хвост = collector_log._хвост_файла(путь, 10)
            self.assertEqual(хвост, [])


class APIТесты(unittest.TestCase):
    """Эндпоинт /api/collector-log возвращает валидный JSON."""

    def test_api_collector_log_структура(self):
        from collector_log import api_collector_log
        class _Рекуест:
            query_params = {}
        результат = api_collector_log(_Рекуест())
        self.assertEqual(результат.status_code, 200)
        тело = json.loads(результат.body)
        self.assertTrue(тело.get("ok"))
        self.assertIn("wz_entries", тело)
        self.assertIn("собран_в", тело)


if __name__ == "__main__":
    unittest.main()
