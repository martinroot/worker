"""`active_profile` не должен падать из-за состояния удалённого профиля."""
import json
import unittest
from unittest.mock import MagicMock, patch

import profile_switch


def manager_with(profiles, *, state=None, running=()):
    m = profile_switch.GatewayProfileManager.__new__(profile_switch.GatewayProfileManager)
    m.profile_root = MagicMock()
    m.state_file = MagicMock()
    m.state_file.is_file.return_value = state is not None
    m.state_file.read_text.return_value = json.dumps(state or {})
    m._gateway_running = lambda name: name in running
    m.profiles = lambda: [{"name": n} for n in profiles]
    return m


class ActiveProfileRecovery(unittest.TestCase):
    def test_stale_state_file_heals_to_slug(self):
        m = manager_with(["slug", "dev"], state={"active_profile": "ord-smk-gone"})
        saved = {}
        m._save_active = lambda name: saved.setdefault("name", name)
        self.assertEqual(m.active_profile(), "slug")
        self.assertEqual(saved.get("name"), "slug")

    def test_falls_back_to_first_when_no_slug(self):
        m = manager_with(["dev", "text"], state={"active_profile": "ord-x"})
        m._save_active = lambda name: None
        self.assertEqual(m.active_profile(), "dev")

    def test_running_profile_beats_stale_state(self):
        """Главный баг: файл говорит slug, а реально запущен default."""
        m = manager_with(["slug", "default"], state={"active_profile": "slug"},
                         running=("default",))
        saved = {}
        m._save_active = lambda name: saved.setdefault("name", name)
        self.assertEqual(m.active_profile(), "default")
        self.assertEqual(saved.get("name"), "default")

    def test_valid_state_still_wins_when_nothing_running(self):
        m = manager_with(["slug", "dev"], state={"active_profile": "dev"})
        m._save_active = lambda name: None
        self.assertEqual(m.active_profile(), "dev")

    def test_single_running_profile_still_wins(self):
        m = manager_with(["slug", "dev"], state=None, running=("dev",))
        m._save_active = lambda name: None
        self.assertEqual(m.active_profile(), "dev")

    def test_ambiguous_running_profiles_still_refuse(self):
        m = manager_with(["slug", "dev"], state=None, running=("slug", "dev"))
        with self.assertRaises(RuntimeError):
            m.active_profile()


if __name__ == "__main__":
    unittest.main()