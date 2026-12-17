# -*- coding: utf-8 -*-
"""Reply-generation model must be hy4-flash, owner-approved switch."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mll_reply
import reply_prompt


class ReplyModelSwitchTest(unittest.TestCase):
    def test_default_model_is_hy4(self):
        self.assertEqual(reply_prompt.REPLY_MODEL_DEFAULT, "tencent/hy4-flash")

    def test_live_settings_use_hy4(self):
        self.assertEqual(mll_reply.settings()["model"], "tencent/hy4-flash")

    def test_save_model_persists(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "mll_settings.json"
            path.write_text(json.dumps({"bid_reply": {"prompt": "x"}}), encoding="utf-8")
            with patch.object(mll_reply, "SETTINGS_FILE", path):
                result = mll_reply.save_model("tencent/hy4-flash")
                self.assertEqual(result, "tencent/hy4-flash")
                self.assertEqual(mll_reply.settings()["model"], "tencent/hy4-flash")

    def test_save_model_rejects_bad_id(self):
        with self.assertRaises(ValueError):
            mll_reply.save_model("not-a-model")

    def test_prompt_allows_honest_reviews(self):
        self.assertIn("честный отзыв", reply_prompt.REPLY_PROMPT.lower())

    def test_review_replies_are_short(self):
        self.assertIn("задачу понял. сделаю", reply_prompt.REPLY_PROMPT.lower())
        self.assertIn("никаких пояснений, стеков, портфолио", reply_prompt.REPLY_PROMPT.lower())

    def test_reply_body_disables_reasoning_for_hy4(self):
        captured = {}

        def fake_api(body):
            captured.update(body)
            return {"choices": [{"message": {"content": "Понял задачу. Сделаю."}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5}}

        with patch.object(mll_reply, "_api_call", side_effect=fake_api):
            result = mll_reply.generate_reply_with(
                "Нужны отзывы", model="tencent/hy4-flash", prompt="Коротко")
        self.assertEqual(result["reply"], "Понял задачу. Сделаю.")
        self.assertEqual(captured["reasoning"], {"enabled": False})


if __name__ == "__main__":
    unittest.main()
