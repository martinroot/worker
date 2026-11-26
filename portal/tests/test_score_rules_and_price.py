"""TDD: правила оценки, блок примеров, оценка стоимости; reply изучает материал."""
import unittest

import mll2
import score_prompt
import reply_prompt


class TestScorePromptRules(unittest.TestCase):
    def test_score_prompt_has_good_bad_rules(self):
        p = score_prompt.SCORE_PROMPT.lower()
        self.assertIn('хорошо', p)
        self.assertIn('плохо', p)

    def test_score_prompt_has_examples_block(self):
        p = score_prompt.SCORE_PROMPT
        self.assertIn('ПРИМЕРЫ', p.upper())
        self.assertIn('редактируй', p.lower())

    def test_price_adequacy_score(self):
        p = score_prompt.SCORE_PROMPT.lower()
        self.assertIn('адекватност', p)
        self.assertIn('price_score', p)
        self.assertIn('уточничная цена', p)


class TestPriceScorePersisted(unittest.TestCase):
    def test_prepare_pass2_persists_price_score(self):
        item = {
            'id': 'WZ-1', 'score': 75, 'verdict': 'ready', 'risks': [],
            'time': '', 'plan': [], 'questions': [], 'cost': None,
            'customer_risk_score': 5, 'customer_risk_confidence': 'low',
            'customer_risk_reasons': [], 'agentic': 90,
            'price_score': 80, 'price_comment': 'цена ниже рынка',
        }
        out = mll2.prepare_pass2_item(item, 'WZ-1', 40, 'openai/gpt-6-luna')
        self.assertEqual(out.get('price_score'), 80)
        self.assertEqual(out.get('price_comment'), 'цена ниже рынка')


class TestReplyStudiesMaterial(unittest.TestCase):
    def test_reply_prompt_requires_full_material_read(self):
        p = reply_prompt.REPLY_PROMPT.lower()
        self.assertIn('изучи', p)
        self.assertIn('весь материал', p)
