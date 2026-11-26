import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import profile_switch


class GatewayProfileManagerTests(unittest.TestCase):
    def make_profile(self, root, name, description, model, env=''):
        folder = Path(root) / name
        folder.mkdir(parents=True)
        (folder / 'profile.yaml').write_text(f"description: {description!r}\n", encoding='utf-8')
        (folder / 'config.yaml').write_text(f"model:\n  default: {model}\n", encoding='utf-8')
        (folder / 'SOUL.md').write_text('profile context\n', encoding='utf-8')
        (folder / 'memories').mkdir()
        (folder / 'skills').mkdir()
        (folder / '.env').write_text(env, encoding='utf-8')
        return folder

    def test_profile_list_excludes_default_and_returns_profile_context_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.make_profile(tmp, 'default', 'Do not switch to default', 'model/default')
            self.make_profile(tmp, 'dev', 'Web development agent', 'model/dev')
            result = profile_switch.list_profiles(Path(tmp))
            self.assertEqual([p['name'] for p in result], ['dev'])
            self.assertEqual(result[0]['description'], 'Web development agent')
            self.assertEqual(result[0]['model'], 'model/dev')

    def test_set_base_model_persists_selected_model_via_profile_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'profiles'
            profile=self.make_profile(root,'text','Text profile','model/old')
            self.make_profile(root,'dev','Dev profile','openai/gpt-6-luna')
            state=Path(tmp)/'active.json';state.write_text(json.dumps({'active_profile':'text'}),encoding='utf-8')
            calls=[]
            def runner(cmd,**kwargs):
                calls.append(cmd)
                if cmd[-2:]==['model.default','openai/gpt-6-luna']:
                    current=profile_switch._read_yaml(profile/'config.yaml')
                    current.setdefault('model',{})['default']=cmd[-1]
                    profile.joinpath('config.yaml').write_text(profile_switch.yaml.safe_dump(current),encoding='utf-8')
                return SimpleNamespace(returncode=0,stdout='',stderr='')
            manager=profile_switch.GatewayProfileManager(profile_root=root,state_file=state,runner=runner)
            result=manager.set_base_model('text','openai/gpt-6-luna',chat_id='-1004478446318',user_id=353169388)
            self.assertTrue(result['ok'],result)
            self.assertEqual(manager.profiles()[0]['model'],'openai/gpt-6-luna')
            self.assertEqual(calls[0][-4:],['config','set','model.default','openai/gpt-6-luna'])

    def test_set_base_model_rejects_non_owner_without_cli_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'profiles';self.make_profile(root,'text','Text profile','model/old')
            calls=[];manager=profile_switch.GatewayProfileManager(profile_root=root,runner=lambda cmd,**kw:calls.append(cmd))
            result=manager.set_base_model('text','openai/gpt-6-luna',chat_id='-1004478446318',user_id=123)
            self.assertFalse(result['ok'])
            self.assertEqual(calls,[])

    def test_switch_refuses_wrong_control_chat_without_starting_any_gateway(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'profiles'
            self.make_profile(root, 'dev', 'Dev', 'model/dev', 'TELEGRAM_BOT_TOKEN=secret-token\n')
            self.make_profile(root, 'text', 'Text', 'model/text')
            state = Path(tmp) / 'active.json'
            state.write_text(json.dumps({'active_profile': 'dev'}), encoding='utf-8')
            calls = []
            manager = profile_switch.GatewayProfileManager(
                profile_root=root, state_file=state, runner=lambda cmd, **kw: calls.append(cmd) or SimpleNamespace(returncode=0, stdout='Gateway process running (PID: 1)', stderr=''),
                sleep_fn=lambda _seconds: None,
            )
            result = manager.switch('text', chat_id='-1000000000000', user_id=353169388)
            self.assertFalse(result['ok'])
            self.assertEqual(calls, [])

    def test_switch_repairs_a_stopped_gateway_when_target_is_already_active(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'profiles'
            self.make_profile(root,'dev','Dev','model/dev')
            state=Path(tmp)/'active.json'
            state.write_text(json.dumps({'active_profile':'dev'}),encoding='utf-8')
            statuses=iter(['no process','no process','no process','Gateway process running (PID: 5)'])
            calls=[]
            def runner(cmd,**kw):
                calls.append(cmd)
                if 'gateway' in cmd and 'status' in cmd:
                    return SimpleNamespace(returncode=0,stdout=next(statuses),stderr='')
                return SimpleNamespace(returncode=0,stdout='ok',stderr='')
            manager=profile_switch.GatewayProfileManager(profile_root=root,state_file=state,runner=runner,sleep_fn=lambda _:None,status_timeout=0)
            result=manager.switch('dev',chat_id='-1004478446318',user_id=353169388)
            self.assertTrue(result['ok'],result)
            self.assertIn('восстановлен',result['message'].lower())
            self.assertTrue(any('schtasks' in cmd and '/Run' in cmd for cmd in calls))

    def test_switch_provisions_target_and_commits_only_after_gateway_is_live(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'profiles'
            self.make_profile(root, 'dev', 'Dev', 'model/dev', 'TELEGRAM_BOT_TOKEN=secret-token\nTELEGRAM_HOME_CHANNEL=telegram:-1004489232913\n')
            target = self.make_profile(root, 'text', 'Text agent', 'model/text')
            state = Path(tmp) / 'active.json'
            state.write_text(json.dumps({'active_profile': 'dev'}), encoding='utf-8')
            calls = []
            def runner(cmd, **kw):
                calls.append(cmd)
                if 'gateway' in cmd and 'status' in cmd:
                    return SimpleNamespace(returncode=0, stdout='Gateway process running (PID: 123)', stderr='')
                return SimpleNamespace(returncode=0, stdout='SUCCESS', stderr='')
            manager = profile_switch.GatewayProfileManager(
                profile_root=root, state_file=state, runner=runner,
                sleep_fn=lambda _seconds: None, status_timeout=0,
            )
            result = manager.switch('text', chat_id='-1004478446318', user_id=353169388)
            self.assertTrue(result['ok'], result)
            self.assertEqual(manager.active_profile(), 'text')
            self.assertIn('TELEGRAM_BOT_TOKEN=secret-token', (target / '.env').read_text(encoding='utf-8'))
            self.assertIn('TELEGRAM_ALLOWED_CHATS=353169388,-1004489232913', (target / '.env').read_text(encoding='utf-8'))
            stop_index = next(i for i, cmd in enumerate(calls) if 'gateway' in cmd and 'stop' in cmd and 'dev' in cmd)
            run_index = next(i for i, cmd in enumerate(calls) if 'schtasks' in cmd and '/Run' in cmd and 'Hermes_Gateway_text' in cmd)
            self.assertLess(stop_index, run_index)


if __name__ == '__main__':
    unittest.main()
