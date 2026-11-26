import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import log_steps


class ReadOnlyStepTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / 'registry.db'
        con = sqlite3.connect(self.db)
        con.execute('CREATE TABLE flow (target TEXT, number TEXT, source TEXT, service TEXT, state TEXT, verdict TEXT, reason TEXT, exchange_status TEXT, updated_at TEXT, next_check_at TEXT, waiting_reason TEXT)')
        con.execute('INSERT INTO flow VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                    ('22415787','WO-22415787','workzilla','yandex-maps','assigned','need-info',
                     'waiting for card link and review text','unknown','2026-10-25 12:56:29','',''))
        con.commit(); con.close()
        self.mode = self.root / 'mode.json'
        self.mode.write_text(json.dumps({'режим':'chat','фокус':'22415787'}), encoding='utf-8')
        self.pause = self.root / 'pause.json'
        self.pause.write_text(json.dumps({'вкл':True}), encoding='utf-8')
        self.history = self.root / 'manual-steps.jsonl'

    def tearDown(self):
        self.temp.cleanup()

    def test_status_chat_step_reads_one_focused_order_and_logs_metadata_only(self):
        calls = []
        def chat_reader(target):
            calls.append(target)
            return {'status':'ok','exchange_status':'Назначен исполнителем',
                    'messages':[{'speaker':'CLIENT','time':'14:00','text':'Вот ссылка на карточку'}]}
        con = sqlite3.connect(self.db)
        before = con.execute('SELECT state,updated_at FROM flow WHERE target=?',('22415787',)).fetchone()
        con.close()
        result = log_steps.read_only_status_chat_step(
            '22415787', registry_path=self.db, mode_path=self.mode, pause_path=self.pause,
            history_path=self.history, chat_reader=chat_reader)
        con = sqlite3.connect(self.db)
        after = con.execute('SELECT state,updated_at FROM flow WHERE target=?',('22415787',)).fetchone()
        con.close()
        self.assertEqual(calls, ['22415787'])
        self.assertEqual(result['step'], 'read_status_chat')
        self.assertEqual(result['flow']['state'], 'assigned')
        self.assertEqual(result['chat']['messages'][0]['text'], 'Вот ссылка на карточку')
        self.assertEqual(before, after)
        saved = json.loads(self.history.read_text(encoding='utf-8').splitlines()[0])
        self.assertEqual(saved['target'], '22415787')
        self.assertNotIn('Вот ссылка на карточку', json.dumps(saved, ensure_ascii=False))
        self.assertFalse(result['effects']['message_sent'])
        self.assertFalse(result['effects']['database_write'])

    def test_step_rejects_when_global_pause_is_off(self):
        self.pause.write_text(json.dumps({'вкл':False}), encoding='utf-8')
        with self.assertRaises(ValueError):
            log_steps.read_only_status_chat_step(
                '22415787', registry_path=self.db, mode_path=self.mode, pause_path=self.pause,
                history_path=self.history, chat_reader=lambda _: {'status':'ok','messages':[]})
        self.assertFalse(self.history.exists())

    def test_step_rejects_wrong_focus_or_unapproved_target(self):
        with self.assertRaises(ValueError):
            log_steps.read_only_status_chat_step(
                '22415788', registry_path=self.db, mode_path=self.mode, pause_path=self.pause,
                history_path=self.history, chat_reader=lambda _: {'status':'ok','messages':[]})
        self.assertFalse(self.history.exists())

    def test_step_history_returns_latest_event_chain_without_message_text(self):
        self.history.write_text('\n'.join([
            json.dumps({'at':'t1','step':'read_status_chat','target':'22415787','chat_message_count':1}),
            json.dumps({'at':'t2','step':'read_status_chat','target':'22415788','chat_message_count':2}),
        ])+'\n', encoding='utf-8')
        events = log_steps.read_step_history(self.history, limit=1)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['at'], 't2')
        self.assertNotIn('text', events[0])
        self.assertTrue(log_steps.read_step_history(self.root / 'missing.jsonl') == [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
