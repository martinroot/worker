"""TDD: единый интерфейс заказов и оформления для 4 бирж."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import marketplace_adapter as ma


class TestMarketplaceAdapter(unittest.TestCase):
    def test_01_active_markets_follow_settings(self):
        # Владелец пока оставил только Workzilla; адаптер обязан читать настройки,
        # а не хардкодить список. Duration теста — контракт «настройки = истина».
        import json
        d = json.loads(Path(__file__).parent.parent.joinpath('mll_settings.json').read_text(encoding='utf-8'))
        expected = {k for k, v in (d.get('биржи') or {}).items() if v}
        self.assertEqual(set(ma.active_markets()), expected)
        self.assertIn('workzilla', ma.active_markets())

    def test_02_uniform_card_fields(self):
        for src in ('workzilla', 'kwork', 'fl', 'freelance_ru'):
            with self.subTest(src=src):
                card = ma.unify({
                    'source': src, 'external_id': '12345', 'title': 'Тест',
                    'description': 'ТЗ', 'price': 1000,
                })
                self.assertEqual(card['market'], src)
                self.assertEqual(card['market_name'], ma.marketplace_name(src))
                self.assertEqual(card['external_id'], '12345')
                self.assertEqual(card['id_for_button'], '12345')
                self.assertTrue(card['url'])
                self.assertTrue(card['apply_url'])

    def test_03_callbacks_fit_64_bytes(self):
        for src in ('workzilla', 'kwork', 'fl', 'freelance_ru'):
            with self.subTest(src=src):
                kb = ma.notification_keyboard({
                    'id': 42, 'source': src, 'external_id': '12345',
                    'title': 'Тест',
                })
                for row in kb['inline_keyboard']:
                    for b in row:
                        self.assertLessEqual(len(b['callback_data'].encode('utf-8')), 64,
                                             b['callback_data'])

    def test_04_uniform_flow_steps(self):
        """У всех бирж одинаковые 5 шагов оформления."""
        for src in ('workzilla', 'kwork', 'fl', 'freelance_ru'):
            with self.subTest(src=src):
                steps = ma.flow_steps(src)
                self.assertEqual(steps, ['Взять', 'Каталог', 'Выполнение', 'Закрыть', 'Техника'])

    def test_05_unknown_source_safe(self):
        card = ma.unify({'source': 'неизвестно', 'external_id': '1'})
        self.assertEqual(card['market'], 'неизвестно')
        self.assertFalse(card['url'])


if __name__ == '__main__':
    unittest.main()
