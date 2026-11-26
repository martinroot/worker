"""Этап 2: детали только для прошедших блэклист (white/ready), не для black."""
import json
import unittest
from unittest.mock import MagicMock, patch

import enrich_details


class FakeCursor:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.scripts = []

    def execute(self, sql, params=None):
        self.scripts.append((" ".join(sql.split()), params))

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class FakeConn:
    def __init__(self, rows=None):
        self.cur = FakeCursor(rows)

    def cursor(self):
        return self.cur

    def close(self):
        pass


def row(**kw):
    base = {"id": 1, "source": "workzilla", "external_id": "22540881",
            "title": "t", "description": "d", "price": 100,
            "project_url": "https://client.work-zilla.com/freelancer/22540881",
            "raw_json": "{}", "analysis_json": "{}"}
    base.update(kw)
    return base


class AlreadyEnrichedTests(unittest.TestCase):
    def test_empty_analysis_is_not_enriched(self):
        self.assertFalse(enrich_details.already_enriched("{}"))
        self.assertFalse(enrich_details.already_enriched(None))

    def test_details_marker_counts_as_enriched(self):
        payload = json.dumps({"details": {"full_description": "ТЗ", "attachments": [], "fetched_at": "x"}})
        self.assertTrue(enrich_details.already_enriched(payload))

    def test_other_analysis_is_not_enriched(self):
        self.assertFalse(enrich_details.already_enriched(json.dumps({"mll": "ok"})))


class PendingTests(unittest.TestCase):
    def test_blacklisted_orders_are_never_selected(self):
        cur = FakeCursor([])
        conn = FakeConn()
        conn.cur = cur
        with patch.object(enrich_details, "_connect", return_value=conn):
            enrich_details.pending_orders(limit=5)
        sql = cur.scripts[0][0]
        # Никаких black/dublicate — именно это убирает спам переходов.
        self.assertIn("status IN ('white','ready')", sql)
        self.assertNotIn("black", sql)

    def test_already_enriched_skipped_without_new_query(self):
        conn = FakeConn([row(analysis_json=json.dumps({"details": {"full_description": "ТЗ", "attachments": [], "fetched_at": "x"}}))])
        with patch.object(enrich_details, "_connect", return_value=conn):
            out = enrich_details.pending_orders(limit=5)
        self.assertEqual(out, [])

    def test_numeric_ids_only(self):
        cur = FakeCursor([])
        conn = FakeConn()
        conn.cur = cur
        with patch.object(enrich_details, "_connect", return_value=conn):
            enrich_details.pending_orders(limit=5)
        sql = cur.scripts[0][0]
        self.assertIn("REGEXP", sql)


class MarkTests(unittest.TestCase):
    def test_mark_details_preserves_existing_analysis(self):
        cur = FakeCursor([{"analysis_json": json.dumps({"mll": "ok", "pass2": {"score": 70}})}])
        conn = FakeConn()
        conn.cur = cur
        with patch.object(enrich_details, "_connect", return_value=conn):
            enrich_details.mark_details(5, full_description="ТЗ", attachments=[{"name": "a", "path": "C:/f/a.jpg", "size": 5}],
                                        url="https://x/5")
        update = [c for c in cur.scripts if c[0].startswith("UPDATE market_projects SET analysis_json")][0]
        data = json.loads(update[1][0])
        self.assertEqual(data["mll"], "ok")
        self.assertEqual(data["pass2"]["score"], 70)
        self.assertEqual(data["details"]["full_description"], "ТЗ")


class EnrichTests(unittest.TestCase):
    def test_missing_url_fails_without_subprocess(self):
        with patch("subprocess.run") as run:
            result = enrich_details.enrich({"id": 1, "source": "w", "external_id": "1"})
        self.assertFalse(result["ok"])
        run.assert_not_called()

    def test_connector_failure_is_reported(self):
        done = MagicMock()
        done.returncode = 1
        done.stdout = ""
        done.stderr = "boom"
        with patch("subprocess.run", return_value=done), \
             patch.object(enrich_details, "mark_details") as mark:
            result = enrich_details.enrich(row())
        self.assertFalse(result["ok"])
        mark.assert_not_called()

    def test_success_marks_details(self):
        done = MagicMock()
        done.returncode = 0
        done.stdout = json.dumps({"ok": True, "full_description": "ТЗ",
                                  "attachments": [{"name": "a"}, {"name": "b"}]})
        done.stderr = ""
        with patch("subprocess.run", return_value=done), \
             patch.object(enrich_details, "mark_details") as mark:
            result = enrich_details.enrich(row())
        self.assertTrue(result["ok"])
        self.assertEqual(result["attachments"], 2)
        mark.assert_called_once()


class SweepTests(unittest.TestCase):
    def test_sweep_counts_only_successes(self):
        with patch.object(enrich_details, "pending_orders", return_value=[row(), row()]), \
             patch.object(enrich_details, "enrich",
                          side_effect=[{"ok": True, "attachments": 2},
                                       {"ok": False, "error": "x"}]):
            result = enrich_details.sweep(limit=5)
        self.assertEqual(result["scanned"], 2)
        self.assertEqual(result["enriched"], 1)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["attachments"], 2)


if __name__ == "__main__":
    unittest.main()