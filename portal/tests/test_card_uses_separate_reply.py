"""TDD: отдельный вызов отклика — источник текста в ТГ-карточке."""
import unittest
from unittest.mock import patch

import tg_notify


class TestCardUsesSeparateReply(unittest.TestCase):
    def test_separate_reply_wins_over_stale_draft(self):
        row = {'id': 1, 'source': 'workzilla', 'external_id': 'WZ-1',
               'title': 'Логотип', 'description': 'Логотип для кофейни'}
        pass2 = {
            'reply_draft': 'НОВЫЙ отдельный вызов',
            'reply_model': 'openai/gpt-6-luna',
            'reply_from_separate_call': True,
        }
        captured = {}

        def fake_text(card, p2):
            captured['reply'] = p2.get('reply_draft')
            return '<b>карточка</b>'

        class FakeDraft:
            status = 'draft'
            id = 'd1'

        with patch.object(tg_notify, 'текст_заказа', fake_text), \
             patch.object(tg_notify, 'клавиатура_отклика', return_value=None), \
             patch.object(tg_notify, '_конфиг', return_value=('token', 'chat')), \
             patch.object(tg_notify, '_api', return_value={'ok': True, 'result': {'message_id': 1}}), \
             patch.object(tg_notify, 'послать_вложения', return_value=None), \
             patch('offer_drafts.ensure_from_pass2', return_value={
                 'draft_text': 'СТАРЫЙ черновик', 'status': 'draft', 'id': 'd1'}):
            tg_notify.послать_ready(row, pass2)

        self.assertEqual(captured['reply'], 'НОВЫЙ отдельный вызов')


if __name__ == '__main__':
    unittest.main()
