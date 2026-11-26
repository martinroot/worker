"""Детали заказа без файла на диске — не «обогащено».

17.11: этап 2 писал `details` даже когда файлы скачать не удалось (пустой
`path`). В карточке появлялись «файлы», которых нет, и повторный проход уже
не пытался их забрать. Правило: если файл не сохранён — это не успех.
"""
import json
import unittest
from unittest.mock import MagicMock, patch

import enrich_details


def _analysis(details=None, **kw):
    payload = {"mll": "ok", "pass2": {"score": 70}}
    if details is not None:
        payload["details"] = details
    payload.update(kw)
    return json.dumps(payload)


class EnrichmentCompleteness(unittest.TestCase):
    def test_details_with_missing_paths_is_not_enriched(self):
        """Пустой path = файл не сохранён, значит детали не готовы."""
        details = {"fetched_at": "x", "full_description": "ТЗ",
                   "attachments": [{"name": "a.jpg", "path": ""},
                                   {"name": "b.jpg", "path": ""}]}
        self.assertFalse(enrich_details.already_enriched(_analysis(details)))

    def test_details_with_saved_files_is_enriched(self):
        details = {"fetched_at": "x", "full_description": "ТЗ",
                   "attachments": [{"name": "a.jpg", "path": "C:/f/a.jpg", "size": 10}]}
        self.assertTrue(enrich_details.already_enriched(_analysis(details)))

    def test_description_only_details_is_enriched(self):
        """Заказ может быть без файлов вовсе — это нормальный результат."""
        details = {"fetched_at": "x", "full_description": "ТЗ", "attachments": []}
        self.assertTrue(enrich_details.already_enriched(_analysis(details)))

    def test_details_without_full_description_is_not_enriched(self):
        details = {"fetched_at": "x", "full_description": "", "attachments": []}
        self.assertFalse(enrich_details.already_enriched(_analysis(details)))


class MarkGatingTests(unittest.TestCase):
    def test_mark_skips_when_files_missing(self):
        """`mark_details` не должен фиксировать успех с пустыми путями."""
        cur = MagicMock()
        cur.fetchone.return_value = {"analysis_json": "{}"}
        conn = MagicMock()
        conn.cursor.return_value = cur
        with patch.object(enrich_details, "_connect", return_value=conn):
            enrich_details.mark_details(
                5, full_description="ТЗ",
                attachments=[{"name": "a.jpg", "path": "", "url": "u"}],
                url="https://x/5")
        cur.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()