"""Вложения заказа для Telegram: и из raw_json, и из этапа 2 (analysis_json)."""
import json
import unittest
import unittest.mock as mock

import tg_notify


ROW_RAW = {"external_id": "22540696",
           "raw_json": json.dumps({"attachments": [
               {"name": "old.jpg", "path": "C:/f/old.jpg", "url": "https://x/old.jpg"}]}),
           "analysis_json": "{}"}

ROW_DETAILS = {"external_id": "22540881",
               "raw_json": "{}",
               "analysis_json": json.dumps({"pass2": {"score": 70}, "details": {
                   "fetched_at": "x", "full_description": "ТЗ", "closed": False,
                   "attachments": [
                       {"name": "a.jpg", "path": "C:/f/a.jpg", "url": "https://x/a.jpg",
                        "mime_type": "image/jpeg", "size": 10},
                       {"name": "b.jpg", "path": "", "url": "https://x/b.jpg"},
                   ]}})}

ROW_BOTH = {"external_id": "22540999",
            "raw_json": json.dumps({"attachments": [
                {"name": "a.jpg", "path": "C:/f/a.jpg", "url": "https://x/a.jpg"}]}),
            "analysis_json": json.dumps({"details": {
                "attachments": [{"name": "a.jpg", "path": "C:/f/a.jpg", "url": "https://x/a.jpg"}]}})}


class AttachmentsSourceTests(unittest.TestCase):
    def test_reads_raw_json_when_that_is_all_there_is(self):
        items = tg_notify._вложения(ROW_RAW)
        self.assertEqual([i["name"] for i in items], ["old.jpg"])

    def test_reads_stage2_details_when_raw_is_empty(self):
        """17.11: файлы этапа 2 лежат в analysis_json.details — их не читали."""
        items = tg_notify._вложения(ROW_DETAILS)
        self.assertEqual([i["name"] for i in items], ["a.jpg", "b.jpg"])

    def test_merges_both_sources_without_duplicates(self):
        items = tg_notify._вложения(ROW_BOTH)
        self.assertEqual(len(items), 1)

    def test_broken_json_is_not_fatal(self):
        row = {"raw_json": "{not json", "analysis_json": "also broken"}
        self.assertEqual(tg_notify._вложения(row), [])

    def test_dict_raw_json_is_accepted(self):
        row = {"raw_json": {"attachments": [{"name": "x", "path": "p"}]},
               "analysis_json": {"details": {"attachments": []}}}
        self.assertEqual([i["name"] for i in tg_notify._вложения(row)], ["x"])


class SendGateTests(unittest.TestCase):
    def test_sends_local_files_and_reports_links(self):
        row = {"raw_json": json.dumps({"attachments": [
            {"name": "a.jpg", "path": __file__, "url": "https://x/a"},
            {"name": "b.jpg", "path": "", "url": "https://x/b"}]}),
            "analysis_json": "{}"}
        with mock.patch("attach_send.послать_вложения",
                        return_value={"sent": 1, "failed": 0, "total": 1}) as send, \
             mock.patch.object(tg_notify, "_api", return_value={"ok": True}):
            result = tg_notify.послать_вложения(row, чат="1", токен="t")
        send.assert_called_once()
        self.assertEqual(result["sent"], 1)
        self.assertEqual(result["url_only"], 1)


if __name__ == "__main__":
    unittest.main()