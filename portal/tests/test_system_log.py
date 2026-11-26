import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
import system_log


class SystemLogTests(unittest.TestCase):
    def test_legacy_event_maps_to_the_six_system_log_columns(self):
        row = system_log.map_legacy_event({
            'время': '2026-10-25 12:30:00', 'режим': 'chat', 'заказ': '22415787',
            'шаг': 'read_status_chat', 'инструмент': 'skill: order_management',
            'событие': 'прочитан чат', 'статус': 'ok'
        })
        self.assertEqual(
            {k: row[k] for k in ('time', 'phase', 'order', 'skill', 'tool', 'description')},
            {'time': '2026-10-25 12:30:00', 'phase': 'Общение', 'order': '22415787',
             'skill': 'order_management', 'tool': 'read_status_chat', 'description': 'прочитан чат'})

    def test_dispatcher_rows_are_global_and_never_expose_raw_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'control.sqlite3'
            con = sqlite3.connect(db)
            con.executescript('''
                CREATE TABLE runs(id TEXT PRIMARY KEY, order_id TEXT, mode TEXT, status TEXT, document TEXT);
                CREATE TABLE events(seq INTEGER PRIMARY KEY, run_id TEXT, ts REAL, kind TEXT, step TEXT,
                                    attempt INTEGER, data TEXT);
            ''')
            run = {
                'id': 'run-1', 'order_id': 'review:22415787:read_status_chat',
                'mode': 'live', 'status': 'done',
                'initial_input': {'target': '22415787'},
                'scenario': {'name': 'review-status-chat', 'steps': [
                    {'id': 'read_status_chat', 'adapter': 'review_status_chat'}]},
            }
            con.execute('INSERT INTO runs VALUES(?,?,?,?,?)',
                        ('run-1', run['order_id'], run['mode'], run['status'], json.dumps(run)))
            data = {'duration_ms': 123, 'next_status': 'done',
                    'response': {'message_text': 'PRIVATE CUSTOMER TEXT', 'api_token': 'SECRET'}}
            con.execute('INSERT INTO events VALUES(1,?,?,?,?,?,?)',
                        ('run-1', 1792931400.0, 'step_finished', 'read_status_chat', 1, json.dumps(data)))
            con.commit(); con.close()
            result = system_log.collect_system_events([], dispatcher_db=db, limit=10)
        self.assertEqual(result['total'], 1)
        row = result['events'][0]
        self.assertEqual((row['phase'], row['order'], row['skill'], row['tool']),
                         ('Общение', '22415787', 'joblock-reviews-pipeline', 'chat-read.ts'))
        self.assertNotIn('PRIVATE CUSTOMER TEXT', row['description'])
        self.assertNotIn('SECRET', json.dumps(row, ensure_ascii=False))

    def test_main_log_excludes_debug_and_idle_heartbeat_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'control.sqlite3'
            con = sqlite3.connect(db)
            con.executescript('''
                CREATE TABLE runs(id TEXT PRIMARY KEY, order_id TEXT, mode TEXT, status TEXT, document TEXT);
                CREATE TABLE events(seq INTEGER PRIMARY KEY, run_id TEXT, ts REAL, kind TEXT, step TEXT,
                                    attempt INTEGER, data TEXT);
            ''')
            for rid,mode in [('live-1','live'),('debug-1','manual_live')]:
                run={'id':rid,'order_id':'WO-22415787','mode':mode,'status':'running',
                     'initial_input':{'target':'22415787'},'scenario':{'name':'review-status-chat','steps':[]}}
                con.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(rid,run['order_id'],mode,run['status'],json.dumps(run)))
            events=[('live-1',1.0,'step_started','read_status_chat',{}),
                    ('debug-1',2.0,'step_started','read_status_chat',{}),
                    ('_system',3.0,'scheduler_heartbeat',None,{'queued_live':0}),
                    ('_system',4.0,'global_pause_changed',None,{'paused':False}),
                    ('_system',5.0,'infrastructure_error',None,{'error':'RuntimeError: test failed'})]
            for seq,(rid,ts,kind,step,data) in enumerate(events,1):
                con.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?)',(seq,rid,ts,kind,step,1,json.dumps(data)))
            con.commit();con.close()
            result=system_log.collect_system_events([],dispatcher_db=db,limit=20)
        self.assertEqual(result['total'],2)
        self.assertEqual({row['description'] for row in result['events']},
                         {'Начат этап: read_status_chat','ОШИБКА · RuntimeError: test failed'})

    def test_dispatcher_exceptions_are_visible_and_redacted(self):
        row = system_log._dispatcher_event({
            'run_id':'_system', 'ts':1792931400.0, 'kind':'infrastructure_error',
            'step':None, 'data':json.dumps({'error':'RuntimeError: api_token=SECRET'}),
            'document':None,
        })
        self.assertEqual(row['phase'], 'Система')
        self.assertTrue(row['description'].startswith('ОШИБКА · RuntimeError'))
        self.assertNotIn('SECRET', row['description'])

    def test_events_merge_sort_and_limit_without_order_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'control.sqlite3'
            con = sqlite3.connect(db)
            con.executescript('CREATE TABLE runs(id TEXT,order_id TEXT,mode TEXT,status TEXT,document TEXT);'
                              'CREATE TABLE events(seq INTEGER,run_id TEXT,ts REAL,kind TEXT,step TEXT,attempt INTEGER,data TEXT);')
            con.commit(); con.close()
            legacy = [{'время':'2026-10-25 12:31:00','режим':'chat','заказ':'22415787',
                       'шаг':'legacy','инструмент':'tool-x','событие':'legacy event','статус':'ok'},
                      {'время':'2026-10-25 12:29:00','режим':'execute','заказ':'22400001',
                       'шаг':'legacy','инструмент':'tool-y','событие':'other order','статус':'ok'}]
            result = system_log.collect_system_events(legacy, dispatcher_db=db, limit=1)
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['events'][0]['order'], '22415787')
        self.assertEqual(result['sources']['legacy'], 2)

    def test_system_log_api_reads_dispatcher_only(self):
        rows = [{'time':'2026-10-25 12:30:00','phase':'Общение','order':'22415787',
                 'skill':'review_status_chat','tool':'chat-read.ts','description':'чат прочитан'}]
        with patch('system_log.collect_system_events', return_value={'ok':True,'events':rows,'total':1,'sources':{'legacy':0,'dispatcher':1}}) as collect:
            client = TestClient(app.app)
            response = client.get('/api/log/system')
        self.assertEqual(response.status_code, 200)
        collect.assert_called_once()
        self.assertEqual(collect.call_args.args[0], [])
        data = response.json()
        self.assertEqual(data['events'][0]['order'], '22415787')
        self.assertEqual(set(data['events'][0]), {'time','phase','order','skill','tool','description'})

    def test_start_stop_api_only_toggles_new_dispatcher_and_verifies_state(self):
        class Store:
            paused = True
            def is_paused(self): return self.paused
            def list(self): return [{'mode':'live','status':'queued'}]
        class Dispatcher:
            def __init__(self): self.store=Store()
            def pause(self, value): self.store.paused=value
        dispatcher=Dispatcher()
        class Control:
            def dispatcher(self): return dispatcher
        client=TestClient(app.app)
        with patch('isolated_control.get_control', return_value=Control()):
            before=client.get('/api/log/system/state').json()
            self.assertFalse(client.post('/api/log/system/contour',json={'running':True}).json()['ok'])
            started=client.post('/api/log/system/contour',json={'running':True,'confirm':True}).json()
            stopped=client.post('/api/log/system/contour',json={'running':False,'confirm':True}).json()
        self.assertFalse(before['running'])
        self.assertEqual(before['queued_live'],1)
        self.assertTrue(started['running'])
        self.assertFalse(started['paused'])
        self.assertFalse(stopped['running'])
        self.assertTrue(stopped['paused'])
        self.assertTrue(dispatcher.store.is_paused())

    def test_log_v2_has_global_log_as_default_tab_and_debug_separate(self):
        response = TestClient(app.app).get('/log_v2')
        self.assertEqual(response.status_code, 200)
        self.assertIn('ЕДИНЫЙ ЛОГ СИСТЕМЫ', response.text)
        self.assertIn('data-tab="system"', response.text)
        self.assertIn('Время', response.text)
        self.assertIn('Фаза', response.text)
        self.assertIn('Заказ', response.text)
        self.assertIn('Скилл', response.text)
        self.assertIn('Инструмент', response.text)
        self.assertIn('Описание', response.text)
        self.assertIn('id="tab-system"', response.text)
        self.assertIn('id="tab-phases"', response.text)
        self.assertIn('id="contourToggle"', response.text)
        self.assertIn('api/log/system/contour', response.text)


if __name__ == '__main__':
    unittest.main(verbosity=2)
