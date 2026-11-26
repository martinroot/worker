"""TDD: ready-карточка получает отклик от отдельной модели, а не из batch."""
import unittest
from unittest.mock import patch

import mll2


def _row():
    return {
        'id': 1, 'source': 'workzilla', 'external_id': 'WZ-1',
        'title': 'Рекламный ролик', 'description': 'Видео с моделью и голосом',
        'price': 500, 'order_number': '', 'analysis_json': '{}',
    }


class TestReadyReplySeparation(unittest.TestCase):
    def test_batch_prompt_no_longer_asks_for_reply_draft(self):
        prompt = mll2.build_score_prompt([{
            'external_id': 'WZ-1', 'source': 'workzilla',
            'title': 'Ролик', 'description': 'Видео'}], 40)
        self.assertNotIn('reply_draft', prompt)

    def test_prepare_pass2_does_not_take_reply_from_batch(self):
        item = {
            'id': 'WZ-1', 'score': 80, 'verdict': 'ready', 'risks': [],
            'time': '1 ч', 'plan': [], 'questions': [], 'cost': None,
            'customer_risk_score': 5, 'customer_risk_confidence': 'low',
            'customer_risk_reasons': [],
        }
        out = mll2.prepare_pass2_item(item, 'WZ-1', 40, 'batch-model')
        self.assertNotIn('reply_draft', out)


if __name__ == '__main__':
    unittest.main()
