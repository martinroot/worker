import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import profile_switch


class ProfileManagementTests(unittest.TestCase):
    def make_profile(self, root, name):
        p = Path(root) / name
        p.mkdir(parents=True)
        (p / 'config.yaml').write_text('model:\n  default: test/model\n', encoding='utf-8')
        (p / 'profile.yaml').write_text('description: test\n', encoding='utf-8')
        (p / 'SOUL.md').write_text('own context\n', encoding='utf-8')
        (p / 'memories').mkdir()
        (p / 'skills').mkdir()
        (p / '.env').write_text('OPENROUTER_API_KEY=local-test\nTELEGRAM_BOT_TOKEN=test-token\nTELEGRAM_ALLOWED_USERS=353169388\n', encoding='utf-8')
        return p

    def manager(self, tmp, runner):
        root = Path(tmp) / 'profiles'
        state = Path(tmp) / 'active.json'
        state.write_text(json.dumps({'active_profile': 'dev'}), encoding='utf-8')
        self.make_profile(root, 'dev')
        return profile_switch.GatewayProfileManager(
            profile_root=root, state_file=state, hermes_cli='hermes',
            runner=runner, sleep_fn=lambda _: None, status_timeout=0), root, state

    def test_create_uses_hermes_profile_create_and_rejects_wrong_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls=[]
            def run(cmd, **kwargs):
                calls.append(cmd)
                if 'profile' in cmd and 'create' in cmd:
                    self.make_profile(Path(tmp) / 'profiles', 'new-agent')
                return SimpleNamespace(returncode=0, stdout='', stderr='')
            m, root, _ = self.manager(tmp, run)
            denied=m.create_profile('new-agent','new profile',chat_id='-1',user_id=353169388)
            self.assertFalse(denied['ok']); self.assertEqual(calls,[])
            created=m.create_profile('new-agent','new profile',chat_id='-1004478446318',user_id=353169388)
            self.assertTrue(created['ok'],created)
            create_cmd=next(c for c in calls if 'profile' in c and 'create' in c)
            self.assertIn('--clone-from',create_cmd)
            self.assertIn('dev',create_cmd)
            self.assertIn('--no-alias',create_cmd)
            self.assertTrue((root/'new-agent'/'SOUL.md').exists())

    def test_fork_uses_clone_all_so_memory_and_skills_are_included(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls=[]
            def run(cmd, **kwargs):
                calls.append(cmd)
                if 'profile' in cmd and 'create' in cmd:
                    self.make_profile(Path(tmp)/'profiles','forked')
                return SimpleNamespace(returncode=0,stdout='',stderr='')
            m,_,_=self.manager(tmp,run)
            self.make_profile(m.profile_root,'source')
            result=m.fork_profile('source','forked','fork description',chat_id='-1004478446318',user_id=353169388)
            self.assertTrue(result['ok'],result)
            cmd=next(c for c in calls if 'profile' in c and 'create' in c)
            self.assertIn('--clone-all',cmd)
            self.assertIn('--clone-from',cmd)
            self.assertIn('source',cmd)
            self.assertTrue((m.profile_root/'forked'/'memories').exists())

    def test_rename_uses_native_profile_rename_and_retargets_active_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls=[]
            def run(cmd, **kwargs):
                calls.append(cmd)
                if 'profile' in cmd and 'rename' in cmd:
                    (root/'dev').rename(root/'renamed')
                if cmd[0]=='hermes' and 'gateway' in cmd and 'status' in cmd:
                    return SimpleNamespace(returncode=0,stdout='Gateway process running (PID: 8)',stderr='')
                return SimpleNamespace(returncode=0,stdout='SUCCESS',stderr='')
            m,root,state=self.manager(tmp,run)
            with patch('order_assignment.STORE.retarget_profile',return_value=0):
                result=m.rename_profile('dev','renamed',chat_id='-1004478446318',user_id=353169388)
            self.assertTrue(result['ok'],result)
            self.assertIn(['hermes','profile','rename','dev','renamed'],calls)
            self.assertEqual(json.loads(state.read_text(encoding='utf-8'))['active_profile'],'renamed')
            self.assertTrue((root/'renamed'/'SOUL.md').exists())


if __name__ == '__main__':
    unittest.main()
