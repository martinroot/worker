"""TDD: живые вкладки поиска только по включённым биржам."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathlib import Path

import json

import reviews.mode as mode


class TestKeepTabsMarkets(unittest.TestCase):
    def test_disabled_markets_not_in_keep_tabs(self):
        with mock.patch.object(mode, 'ФАЙЛ_ЖИВЫХ', Path(os.environ['TEMP']) / 'keep-tabs-test.json'):
            patterns = mode.записать_живые(mode.Р_ПОИСК)
        joined = ' '.join(patterns)
        self.assertIn('client.work-zilla.com/freelancer', joined)
        self.assertNotIn('kwork.ru/projects', joined)
        self.assertNotIn('client.insolvo.com/freelancer', joined)


if __name__ == '__main__':
    unittest.main()
