"""TDD: кривые поля pass2 санируются, а не роняют пакет."""
import unittest

import mll2


def _item(**kw):
    base = {
        'id': 'WZ-1', 'score': 75, 'verdict': 'ready', 'risks': [],
        'time': '', 'plan': [], 'questions': [], 'cost': None,
        'customer_risk_score': 5, 'customer_risk_confidence': 'low',
        'customer_risk_reasons': [], 'agentic': 90,
    }
    base.update(kw)
    return base


class TestPass2Sanitizer(unittest.TestCase):
    def test_quote_string_parsed(self):
        out = mll2.prepare_pass2_item(_item(quote_range_rub='500-1200'), 'WZ-1', 40, 'm')
        self.assertEqual(out['quote_range_rub'], {'min': 500, 'max': 1200})

    def test_quote_garbage_becomes_null(self):
        out = mll2.prepare_pass2_item(_item(quote_range_rub='договорная'), 'WZ-1', 40, 'm')
        self.assertIsNone(out['quote_range_rub'])

    def test_price_score_clamped(self):
        out = mll2.prepare_pass2_item(_item(price_score=250), 'WZ-1', 40, 'm')
        self.assertEqual(out['price_score'], 100)
        out = mll2.prepare_pass2_item(_item(price_score='abc'), 'WZ-1', 40, 'm')
        self.assertIsNone(out['price_score'])


if __name__ == '__main__':
    unittest.main()
