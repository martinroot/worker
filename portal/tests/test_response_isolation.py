"""TDD: фаза отклика требует полного стопа всех воркеров."""
import unittest
from unittest.mock import patch

import response_isolation


class TestResponseIsolation(unittest.TestCase):
    def test_detects_all_workers(self):
        procs = [
            {'pid': 1, 'cmd': 'bun parser.ts'},
            {'pid': 2, 'cmd': 'bun wz-detail.ts'},
            {'pid': 3, 'cmd': 'bun watch-chat.ts'},
            {'pid': 4, 'cmd': 'python app.py'},
        ]
        active = response_isolation.активные_воркеры(procs)
        self.assertEqual([p['pid'] for p in active], [1, 2, 3])

    def test_ignores_own_browser_and_portal(self):
        procs = [
            {'pid': 1, 'cmd': 'chrome.exe --remote-debugging-port=9222'},
            {'pid': 2, 'cmd': 'python app.py'},
        ]
        self.assertEqual(response_isolation.активные_воркеры(procs), [])

    def test_stop_kills_every_worker(self):
        procs = [{'pid': 11, 'cmd': 'bun parser.ts'}, {'pid': 12, 'cmd': 'bun watch-chat.ts'}]
        killed = []
        state = {'live': list(procs)}

        def live():
            return list(state['live'])

        def kill(pid):
            killed.append(pid)
            state['live'] = [p for p in state['live'] if p['pid'] != pid]

        with patch.object(response_isolation, 'список_процессов', side_effect=live), \
             patch.object(response_isolation, '_убить', side_effect=kill):
            result = response_isolation.остановить_всё()
        self.assertEqual(killed, [11, 12])
        self.assertEqual(result['остановлено'], 2)
        self.assertTrue(result['готово'])


if __name__ == '__main__':
    unittest.main()
