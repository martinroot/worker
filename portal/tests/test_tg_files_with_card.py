# -*- coding: utf-8 -*-
"""Files must always travel immediately after the order card in Telegram."""
import json
import unittest
from unittest.mock import patch

import tg_notify


class FilesWithCardTest(unittest.TestCase):
    def setUp(self):
        self.row = {
            "id": 1,
            "source": "workzilla",
            "external_id": "WZ-22500001",
            "title": "Тестовый заказ",
            "price": 1000,
            "analysis_json": json.dumps({"pass2": {"notified": True, "score": 80}}),
        }
        self.file = {"name": "brief.pdf", "path": "C:/tmp/brief.pdf", "size": 10}

    def test_publication_sends_card_before_files(self):
        calls = []
        with patch.object(tg_notify, "_конфиг", return_value=("token", "chat")), \
             patch.object(tg_notify, "_api", side_effect=lambda method, data: calls.append((method, data)) or True), \
             patch.object(tg_notify, "_вложения", return_value=[self.file]), \
             patch.object(tg_notify, "послать_вложения", side_effect=lambda *a, **kw: calls.append(("files", kw)) or {"sent": 1, "failed": 0, "total": 1}), \
             patch.object(tg_notify, "клавиатура_отклика", return_value=None), \
             patch.object(tg_notify, "_записать_файлы"):
            ok = tg_notify.опубликовать_с_файлами(self.row, {"score": 80})

        self.assertTrue(ok)
        self.assertEqual(calls[0][0], "sendMessage")
        self.assertEqual(calls[1][0], "files")
        self.assertIn("brief.pdf", calls[0][1]["text"])

    def test_late_files_wait_for_card(self):
        row = dict(self.row)
        row["analysis_json"] = json.dumps({"pass2": {"score": 80}})
        with patch.object(tg_notify, "_конфиг", return_value=("token", "chat")), \
             patch.object(tg_notify, "_вложения", return_value=[self.file]), \
             patch.object(tg_notify, "опубликовать_с_файлами") as publish:
            result = tg_notify.доставить_файлы(row)
        self.assertTrue(result["skipped"])
        self.assertEqual(result["reason"], "card_not_published")
        publish.assert_not_called()

    def test_late_files_republish_card_then_files(self):
        with patch.object(tg_notify, "_конфиг", return_value=("token", "chat")), \
             patch.object(tg_notify, "_вложения", return_value=[self.file]), \
             patch.object(tg_notify, "_файлы_отправлены", return_value=False), \
             patch.object(tg_notify, "опубликовать_с_файлами", return_value=True) as publish:
            result = tg_notify.доставить_файлы(self.row)
        self.assertTrue(result["ok"])
        self.assertTrue(result["republished"])
        publish.assert_called_once()

    def test_ready_publication_is_single_entry_point(self):
        with patch.object(tg_notify, "_конфиг", return_value=("token", "chat")), \
             patch.object(tg_notify, "опубликовать_с_файлами", return_value=True) as publish, \
             patch.object(tg_notify, "послать_вложения") as direct:
            ok = tg_notify.послать_ready(self.row, {"score": 80})
        self.assertTrue(ok)
        publish.assert_called_once()
        direct.assert_not_called()


if __name__ == "__main__":
    unittest.main()
