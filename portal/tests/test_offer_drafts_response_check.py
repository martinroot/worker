import unittest
from unittest.mock import patch

import offer_drafts


class FakeCursor:
    def __init__(self, row=None):
        self.row = row
        self.calls = []
        self.rowcount = 1

    def execute(self, sql, params=None):
        self.calls.append((" ".join(sql.split()), params))

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, row=None):
        self.fake_cursor = FakeCursor(row)
        self.closed = False
        self.begins = 0
        self.commits = 0
        self.rollbacks = 0

    def begin(self):
        self.begins += 1

    def cursor(self):
        return self.fake_cursor

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


class OfferDraftResponseCheckTests(unittest.TestCase):
    def test_record_check_updates_timestamp_result_and_note_without_changing_text(self):
        conn = FakeConnection()
        with patch.object(offer_drafts, "init_db"), patch.object(offer_drafts, "_connect", return_value=conn):
            self.assertTrue(offer_drafts.record_check("a" * 32, "available", "listing_open"))
        sql, params = conn.fake_cursor.calls[0]
        self.assertIn("last_checked_at=NOW()", sql)
        self.assertIn("last_check_result=%s", sql)
        self.assertIn("last_check_note=%s", sql)
        self.assertNotIn("draft_text", sql)  # A check must never overwrite the saved response text.
        self.assertEqual(params, ("available", "listing_open", "a" * 32))
        self.assertTrue(conn.closed)

    def test_ensure_from_pass2_persists_saved_reply_without_regenerating(self):
        import json
        order = {"id": 321, "source": "workzilla", "external_id": "WZ-12345",
                 "analysis_json": json.dumps({"pass2": {"reply_draft": "Добрый день! Готов выполнить заказ по вашему ТЗ.",
                                                          "model": "openai/gpt-6-luna"}})}
        row = {"id": "b" * 32, "status": "generating", "draft_text": None}
        saved = dict(row, status="draft", draft_text="Добрый день! Готов выполнить заказ по вашему ТЗ.")
        with patch.object(offer_drafts, "latest_for_order", return_value=None), \
             patch.object(offer_drafts, "reserve", return_value=(row, True)) as reserve, \
             patch.object(offer_drafts, "finish_generation", return_value=True) as finish, \
             patch.object(offer_drafts, "get", return_value=saved):
            result = offer_drafts.ensure_from_pass2(order)
        self.assertEqual(result, saved)
        reserve.assert_called_once_with(order)
        self.assertEqual(finish.call_args.args[1]["text"], saved["draft_text"])

    def test_ensure_from_pass2_never_overwrites_existing_user_edit(self):
        import json
        edited = {"id": "c" * 32, "status": "draft", "draft_text": "Исправленный владельцем текст."}
        order = {"id": 321, "source": "workzilla", "external_id": "WZ-12345",
                 "analysis_json": json.dumps({"pass2": {"reply_draft": "Исходный текст модели."}})}
        with patch.object(offer_drafts, "latest_for_order", return_value=edited), \
             patch.object(offer_drafts, "reserve") as reserve, \
             patch.object(offer_drafts, "finish_generation") as finish:
            result = offer_drafts.ensure_from_pass2(order)
        self.assertEqual(result, edited)
        reserve.assert_not_called()
        finish.assert_not_called()

    def test_ensure_from_pass2_does_not_create_empty_draft(self):
        order = {"id": 321, "source": "workzilla", "external_id": "WZ-12345", "analysis_json": "{}"}
        with patch.object(offer_drafts, "latest_for_order", return_value=None), \
             patch.object(offer_drafts, "reserve") as reserve:
            self.assertIsNone(offer_drafts.ensure_from_pass2(order))
        reserve.assert_not_called()

    def test_begin_response_claims_one_draft_from_draft_or_test_prepared(self):
        conn = FakeConnection()
        with patch.object(offer_drafts, "init_db"), patch.object(offer_drafts, "_connect", return_value=conn):
            self.assertTrue(offer_drafts.begin_response("a" * 32))
        sql, params = conn.fake_cursor.calls[0]
        self.assertIn("status='responding'", sql)
        self.assertIn("approved_at=NOW()", sql)
        self.assertIn("status IN ('draft','test_prepared')", sql)
        self.assertEqual(params, ("a" * 32,))

    def test_invalid_begin_response_id_is_rejected_without_database_access(self):
        with patch.object(offer_drafts, "_connect") as connect:
            with self.assertRaises(ValueError):
                offer_drafts.begin_response("not-an-id")
        connect.assert_not_called()

    def test_marketplace_success_finalizes_reply_and_linked_order_in_one_transaction(self):
        conn = FakeConnection()
        order = {"id": 321, "source": "workzilla", "external_id": "WZ-12345", "order_number": "WO-321"}
        draft = {"id": "d" * 32, "draft_text": "Исправленный и отправленный текст отклика."}
        with patch.object(offer_drafts, "_connect", return_value=conn):
            offer_drafts.record_marketplace_result(order, draft, "sent", "accept_result=0")
        sql = [call[0] for call in conn.fake_cursor.calls]
        self.assertEqual(conn.begins, 1)
        self.assertEqual(conn.commits, 1)
        self.assertEqual(conn.rollbacks, 0)
        self.assertTrue(any("UPDATE market_bid_drafts SET status=%s" in statement
                            and "last_checked_at=NOW()" in statement for statement in sql))
        self.assertIn("sent", [params[0] for _, params in conn.fake_cursor.calls if params])
        self.assertTrue(any("reply_text=%s" in statement and "replied_at=NOW()" in statement
                            for statement in sql))
        self.assertTrue(any("UPDATE orders SET status='dispatched'" in statement for statement in sql))
        self.assertIn("Исправленный и отправленный текст отклика.",
                      [value for _, params in conn.fake_cursor.calls for value in (params or ())])

    def test_non_success_result_does_not_mark_project_or_order_dispatched(self):
        conn = FakeConnection()
        order = {"id": 321, "source": "workzilla", "external_id": "WZ-12345", "order_number": "WO-321"}
        draft = {"id": "d" * 32, "draft_text": "Текст отклика."}
        with patch.object(offer_drafts, "_connect", return_value=conn):
            offer_drafts.record_marketplace_result(order, draft, "uncertain", "accept timeout")
        sql = [call[0] for call in conn.fake_cursor.calls]
        self.assertFalse(any("UPDATE orders SET status='dispatched'" in statement for statement in sql))
        self.assertFalse(any("UPDATE market_projects SET status='dispatched'" in statement for statement in sql))
        self.assertEqual(conn.commits, 1)

    def test_mark_test_prepared_updates_status_and_last_check_atomically(self):
        conn = FakeConnection()
        with patch.object(offer_drafts, "init_db"), patch.object(offer_drafts, "_connect", return_value=conn):
            self.assertTrue(offer_drafts.mark_test_prepared("a" * 32))
        sql, params = conn.fake_cursor.calls[0]
        self.assertIn("status='test_prepared'", sql)
        self.assertIn("last_checked_at=NOW()", sql)
        self.assertIn("last_check_result='test_prepared'", sql)
        self.assertIn("active_key=NULL", sql)
        self.assertIn("status='responding'", sql)
        self.assertEqual(params, ("workzilla_form_filled_no_submit", "a" * 32))

    def test_record_check_accepts_unknown_for_fail_closed_mode_transition(self):
        conn = FakeConnection()
        with patch.object(offer_drafts, "init_db"), patch.object(offer_drafts, "_connect", return_value=conn):
            self.assertTrue(offer_drafts.record_check("a" * 32, "unknown", "mode_switch_failed"))
        self.assertEqual(conn.fake_cursor.calls[0][1], ("unknown", "mode_switch_failed", "a" * 32))

    def test_invalid_result_is_rejected_before_database_access(self):
        with patch.object(offer_drafts, "_connect") as connect:
            with self.assertRaises(ValueError):
                offer_drafts.record_check("a" * 32, "sent", "")
        connect.assert_not_called()

    def test_latest_check_returns_public_status_fields_only(self):
        row = {"last_checked_at": "2026-11-17 17:00:00", "last_check_result": "available",
               "last_check_note": "listing_open", "external_id": "WZ-123", "draft_text": "do not return"}
        conn = FakeConnection(row)
        with patch.object(offer_drafts, "init_db"), patch.object(offer_drafts, "_connect", return_value=conn):
            result = offer_drafts.latest_response_check("workzilla")
        self.assertEqual(result, {"last_checked_at": "2026-11-17 17:00:00",
                                  "last_check_result": "available", "last_check_note": "listing_open"})


if __name__ == "__main__":
    unittest.main()
