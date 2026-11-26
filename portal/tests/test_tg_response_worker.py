import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import bids
import offer_drafts
import response_settings
import tg_bot


CHAT = "-1004478446318"
DRAFT_ID = "a1" * 16


class ResponseWorkerTests(unittest.TestCase):
    def test_response_resume_keyboard_is_owner_command_with_short_callback(self):
        keyboard = tg_bot._кнопки_возврата_в_поиск(DRAFT_ID)
        button = keyboard["inline_keyboard"][0][0]
        self.assertEqual(button["text"], "↩️ Вернуть поиск без повтора")
        self.assertEqual(button["callback_data"], "response_resume:" + DRAFT_ID)
        self.assertLessEqual(len(button["callback_data"].encode("utf-8")), 64)

    def test_test_mode_fills_only_and_keeps_response_mode_for_owner_review(self):
        draft = {"id": DRAFT_ID, "status": "responding", "source": "workzilla",
                 "external_id": "WZ-12345", "market_project_id": 321,
                 "draft_text": "Здравствуйте, подготовлю результат по вашему техническому заданию."}
        prepared = dict(draft, status="test_prepared", last_check_result="test_prepared")
        order = {"id": 321, "source": "workzilla", "external_id": "WZ-12345",
                 "order_number": "WO-321", "status": "ready", "title": "Сайт", "price": 1200}
        completed = SimpleNamespace(returncode=0, stdout=(
            'WORKZILLA_RESPONSE_RESULT:{"status":"test_prepared","submitted":false}'
        ), stderr="")
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(offer_drafts, "get", side_effect=[draft, prepared]),
                patch.object(offer_drafts, "mark_test_prepared", return_value=True) as mark_prepared,
                patch.object(tg_bot, "_заказ_по_pk", return_value=order),
                patch.object(response_settings, "load_settings", return_value={"workzilla": {"mode": "test"}}),
                patch.object(bids, "effective_mode", return_value="test"),
                patch.object(offer_drafts, "record_check", return_value=True) as record_check,
                patch.object(offer_drafts, "claim_marketplace") as claim,
                patch.object(offer_drafts, "record_marketplace_result") as record_result,
                patch.object(offer_drafts, "set_status", return_value=True) as set_status,
                patch.object(tg_bot, "_послать") as send,
                patch.object(tg_bot, "_api", return_value={"ok": True}) as api,
                patch.object(tg_bot, "BID_DRAFT_DIR", Path(directory), create=True),
                patch("shutil.which", return_value="bun.exe"),
                patch("subprocess.run", return_value=completed) as run,
            ):
                tg_bot._работник_отправки_отклика(DRAFT_ID, CHAT, "test")
        argv = run.call_args.args[0]
        self.assertIn("--fill-only", argv)
        self.assertIn("--response-mode=test", argv)
        self.assertIn("--global-mode=test", argv)
        self.assertIn("--owner-approved", argv)
        claim.assert_not_called()
        record_result.assert_not_called()
        mark_prepared.assert_called_once_with(DRAFT_ID)
        set_status.assert_not_called()
        self.assertTrue(any(call.args[1] == "checking" for call in record_check.call_args_list))
        self.assertTrue(any("ничего не отправлено" in str(call.args[1].get("text", "")).lower()
                            for call in api.call_args_list if call.args[0] == "sendMessage"))
    def test_test_mode_preflight_rejection_returns_editable_draft(self):
        draft = {"id": DRAFT_ID, "status": "responding", "source": "workzilla",
                 "external_id": "WZ-12345", "market_project_id": 321,
                 "draft_text": "Здравствуйте, подготовлю результат по вашему техническому заданию."}
        order = {"id": 321, "source": "workzilla", "external_id": "WZ-12345",
                 "order_number": "WO-321", "status": "ready", "title": "Сайт", "price": 1200}
        completed = SimpleNamespace(returncode=0, stdout=(
            'WORKZILLA_RESPONSE_RESULT:{"status":"rejected","submitted":false}'
        ), stderr="")
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(offer_drafts, "get", return_value=draft),
                patch.object(tg_bot, "_заказ_по_pk", return_value=order),
                patch.object(response_settings, "load_settings", return_value={"workzilla": {"mode": "test"}}),
                patch.object(bids, "effective_mode", return_value="test"),
                patch("mll_reply.validate_draft", return_value=True),
                patch.object(offer_drafts, "existing_bid", return_value=False),
                patch.object(offer_drafts, "record_check", return_value=True) as record_check,
                patch.object(offer_drafts, "return_to_draft", return_value=True) as return_to_draft,
                patch.object(offer_drafts, "set_status") as set_status,
                patch.object(tg_bot, "_послать"),
                patch.object(tg_bot, "_api", return_value={"ok": True}),
                patch.object(tg_bot, "BID_DRAFT_DIR", Path(directory), create=True),
                patch("shutil.which", return_value="bun.exe"),
                patch("subprocess.run", return_value=completed),
                patch("cycle.переключить", return_value=True),
            ):
                tg_bot._работник_отправки_отклика(DRAFT_ID, CHAT, "test")
        return_to_draft.assert_called_once_with(DRAFT_ID)
        set_status.assert_not_called()
        self.assertTrue(any(call.args[1] == "rejected" for call in record_check.call_args_list))

    def test_live_worker_submits_only_after_both_gates_and_finalizes_database(self):
        import cycle
        draft = {"id": DRAFT_ID, "status": "responding", "source": "workzilla",
                 "external_id": "WZ-12345", "market_project_id": 321,
                 "draft_text": "Здравствуйте, подготовлю результат по вашему техническому заданию."}
        saved = dict(draft, status="sent", last_check_result="accepted")
        order = {"id": 321, "source": "workzilla", "external_id": "WZ-12345",
                 "order_number": "WO-321", "status": "ready", "title": "Сайт", "price": 1200}
        completed = SimpleNamespace(returncode=0, stdout=(
            'WORKZILLA_RESPONSE_RESULT:{"status":"accepted","submitted":true,"accept":0}'
        ), stderr="")
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(offer_drafts, "get", side_effect=[draft, saved]),
                patch.object(tg_bot, "_заказ_по_pk", return_value=order),
                patch.object(response_settings, "load_settings", return_value={"workzilla": {"mode": "live"}}),
                patch.object(bids, "effective_mode", return_value="live"),
                patch("mll_reply.validate_draft", return_value=True),
                patch.object(offer_drafts, "existing_bid", return_value=False),
                patch.object(offer_drafts, "claim_marketplace", return_value=True) as claim,
                patch.object(offer_drafts, "record_marketplace_result") as record_result,
                patch.object(offer_drafts, "record_check", return_value=True),
                patch.object(offer_drafts, "set_status") as set_status,
                patch.object(cycle, "переключить", return_value=True) as switch,
                patch.object(tg_bot, "_послать"),
                patch.object(tg_bot, "_api", return_value={"ok": True}) as api,
                patch.object(tg_bot, "BID_DRAFT_DIR", Path(directory), create=True),
                patch("shutil.which", return_value="bun.exe"),
                patch("subprocess.run", return_value=completed) as run,
            ):
                tg_bot._работник_отправки_отклика(DRAFT_ID, CHAT, "live")
        argv = run.call_args.args[0]
        self.assertIn("--response-mode=live", argv)
        self.assertIn("--global-mode=live", argv)
        self.assertIn("--owner-approved", argv)
        self.assertNotIn("--принудительно", argv)
        claim.assert_called_once_with(order, draft)
        self.assertEqual(record_result.call_args.args[:3], (order, draft, "sent"))
        set_status.assert_not_called()
        switch.assert_called_once_with("search", "telegram:response_sent:" + DRAFT_ID)
        self.assertFalse(any(call.args[0] == "editMessageReplyMarkup" for call in api.call_args_list))

    def test_live_worker_requires_database_readback_before_success_notification(self):
        import cycle
        draft = {"id": DRAFT_ID, "status": "responding", "source": "workzilla",
                 "external_id": "WZ-12345", "market_project_id": 321,
                 "draft_text": "Здравствуйте, подготовлю результат по вашему техническому заданию."}
        uncertain = dict(draft, status="uncertain", last_check_result="uncertain")
        order = {"id": 321, "source": "workzilla", "external_id": "WZ-12345",
                 "order_number": "WO-321", "status": "ready", "title": "Сайт", "price": 1200}
        completed = SimpleNamespace(returncode=0, stdout=(
            'WORKZILLA_RESPONSE_RESULT:{"status":"accepted","submitted":true,"accept":0}'
        ), stderr="")
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(offer_drafts, "get", side_effect=[draft, draft, draft, uncertain]),
                patch.object(tg_bot, "_заказ_по_pk", return_value=order),
                patch.object(response_settings, "load_settings", return_value={"workzilla": {"mode": "live"}}),
                patch.object(bids, "effective_mode", return_value="live"),
                patch("mll_reply.validate_draft", return_value=True),
                patch.object(offer_drafts, "existing_bid", return_value=False),
                patch.object(offer_drafts, "claim_marketplace", return_value=True),
                patch.object(offer_drafts, "record_marketplace_result") as record_result,
                patch.object(offer_drafts, "record_check", return_value=True),
                patch.object(offer_drafts, "set_status"),
                patch.object(cycle, "переключить") as switch,
                patch.object(tg_bot, "_послать") as send,
                patch.object(tg_bot, "_api", return_value={"ok": True}) as api,
                patch.object(tg_bot, "BID_DRAFT_DIR", Path(directory), create=True),
                patch("shutil.which", return_value="bun.exe"),
                patch("subprocess.run", return_value=completed),
            ):
                tg_bot._работник_отправки_отклика(DRAFT_ID, CHAT, "live")
        self.assertEqual(record_result.call_args_list[0].args[2], "sent")
        self.assertEqual(record_result.call_args_list[-1].args[2], "uncertain")
        switch.assert_not_called()
        self.assertFalse(any("подтвердил отклик" in call.args[1].lower() for call in send.call_args_list))
        self.assertTrue(any("неопределённый результат workzilla сохранён" in str(call.args[1].get("text", "")).lower()
                            for call in api.call_args_list if call.args[0] == "sendMessage"))

    def test_live_worker_failed_result_stays_failed_if_search_switch_raises(self):
        import cycle
        draft = {"id": DRAFT_ID, "status": "responding", "source": "workzilla",
                 "external_id": "WZ-12345", "market_project_id": 321,
                 "draft_text": "Здравствуйте, подготовлю результат по вашему техническому заданию."}
        saved = dict(draft, status="send_failed", last_check_result="rejected")
        order = {"id": 321, "source": "workzilla", "external_id": "WZ-12345",
                 "order_number": "WO-321", "status": "ready", "title": "Сайт", "price": 1200}
        completed = SimpleNamespace(returncode=0, stdout=(
            'WORKZILLA_RESPONSE_RESULT:{"status":"rejected","submitted":false,"accept":12}'
        ), stderr="")
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(offer_drafts, "get", side_effect=[draft, saved]),
                patch.object(tg_bot, "_заказ_по_pk", return_value=order),
                patch.object(response_settings, "load_settings", return_value={"workzilla": {"mode": "live"}}),
                patch.object(bids, "effective_mode", return_value="live"),
                patch("mll_reply.validate_draft", return_value=True),
                patch.object(offer_drafts, "existing_bid", return_value=False),
                patch.object(offer_drafts, "claim_marketplace", return_value=True),
                patch.object(offer_drafts, "record_marketplace_result") as record_result,
                patch.object(offer_drafts, "record_check", return_value=True),
                patch.object(offer_drafts, "set_status") as set_status,
                patch.object(cycle, "переключить", side_effect=RuntimeError("switch failed")),
                patch.object(tg_bot, "_послать") as send,
                patch.object(tg_bot, "_api", return_value={"ok": True}) as api,
                patch.object(tg_bot, "BID_DRAFT_DIR", Path(directory), create=True),
                patch("shutil.which", return_value="bun.exe"),
                patch("subprocess.run", return_value=completed),
            ):
                tg_bot._работник_отправки_отклика(DRAFT_ID, CHAT, "live")
        self.assertEqual(record_result.call_count, 1)
        self.assertEqual(record_result.call_args.args[2], "failed")
        set_status.assert_not_called()
        self.assertTrue(any("не подтвердил отправку" in call.args[1].lower() for call in send.call_args_list))
        self.assertFalse(any("не удалось достоверно определить" in str(call.args[1].get("text", "")).lower()
                             for call in api.call_args_list if call.args[0] == "sendMessage"))

    def test_live_worker_mode_switch_error_does_not_overwrite_saved_success(self):
        import cycle
        draft = {"id": DRAFT_ID, "status": "responding", "source": "workzilla",
                 "external_id": "WZ-12345", "market_project_id": 321,
                 "draft_text": "Здравствуйте, подготовлю результат по вашему техническому заданию."}
        saved = dict(draft, status="sent", last_check_result="accepted")
        order = {"id": 321, "source": "workzilla", "external_id": "WZ-12345",
                 "order_number": "WO-321", "status": "ready", "title": "Сайт", "price": 1200}
        completed = SimpleNamespace(returncode=0, stdout=(
            'WORKZILLA_RESPONSE_RESULT:{"status":"accepted","submitted":true,"accept":0}'
        ), stderr="")
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(offer_drafts, "get", side_effect=[draft, saved]),
                patch.object(tg_bot, "_заказ_по_pk", return_value=order),
                patch.object(response_settings, "load_settings", return_value={"workzilla": {"mode": "live"}}),
                patch.object(bids, "effective_mode", return_value="live"),
                patch("mll_reply.validate_draft", return_value=True),
                patch.object(offer_drafts, "existing_bid", return_value=False),
                patch.object(offer_drafts, "claim_marketplace", return_value=True),
                patch.object(offer_drafts, "record_marketplace_result") as record_result,
                patch.object(offer_drafts, "record_check", return_value=True),
                patch.object(offer_drafts, "set_status") as set_status,
                patch.object(cycle, "переключить", side_effect=RuntimeError("switch failed")),
                patch.object(tg_bot, "_послать"),
                patch.object(tg_bot, "_api", return_value={"ok": True}),
                patch.object(tg_bot, "BID_DRAFT_DIR", Path(directory), create=True),
                patch("shutil.which", return_value="bun.exe"),
                patch("subprocess.run", return_value=completed),
            ):
                tg_bot._работник_отправки_отклика(DRAFT_ID, CHAT, "live")
        self.assertEqual(record_result.call_count, 1)
        self.assertEqual(record_result.call_args.args[:3], (order, draft, "sent"))
        set_status.assert_not_called()

    def test_live_worker_uncertain_result_is_not_retried_or_returned_to_search(self):
        import cycle
        draft = {"id": DRAFT_ID, "status": "responding", "source": "workzilla",
                 "external_id": "WZ-12345", "market_project_id": 321,
                 "draft_text": "Здравствуйте, подготовлю результат по вашему техническому заданию."}
        saved = dict(draft, status="uncertain", last_check_result="uncertain")
        order = {"id": 321, "source": "workzilla", "external_id": "WZ-12345",
                 "order_number": "WO-321", "status": "ready", "title": "Сайт", "price": 1200}
        completed = SimpleNamespace(returncode=0, stdout=(
            'WORKZILLA_RESPONSE_RESULT:{"status":"uncertain","submitted":true,"accept":null}'
        ), stderr="")
        with tempfile.TemporaryDirectory() as directory:
            with (
                patch.object(offer_drafts, "get", side_effect=[draft, saved]),
                patch.object(tg_bot, "_заказ_по_pk", return_value=order),
                patch.object(response_settings, "load_settings", return_value={"workzilla": {"mode": "live"}}),
                patch.object(bids, "effective_mode", return_value="live"),
                patch("mll_reply.validate_draft", return_value=True),
                patch.object(offer_drafts, "existing_bid", return_value=False),
                patch.object(offer_drafts, "claim_marketplace", return_value=True),
                patch.object(offer_drafts, "record_marketplace_result") as record_result,
                patch.object(offer_drafts, "record_check", return_value=True),
                patch.object(offer_drafts, "set_status") as set_status,
                patch.object(cycle, "переключить") as switch,
                patch.object(tg_bot, "_послать"),
                patch.object(tg_bot, "_api", return_value={"ok": True}),
                patch.object(tg_bot, "BID_DRAFT_DIR", Path(directory), create=True),
                patch("shutil.which", return_value="bun.exe"),
                patch("subprocess.run", return_value=completed),
            ):
                tg_bot._работник_отправки_отклика(DRAFT_ID, CHAT, "live")
        self.assertEqual(record_result.call_args.args[:3], (order, draft, "uncertain"))
        set_status.assert_not_called()
        switch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
