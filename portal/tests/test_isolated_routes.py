import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app


class FakeControl:
    def list_orders(self):
        return [{'target':'22415787','number':'WO-22415787','state':'assigned'}]
    def stages(self,*args):
        items=[{'id':'record_snapshot','mode':'DEBUG'}]
        if len(args)>1 and args[0]=='reviews' and args[1]=='flow':items.append({'id':'read_status_chat','mode':'DEBUG'})
        return items
    def summary(self):
        return {'total':1,'groups':[{'system':'reviews','kind':'flow','status':'assigned','count':1}]}
    def list_records(self,*args):
        return {'total':1,'offset':0,'limit':50,'records':[{'system':'reviews','kind':'flow','record_key':'WO-22415787','status':'assigned','data':{'target':'22415787'}}]}
    def sync_snapshot(self):
        return {'inserted':0,'updated':0,'unchanged':1}
    def start_record(self,system,kind,key,stage,event_id):
        return {'id':'run-record-1','order_id':'reviews:flow:x','mode':'manual_live','status':'queued','scenario':{'steps':[{'id':stage}]},'initial_input':{'system':system,'kind':kind,'key':key}}
    def runs(self):
        return [{'id':'RUN-1','order_id':'review:22415787:read_status_chat','status':'queued','mode':'manual_live'}]
    def start(self, target, stage, event_id):
        return {'id':'RUN-2','order_id':f'review:{target}:{stage}','mode':'manual_live','status':'queued',
                'scenario':{'steps':[{'id':stage}]}}
    def step(self, run_id, event_id):
        return {'executed':True,'run_id':run_id}
    def trace(self, run_id):
        return {'format':'joblock-trace-v1','run':{'id':run_id},'events':[{'seq':1,'kind':'run_started'}]}


class IsolatedLogRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app.app)
        self.patcher = patch('isolated_control.get_control', return_value=FakeControl())
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()

    def test_lists_orders_stages_runs_and_trace(self):
        self.assertEqual(self.client.get('/api/log/isolated/orders').json()['orders'][0]['target'],'22415787')
        self.assertEqual(self.client.get('/api/log/isolated/stages').json()['mode'],'manual_live')
        self.assertEqual(self.client.get('/api/log/isolated/runs').json()['runs'][0]['id'],'RUN-1')
        trace=self.client.get('/api/log/isolated/runs/RUN-1').json()['trace']
        self.assertEqual(trace['events'][0]['kind'],'run_started')

    def test_creates_debug_run_and_executes_only_one_step(self):
        run=self.client.post('/api/log/isolated/runs',json={'target':'22415787','stage':'read_status_chat'},headers={'Idempotency-Key':'request-1'}).json()['run']
        self.assertEqual(run['mode'],'manual_live')
        result=self.client.post('/api/log/isolated/runs/RUN-2/step',headers={'Idempotency-Key':'step-1'}).json()
        self.assertTrue(result['result']['executed'])
        self.assertEqual(result['trace']['events'][0]['kind'],'run_started')

    def test_reads_real_snapshot_endpoints_and_sync(self):
        self.assertEqual(self.client.get('/api/log/isolated/summary').json()['summary']['total'],1)
        rows=self.client.get('/api/log/isolated/records?system=reviews&kind=flow').json()['records']['records']
        self.assertEqual(rows[0]['record_key'],'WO-22415787')
        self.assertTrue(self.client.post('/api/log/isolated/sync',json={}).json()['ok'])

    def test_starts_a_selected_snapshot_run_and_serves_log_v2(self):
        run=self.client.post('/api/log/isolated/runs',json={
            'system':'reviews','kind':'flow','key':'WO-22415787','stage':'record_snapshot'
        },headers={'Idempotency-Key':'record-run-1'}).json()['run']
        self.assertEqual(run['mode'],'manual_live')
        page=self.client.get('/log_v2')
        self.assertEqual(page.status_code,200)
        self.assertIn('JobLock · Log v2',page.text)
        self.assertIn('ПОИСК ЗАКАЗА',page.text)
        self.assertIn('ОБЩЕНИЕ',page.text)
        self.assertIn('ВЫПОЛНЕНИЕ',page.text)
        self.assertIn('СДАЧА',page.text)
        self.assertIn('id="orderSelect"',page.text)

    def test_stage_catalog_is_specific_to_selected_record(self):
        stages=self.client.get('/api/log/isolated/stages?system=reviews&kind=flow&key=WO-22415787').json()['stages']
        self.assertEqual(stages[0]['id'],'record_snapshot')
        self.assertEqual(stages[-1]['id'],'read_status_chat')


if __name__=='__main__':
    unittest.main(verbosity=2)
