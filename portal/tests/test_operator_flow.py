"""TDD: пользовательский поток Заказ > Каталог > Выполнение > Закрытие."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tg_bot


ORDER = {
    'id': 1, 'external_id': 'WZ-TEST', 'source': 'workzilla',
    'title': 'Тестовый заказ', 'url': 'https://work-zilla.com/t/1',
}


class TestOperatorFlow(unittest.TestCase):
    def test_01_top_menu_has_four_user_steps(self):
        kb = tg_bot.меню_клавиатура()
        labels = [b[0]['text'] for b in kb['inline_keyboard']]
        self.assertTrue(any('Заказ' in x for x in labels), labels)
        self.assertTrue(any('Каталог' in x or 'агент' in x.lower() for x in labels), labels)
        # teknika не должна быть в верхнем меню
        self.assertFalse(any('Активен' in x or 'Настройки' in x for x in labels), labels)

    def test_02_order_card_has_catalog_step(self):
        kb, _ = tg_bot._кнопки_заказа(ORDER)
        labels = [b[0]['text'] for b in kb['inline_keyboard']]
        flat = ' '.join(labels)
        self.assertIn('Каталог', flat)
        self.assertIn('Взять в работу', flat)
        self.assertIn('Выполнение', flat)
        self.assertIn('Закрыть заказ', flat)
        # технические кнопки спрятаны
        self.assertNotIn('Профиль заказа', flat)
        self.assertNotIn('Передать шлюзу', flat)
        self.assertNotIn('Тема заказа', flat)
        # последовательность сверху вниз: заказы → каталог → взять → выполнение → закрыть
        self.assertEqual(labels[:5], [
            '📂 Заказы', '🤖 Каталог агентов', '▶️ Взять в работу',
            '⚙️ Выполнение', '✅ Закрыть заказ'])

    def test_03_technical_menu_exists(self):
        """Технические кнопки доступны по отдельному callback."""
        txt, kb = tg_bot._меню_техники()
        self.assertIn('Техника', txt)
        flat = ' '.join(b[0]['text'] for b in kb['inline_keyboard'])
        self.assertIn('Профил', flat)
        self.assertIn('Шлюз', flat)
        self.assertIn('Топик', flat)

    def test_04_catalog_has_execute(self):
        txt, kb = tg_bot._каталог_агентов()
        flat = ' '.join(b[0]['text'] for b in kb['inline_keyboard'])
        self.assertTrue(any('выполн' in x.lower() or 'Взять' in x for x in
                            [b[0]['text'] for b in kb['inline_keyboard']]), flat)


if __name__ == '__main__':
    unittest.main()
