"""Кнопка «Откликнуться» → закрытый биржей заказ: снять с откликов, не долбить."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import bids
import offer_drafts
import response_settings
import tg_bot

CHAT = "-1004434028499"
DRAFT_ID = "d4" * 16
ORDER = {"id": 50597, "source": "workzilla", "external_id": "WZ-22536853",
         "order_number": "WO-99e0e137", "status": "ready", "price": 1500,
         "title": "Создание 3D-модели мыши"}


def _draft(status="responding"):
    return {"id": DRAFT_ID, "status": status, "source": "workzilla",
            "external_id": "WZ-22536853", "market_project_id": 50597,
            "draft_text": "Здравствуйте, готов выполнить."}


class UnavailableOrderTests(unittest.TestCase):
    def _run(self, state, mode="test"):
        completed = SimpleNamespace(returncode=0, stdout=(
            'WORKZILLA_RESPONSE_RESULT:{"status":"%s","submitted":false}' % state
        ), stderr="")
        draft = _draft()
        saved = dict(draft, status="cancelled", last_check_result="closed")
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(offer_drafts, "get", side_effect=[draft, saved]), \
             patch.object(tg_bot, "_заказ_по_pk", return_value=ORDER), \
             patch.object(response_settings, "load_settings", return_value={"workzilla": {"mode": mode}}), \
             patch.object(bids, "BID_MODE", mode), \
             patch("mll_reply.validate_draft", return_value=True), \
             patch.object(offer_drafts, "existing_bid", return_value=False), \
             patch.object(offer_drafts, "record_check", return_value=True), \
             patch.object(offer_drafts, "mark_unavailable", return_value=True) as mark, \
             patch.object(offer_drafts, "set_status", return_value=True) as set_status, \
             patch.object(offer_drafts, "return_to_draft", return_value=True) as back, \
             patch.object(tg_bot, "_послать") as send, \
             patch.object(tg_bot, "_api", return_value={"ok": True}), \
             patch.object(tg_bot, "BID_DRAFT_DIR", Path(directory), create=True), \
             patch("shutil.which", return_value="bun.exe"), \
             patch("subprocess.run", return_value=completed):
            tg_bot._работник_отправки_отклика(DRAFT_ID, CHAT, mode)
        return mark, set_status, back, send

    def test_unavailable_order_leaves_the_funnel_and_never_returns_to_draft(self):
        mark, set_status, back, send = self._run("closed")
        mark.assert_called_once()
        self.assertEqual(mark.call_args.args[0]["id"], 50597)
        set_status.assert_called_once_with(DRAFT_ID, "cancelled", "order unavailable on marketplace")
        back.assert_not_called()
        self.assertTrue(any("закрыт на бирже" in str(c.args[1]).lower() for c in send.call_args_list))

    def test_real_rejection_keeps_draft_editable(self):
        """Отказ по другой причине (не «недоступно») — черновик остаётся."""
        mark, set_status, back, send = self._run("rejected")
        mark.assert_not_called()
        back.assert_called_once_with(DRAFT_ID)


if __name__ == "__main__":
    unittest.main()