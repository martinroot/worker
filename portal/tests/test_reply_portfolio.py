"""TDD: gpt-6-luna для оценки + короткий отклик с портфолио-фразой."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mll2
import mll_reply


class TestReplyAndModel(unittest.TestCase):
    def test_01_model_is_luna(self):
        with patch.object(mll2, 'SET', Path('mll_settings.json')):
            pass  # реальный файл проверяем ниже
        d = json.loads(Path('mll_settings.json').read_text(encoding='utf-8'))
        self.assertEqual(d['mll2']['model'], 'openai/gpt-6-luna')

    def test_02_prompt_first_phrase_is_portfolio(self):
        p = mll_reply.DEFAULT_PROMPT
        low = p.lower()
        self.assertIn('структура', low)
        self.assertIn('портфолио', low)
        self.assertIn('пересказывай', low)

    def test_03_prompt_forces_short(self):
        p = mll_reply.DEFAULT_PROMPT
        low = p.lower()
        self.assertIn('короткий отклик', low)
        self.assertIn('не пересказывай', low)

    def test_04_saved_copy_matches_default(self):
        d = json.loads(Path('mll_settings.json').read_text(encoding='utf-8'))
        saved = (d.get('bid_reply') or {}).get('prompt', '')
        self.assertEqual(saved.strip(), mll_reply.DEFAULT_PROMPT.strip())


if __name__ == '__main__':
    unittest.main()
