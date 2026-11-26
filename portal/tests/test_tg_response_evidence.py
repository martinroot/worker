"""После отклика: скриншот нужного отклика + ссылка на переписку."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import offer_drafts
import tg_bot

CHAT = "-1004434028499"
DRAFT_ID = "f6" * 16
ORDER = {"id": 50597, "source": "workzilla", "external_id": "WZ-22536853",
         "order_number": "WO-99e0e137", "status": "ready", "price": 1500,
         "title": "Создание 3D-модели мыши"}
DRAFT = {"id": DRAFT_ID, "status": "responding", "source": "workzilla",
         "external_id": "WZ-22536853", "market_project_id": 50597,
         "draft_text": "Здравствуйте, готов выполнить."}


class ResponseEvidenceTests(unittest.TestCase):
    def _run(self, state="accepted", mode="live"):
        import bids
        import response_settings
        completed = SimpleNamespace(returncode=0, stdout=(
            "WORKZILLA_RESPONSE_RESULT:" + json.dumps({
                "status": state, "submitted": True,
                "accept": 0 if state == "accepted" else 7})
        ), stderr="")
        saved = dict(DRAFT, status="sent" if state == "accepted" else "send_failed",
                     last_check_result="accepted" if state == "accepted" else "rejected")
        with tempfile.TemporaryDirectory() as directory:
            shot = Path(directory) / ("bid-%s.png" % "".join(
                ch for ch in "WZ-22536853" if ch.isdigit()))
            shot.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 64)
            with patch.object(offer_drafts, "get", side_effect=[DRAFT, saved]), \
                 patch.object(tg_bot, "_заказ_по_pk", return_value=ORDER), \
                 patch.object(response_settings, "load_settings", return_value={"workzilla": {"mode": mode}}), \
                 patch.object(bids, "effective_mode", return_value=mode), \
                 patch("mll_reply.validate_draft", return_value=True), \
                 patch.object(offer_drafts, "existing_bid", return_value=False), \
                 patch.object(offer_drafts, "claim_marketplace", return_value=True), \
                 patch.object(offer_drafts, "record_marketplace_result"), \
                 patch.object(offer_drafts, "record_check", return_value=True), \
                 patch.object(offer_drafts, "save_response_thread", return_value=True) as save_thread, \
                 patch.object(tg_bot, "_послать"), \
                 patch.object(tg_bot, "_api", return_value={"ok": True}) as api, \
                 patch.object(tg_bot, "BID_SCREENSHOT_DIR", Path(directory)), \
                 patch.object(tg_bot, "BID_DRAFT_DIR", Path(directory), create=True), \
                 patch.object(tg_bot.time, "sleep"), \
                 patch("shutil.which", return_value="bun.exe"), \
                 patch("subprocess.run", return_value=completed):
                tg_bot._работник_отправки_отклика(DRAFT_ID, CHAT, mode)
            return api, save_thread

    def test_accepted_response_sends_screenshot_and_thread_link(self):
        api, save_thread = self._run("accepted", "live")
        methods = [c.args[0] for c in api.call_args_list]
        self.assertIn("sendPhoto", methods, "скриншот отклика не отправлен")
        save_thread.assert_called_once()
        self.assertIn("/freelancer/22536853", str(save_thread.call_args.args[2]))
        texts = [str(c.args[1].get("text", "")) for c in api.call_args_list]
        self.assertTrue(any("/freelancer/22536853" in t for t in texts),
                        "ссылка на переписку не отправлена в чат")

    def test_rejected_response_sends_no_success_screenshot(self):
        api, _ = self._run("rejected", "live")
        self.assertNotIn("sendPhoto", [c.args[0] for c in api.call_args_list])


if __name__ == "__main__":
    unittest.main()