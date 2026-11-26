"""Фоновая актуализация статусов: refresh_all.главная() крутится циклом в портале."""
import sys
import types
import unittest

import app


class RefreshLoopTests(unittest.TestCase):
    def test_interval_is_3_minutes(self):
        self.assertEqual(app.REFRESH_INTERVAL_S, 180)

    def test_step_calls_refresh_and_survives_errors(self):
        fake = types.ModuleType('refresh_all')
        calls = []
        fake.главная = lambda: (calls.append(1), {'обновлено': 1})[1]
        sys.modules['refresh_all'] = fake
        try:
            self.assertEqual(app._шаг_актуализации(), {'обновлено': 1})
            self.assertEqual(len(calls), 1)
            # сбой внутри шага не должен убить цикл — шаг вернёт None
            def boom():
                raise RuntimeError('виртуальный сбой')
            fake.главная = boom
            self.assertIsNone(app._шаг_актуализации())
        finally:
            sys.modules.pop('refresh_all', None)


if __name__ == '__main__':
    unittest.main()
