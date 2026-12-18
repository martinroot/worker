# -*- coding: utf-8 -*-
"""Mode switch must survive a post-publish Unicode console error."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cycle


class CycleSwitchEncodingTest(unittest.TestCase):
    def test_published_mode_is_success_even_with_bad_stdout_encoding(self):
        with tempfile.TemporaryDirectory() as td:
            mode = Path(td) / "mode.json"
            mode.write_text('{"режим": "search", "фокус": ""}', encoding="utf-8")
            result = type("R", (), {
                "returncode": 1,
                "stdout": "",
                "stderr": "UnicodeEncodeError: 'charmap' codec can't encode characters",
            })()
            with patch.object(cycle, "MODE", mode):
                with patch.object(cycle, "режим_и_фокус", side_effect=[
                    ("search", ""), ("respond", "22697027"), ("respond", "22697027")]):
                    with patch("subprocess.run", return_value=result) as run:
                        ok = cycle.переключить("respond", "test", focus="22697027")
            self.assertTrue(ok)
            env = run.call_args.kwargs.get("env") or {}
            self.assertEqual(env.get("PYTHONIOENCODING"), "utf-8")


if __name__ == "__main__":
    unittest.main()
