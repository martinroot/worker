"""TDD: согласованность ТГ-меню, активного профиля и топиков."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import profile_switch
import tg_bot


class TestMenuCoherence(unittest.TestCase):
    def test_01_menu_shows_routed_profile_not_service(self):
        """Активный профиль в техменю = профиль маршрута, не slug."""
        with patch.object(profile_switch.MANAGER, 'active_profile', return_value='video-shorts'):
            _, kb = tg_bot._меню_техники()
        active_btn = [b[0]['text'] for b in kb['inline_keyboard']
                      if b[0]['callback_data'] == 'menu:active']
        self.assertEqual(len(active_btn), 1)
        self.assertIn('video-shorts', active_btn[0])
        self.assertNotIn('slug', active_btn[0])

    def test_02_real_profiles_no_stale_bundle(self):
        """В каталоге нет профилей-мусора с 68 скиллами (flyer-blackfriday)."""
        rows = tg_bot.real_profiles()
        names = {r['name'] for r in rows}
        self.assertIn('video-shorts', names)
        self.assertIn('pdf-edit-pro', names)
        self.assertIn('empty', names)
        for r in rows:
            self.assertLess(int(r.get('skills') or 0), 20,
                            f"{r['name']}: {r['skills']} скиллов — мусор")

    def test_03_three_key_profiles_in_catalog(self):
        rows = {r['name']: r for r in tg_bot.real_profiles()}
        self.assertEqual(int(rows['empty']['skills']), 1)
        self.assertEqual(int(rows['video-shorts']['skills']), 8)
        self.assertEqual(int(rows['pdf-edit-pro']['skills']), 5)


if __name__ == '__main__':
    unittest.main()
