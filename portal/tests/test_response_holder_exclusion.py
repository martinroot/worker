"""Regression: the visible-browser holder is not a content worker to kill."""
import sys, unittest
sys.path.insert(0, 'C:/sites/joblock/portal')
import response_isolation as RI


class TestHolderNotKilled(unittest.TestCase):
    def test_hold_ts_is_not_active_worker(self):
        procs = [
            {'pid': 1, 'cmd': 'bun parser.ts'},
            {'pid': 2, 'cmd': 'bun hold.ts'},
            {'pid': 3, 'cmd': 'bun serve.ts'},
        ]
        active = RI.активные_воркеры(procs)
        self.assertEqual([p['pid'] for p in active], [1],
                         'hold.ts/serve.ts keep the visible Chrome alive; they must not be killed')


if __name__ == '__main__':
    unittest.main()
