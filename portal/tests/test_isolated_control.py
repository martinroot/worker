import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import isolated_control


class FakeStore:
    def __init__(self):
        self.run = None
    def read(self, run_id):
        if self.run is None or run_id != self.run['id']:
            raise ValueError('Run not found')
        return self.run
    def list(self):
        return [self.run] if self.run else []


class FakeDispatcher:
    def __init__(self):
        self.store = FakeStore()
        self.start_args = None
        self.dispatch_args = None
    def start(self, order_id, scenario, inputs, files=None, mode='debug', event_id=None):
        self.start_args = {'order_id':order_id,'scenario':scenario,'inputs':inputs,'mode':mode,'event_id':event_id}
        self.store.run = {'id':'RUN-1','order_id':order_id,'mode':mode,'status':'queued',
                          'scenario':scenario,'initial_input':inputs,'steps':[{'id':'read_status_chat'}],
                          'cursor':0,'reason':''}
        return self.store.run
    def dispatch(self, run_id, command, payload=None, event_id=None):
        self.dispatch_args = (run_id,command,payload,event_id)
        return {'executed':True,'response':{'status':'ok'}}
    def trace(self, run_id):
        self.store.read(run_id)
        return {'run':self.store.run,'events':[{'seq':1,'kind':'run_started'}]}


class IsolatedControlTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.control_root = self.root/'control'
        (self.control_root/'scenarios').mkdir(parents=True)
        scenario = {'name':'review-status-chat','version':'1.0','steps':[{'id':'read_status_chat',
                    'adapter':'review_status_chat','args':{'target':{'$ref':'input.target'}},
                    'timeout':300,'max_attempts':1}]}
        (self.control_root/'scenarios'/'review-status-chat.json').write_text(json.dumps(scenario),encoding='utf-8')
        self.registry = self.root/'registry.db'
        con = sqlite3.connect(self.registry)
        con.execute('CREATE TABLE flow (target TEXT, number TEXT, source TEXT, service TEXT, state TEXT, exchange_status TEXT, updated_at TEXT)')
        con.execute('INSERT INTO flow VALUES (?,?,?,?,?,?,?)',('22415787','WO-22415787','workzilla','yandex-maps','assigned','unknown','2026-10-25 12:56:29'))
        con.commit(); con.close()
        self.mode = self.root/'mode.json'; self.mode.write_text(json.dumps({'режим':'chat','фокус':'22415787'}),encoding='utf-8')
        self.pause = self.root/'pause.json'; self.pause.write_text(json.dumps({'вкл':True}),encoding='utf-8')
        self.dispatcher = FakeDispatcher()
        self.control = isolated_control.IsolatedControl(dispatcher=self.dispatcher, registry_path=self.registry,
            mode_path=self.mode, pause_path=self.pause, control_root=self.control_root)

    def tearDown(self):
        self.temp.cleanup()

    def test_start_creates_one_manual_live_run_without_executing_it(self):
        run = self.control.start('22415787','read_status_chat','request-1')
        self.assertEqual(run['id'],'RUN-1')
        self.assertEqual(self.dispatcher.start_args['mode'],'manual_live')
        self.assertEqual(self.dispatcher.start_args['inputs'],{'target':'22415787'})
        self.assertEqual(self.dispatcher.dispatch_args,None)

    def test_next_step_executes_exactly_one_isolated_dispatch(self):
        self.control.start('22415787','read_status_chat','request-1')
        result = self.control.step('RUN-1','step-1')
        self.assertTrue(result['executed'])
        self.assertEqual(self.dispatcher.dispatch_args,('RUN-1','step',{},'step-1'))

    def test_live_mode_and_missing_pause_are_rejected(self):
        self.mode.write_text(json.dumps({'режим':'execute','фокус':'22415787'}),encoding='utf-8')
        with self.assertRaises(ValueError):
            self.control.start('22415787','read_status_chat','request-2')
        self.mode.write_text(json.dumps({'режим':'chat','фокус':'22415787'}),encoding='utf-8')
        self.pause.write_text(json.dumps({'вкл':False}),encoding='utf-8')
        with self.assertRaises(ValueError):
            self.control.start('22415787','read_status_chat','request-3')

    def test_switch_mode_uses_the_legacy_mode_cli_and_reads_back_state(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        def apply(args,**kwargs):
            self.mode.write_text(json.dumps({'режим':'execute','фокус':'22415787'}),encoding='utf-8')
            return SimpleNamespace(returncode=0,stdout='switched',stderr='')
        with patch('isolated_control.subprocess.run',side_effect=apply) as call:
            result=self.control.switch_mode('execute','22415787',confirm=True)
        self.assertEqual(result['mode'],'execute')
        self.assertEqual(result['focus'],'22415787')
        args=call.call_args.args[0]
        self.assertEqual(args[-3:],['переключить','execute','22415787'])

    def test_switch_mode_requires_explicit_confirmation(self):
        with self.assertRaises(ValueError):
            self.control.switch_mode('execute','22415787',confirm=False)

    def test_unknown_stage_or_order_is_rejected(self):
        with self.assertRaises(ValueError):
            self.control.start('22415787','publish_review','request-4')
        with self.assertRaises(ValueError):
            self.control.start('99999999','read_status_chat','request-5')

    def test_selected_snapshot_record_runs_only_on_dispatcher_trace(self):
        import sys
        control_repo=Path(r'C:\sites\joblock\control-v3')
        sys.path.insert(0,str(control_repo))
        from joblock.dispatcher import Dispatcher
        snapshot={'name':'isolated-record-snapshot','version':'1.0','steps':[{'id':'record_snapshot',
                  'adapter':'legacy_record_snapshot','args':{'system':{'$ref':'input.system'},
                  'kind':{'$ref':'input.kind'},'key':{'$ref':'input.key'}},'timeout':30,'max_attempts':1}]}
        (self.control_root/'scenarios'/'isolated-record-snapshot.json').write_text(json.dumps(snapshot),encoding='utf-8')
        data_root=self.root/'dispatcher-data'
        d=Dispatcher(data_root,executor=lambda *args,**kwargs:{'status':'ok','output':{'read':'real snapshot'}})
        d.sync_legacy([{'system':'joblock','kind':'order','key':'WZ-42','source':'workzilla',
                        'status':'assigned','updated_at':'2026-10-25','data':{'number':'WZ-42'}}])
        ctl=isolated_control.IsolatedControl(dispatcher=d,control_root=self.control_root)
        run=ctl.start_record('joblock','order','WZ-42','record_snapshot','create-1')
        self.assertEqual(run['mode'],'manual_live')
        self.assertEqual(run['status'],'queued')
        self.assertEqual(run['cursor'],0)
        ctl.step(run['id'],'step-1')
        trace=ctl.trace(run['id'])
        self.assertEqual(trace['run']['status'],'done')
        self.assertEqual(trace['events'][0]['kind'],'run_started')
        self.assertTrue(any(e['kind']=='step_finished' for e in trace['events']))
        self.assertEqual(len(d.store.list()),1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
