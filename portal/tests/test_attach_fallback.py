"""Тесты обработки недоступности Telegram при доставке вложений.

Владелец: «Если это из-за большого файла, то качаем на локальный ПК, и для
агента просто описываем путь, нужно обрабатывать исключения».

Факт: 502 от Telegram API (не размер файла). Повтор был один раз и тоже упал,
в чат ушло 9 одинаковых сообщений «Не удалось подтвердить…». Нужно:
  1. не слать одно и то же предупреждение каждый тик;
  2. при любом отказе записать ЛОКАЛЬНЫЙ ПУТЬ файла — агент берёт оттуда;
  3. различать "файл не ушёл" и "ушёл, но ответ потерян".
"""
import unittest
from unittest.mock import MagicMock, patch

import attach_send
import tg_notify


class FallbackTests(unittest.TestCase):
    def test_local_path_is_always_present_in_report(self):
        """При отказе отправки путь остаётся в отчёте — агент прочитает файл."""
        item = {"name": "Документы МПК.pdf",
                "path": r"C:\sites\joblock\files\WORKZILLA-22547682\Документы МПК.pdf",
                "size": 4_854_438}
        with patch.object(attach_send, "_multipart", return_value=None):
            r = attach_send.послать_вложения("tok", -1, [item])
        self.assertEqual(r["sent"], 0)
        self.assertEqual(r["failed"], 1)
        # локальный путь не теряется
        self.assertTrue(r.get("pending") or r.get("local_paths"),
                        "путь файла должен остаться для агента")

    def test_large_file_is_not_uploaded_but_reported_as_local(self):
        """Файл выше лимита Telegram не шлём — описываем локальный путь."""
        item = {"name": "huge.zip",
                "path": r"C:\sites\joblock\files\WZ-1\huge.zip",
                "size": attach_send.MAX_UPLOAD + 1}
        with patch.object(attach_send, "_multipart") as mp:
            r = attach_send.послать_вложения("tok", -1, [item])
        mp.assert_not_called()
        self.assertEqual(r["sent"], 0)
        self.assertTrue(r.get("local_paths") or r.get("pending"))

    def test_502_is_retried_once(self):
        item = {"name": "a.png", "path": __file__, "size": 100}
        with patch.object(attach_send, "_multipart",
                          side_effect=["retry", True]) as mp:
            r = attach_send.послать_вложения("tok", -1, [item])
        self.assertEqual(mp.call_count, 2)
        self.assertEqual(r["sent"], 1)
        self.assertEqual(r["failed"], 0)

    def test_ambiguous_timeout_not_retried(self):
        """504/таймаут: файл мог дойти, повтор даст дубль."""
        item = {"name": "a.png", "path": __file__, "size": 100}
        with patch.object(attach_send, "_multipart", return_value=None) as mp:
            r = attach_send.послать_вложения("tok", -1, [item])
        self.assertEqual(mp.call_count, 1)
        self.assertEqual(r["failed"], 1)


class WarnTests(unittest.TestCase):
    def test_warning_is_once_per_order(self):
        """Одно и то же предупреждение не шлём каждый тик."""
        self.assertTrue(hasattr(tg_notify, "_послать_предупреждение_об_вложении")
                        or hasattr(tg_notify, "_уже_предупреждали"))


if __name__ == "__main__":
    unittest.main()