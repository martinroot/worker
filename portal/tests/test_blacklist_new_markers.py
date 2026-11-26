import json
import unittest
from pathlib import Path

import mll_filter


class TestBlacklistMarkers(unittest.TestCase):
    def test_default_contains_markers(self):
        black = mll_filter.ПО_УМОЛЧАНИЮ['чёрный']
        for marker in ('Простое задание', 'Оформление дебетовой', 'Новичкам', 'звонок'):
            self.assertIn(marker, black)

    def test_settings_contains_markers(self):
        data = json.loads(Path('mll_settings.json').read_text(encoding='utf-8'))
        black = data['mll']['чёрный']
        for marker in ('Простое задание', 'Оформление дебетовой', 'Новичкам', 'звонок'):
            self.assertIn(marker, black)


if __name__ == '__main__':
    unittest.main()
