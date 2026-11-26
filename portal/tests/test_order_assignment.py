import unittest
from unittest.mock import Mock

import order_assignment


class OrderAssignmentTests(unittest.TestCase):
    def test_assign_switches_profile_and_sends_full_brief_through_native_intake(self):
        description='Полное ТЗ ' * 900
        order={'source':'workzilla','external_id':'WZ-22529999','title':'Лендинг','description':description,
               'price':1000,'currency':'RUB','project_url':'https://workzilla.ru/task/1','analysis_json':'{"pass2":{"score":80,"plan":["Подготовить макет","Сверстать страницу"]}}'}
        repo=Mock()
        repo.begin_dispatch.return_value={'ok':True,'delivery_id':'delivery-1'}
        manager=Mock()
        manager.profile_root=__import__('pathlib').Path('profiles')
        manager.hermes_cli='hermes'
        manager.runner=Mock()
        manager.profiles.return_value=[{'name':'text'}]
        manager.active_profile.return_value='dev'
        manager.switch.return_value={'ok':True,'message':'text active'}
        manager.restart_profile.return_value={'ok':True}
        intake=Mock()
        intake.ensure_profile_route.return_value=False
        intake.build_order_payload.side_effect=__import__('hermes_order_intake').build_order_payload
        intake.persist_order_context.return_value=__import__('pathlib').Path('profiles')/'text'/'joblock_orders'/'active_order.json'
        intake.submit_order.return_value={'ok':True,'status':202,'delivery_id':'delivery-1'}
        result=order_assignment.dispatch_order(order,'text',chat_id='-1004478446318',user_id=353169388,
                                              repository=repo,profile_manager=manager,intake=intake)
        self.assertTrue(result['ok'],result)
        manager.switch.assert_called_once_with('text',chat_id='-1004478446318',user_id=353169388)
        sent=intake.submit_order.call_args.args[2]
        self.assertEqual(sent['description'],description)
        self.assertEqual(sent['order_id'],'WZ-22529999')
        self.assertEqual(sent['plan'],['Подготовить макет','Сверстать страницу'])
        self.assertIn('Подготовить макет',repo.begin_dispatch.call_args.args[4])
        self.assertEqual(sent['context_path'],str(__import__('pathlib').Path('profiles')/'text'/'joblock_orders'/'active_order.json'))
        intake.persist_order_context.assert_called_once()
        intake.ensure_profile_skill.assert_called_once_with(manager.profile_root/'text')
        repo.finish_dispatch.assert_called_once()

    def test_store_retarget_updates_saved_assignments_after_profile_rename(self):
        class Cursor:
            rowcount=3
            def execute(self,query,params):
                self.query=query
                self.params=params
        class Connection:
            def __init__(self): self.cur=Cursor(); self.committed=False; self.closed=False
            def cursor(self): return self.cur
            def commit(self): self.committed=True
            def close(self): self.closed=True
        connection=Connection()
        store=order_assignment.AssignmentStore(connect_factory=lambda:connection)
        with unittest.mock.patch.object(order_assignment,'_SCHEMA_READY',True):
            count=store.retarget_profile('old-name','new-name')
        self.assertEqual(count,3)
        self.assertIn('UPDATE hermes_order_assignments',connection.cur.query)
        self.assertEqual(connection.cur.params,('new-name','old-name'))
        self.assertTrue(connection.committed and connection.closed)

    def test_same_profile_accepts_one_updated_brief_after_plan_changes(self):
        class Cursor:
            def __init__(self): self.current={'profile_name':'slug','status':'submitted','delivery_id':'old','brief_sha256':'old-hash'};self.insert=None
            def execute(self,query,params):
                if query.startswith('SELECT profile_name,status,delivery_id,brief_sha256'):
                    self.params=params
                elif query.startswith('INSERT INTO hermes_order_assignments'):
                    self.insert=(query,params)
                else: raise AssertionError(query)
            def fetchone(self): return self.current
        class Connection:
            def __init__(self):self.cur=Cursor();self.committed=False;self.closed=False
            def cursor(self):return self.cur
            def begin(self):pass
            def commit(self):self.committed=True
            def rollback(self):pass
            def close(self):self.closed=True
        conn=Connection();store=order_assignment.AssignmentStore(connect_factory=lambda:conn)
        with unittest.mock.patch.object(order_assignment,'_SCHEMA_READY',True):
            result=store.begin_dispatch('workzilla','WZ-1','slug','new-delivery','full brief + plan',353169388)
        self.assertTrue(result['ok'])
        self.assertIsNotNone(conn.cur.insert)
        self.assertTrue(conn.committed and conn.closed)

    def test_duplicate_inflight_order_does_not_switch_or_send_twice(self):
        order={'source':'workzilla','external_id':'WZ-1','title':'T','description':'Full brief'}
        repo=Mock(); repo.begin_dispatch.return_value={'ok':False,'state':'dispatching'}
        manager=Mock(); manager.profiles.return_value=[{'name':'dev'}]; intake=Mock()
        intake.build_order_payload.side_effect=__import__('hermes_order_intake').build_order_payload
        result=order_assignment.dispatch_order(order,'dev',chat_id='-1004478446318',user_id=353169388,
                                              repository=repo,profile_manager=manager,intake=intake)
        self.assertFalse(result['ok'])
        manager.switch.assert_not_called()
        intake.submit_order.assert_not_called()

    def test_wrong_chat_or_owner_cannot_assign_profile(self):
        repo=Mock(); manager=Mock(); intake=Mock()
        result=order_assignment.dispatch_order({'source':'workzilla','external_id':'WZ-1','description':'brief'},
            'dev',chat_id='-1004489232913',user_id=353169388,repository=repo,
            profile_manager=manager,intake=intake)
        self.assertFalse(result['ok'])
        repo.begin_dispatch.assert_not_called()
        manager.switch.assert_not_called()


if __name__ == '__main__':
    unittest.main()
