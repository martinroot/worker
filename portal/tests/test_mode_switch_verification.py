"""TDD: переключение режима считается успешным по факту, а не только по RC."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cycle


class TestSwitchVerification(unittest.TestCase):
    def test_01_rc_nonzero_but_mode_changed_is_success(self):
        """mode.py может упасть после записи режима — RC не источник истины."""
        class R:
            returncode = 1
            stdout = ''
            stderr = 'killed after write'
        with patch.object(cycle.subprocess, 'run', return_value=R()), \
             patch.object(cycle, 'режим_и_фокус', side_effect=[('search', ''), ('respond', '22551713')]):
            self.assertTrue(cycle.переключить('respond', 'test', focus='22551713'))

    def test_02_rc_zero_but_mode_unchanged_is_failure(self):
        class R:
            returncode = 0
            stdout = '{}'
            stderr = ''
        with patch.object(cycle.subprocess, 'run', return_value=R()), \
             patch.object(cycle, 'режим_и_фокус', return_value=('search', '')):
            self.assertFalse(cycle.переключить('respond', 'test', focus='22551713'))

    def test_03_same_mode_is_failure(self):
        with patch.object(cycle, 'режим_и_фокус', return_value=('respond', '1')):
            self.assertFalse(cycle.переключить('respond', 'test', focus='1'))


if __name__ == '__main__':
    unittest.main()
