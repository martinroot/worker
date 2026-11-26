"""Regression: failed respond switch must not look successful to the caller."""
import json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, 'C:/sites/joblock/portal')
import cycle


class TestFailedSwitchReported(unittest.TestCase):
    def test_rc1_with_target_mode_is_failure(self):
        with tempfile.TemporaryDirectory() as td:
            mode_file = Path(td) / 'mode.json'
            mode_file.write_text(json.dumps({'режим': 'search', 'фокус': ''}), encoding='utf-8')
            def fake_run(*a, **kw):
                mode_file.write_text(json.dumps({'режим': 'respond', 'фокус': '22573265'}), encoding='utf-8')
                return type('R', (), {'returncode': 1, 'stdout': '', 'stderr': 'traceback'})()
            with patch.object(cycle, 'MODE', mode_file), \
                 patch.object(cycle, 'журнал'), \
                 patch.object(cycle.subprocess, 'run', side_effect=fake_run):
                ok = cycle.переключить('respond', 'test', focus='22573265')
        self.assertFalse(ok, 'rc=1 must be a failed switch even if mode.json says respond')


if __name__ == '__main__':
    unittest.main()
