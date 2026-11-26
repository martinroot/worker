"""Финальная проверка изоляции трёх профилей JobLock."""
import os
import re
import unittest
from pathlib import Path

import yaml

HOMES = Path(r'C:\Users\Administrator\AppData\Local\hermes\profiles')
SLUG_CFG = HOMES / 'slug' / 'config.yaml'

EXPECTED = {
    'empty': {'joblock-order-playbook'},
    'video-shorts': {
        'short-video-editor', 'short-video-generators',
        'short-video-pipeline-view', 'short-video-scriptwriter',
        'short-video-workflow', 'joblock-order-playbook',
        'free-stock-footage-sourcing', 'russian-voiceover-karaoke',
    },
    'pdf-edit-pro': {
        'pdf', 'pdf-edit-workflow',
        'joblock-active-order', 'sandbox-order-delivery',
        'joblock-order-playbook',
    },
}


def _skill_names(profile):
    root = HOMES / profile / 'skills'
    if not root.is_dir():
        return set()
    return {p.parent.name for p in root.rglob('SKILL.md')
            if '.archive' not in p.parts}


class TestProfileIsolationFinal(unittest.TestCase):
    def test_01_only_expected_skills(self):
        for profile, expected in EXPECTED.items():
            with self.subTest(profile=profile):
                actual = _skill_names(profile)
                self.assertEqual(actual, expected,
                                 f'{profile}: лишние={sorted(actual - expected)}, '
                                 f'недостающие={sorted(expected - actual)}')

    def test_02_no_cross_profile_skill_leak(self):
        """Ни в одном профиле нет скиллов, принадлежащих другому."""
        for prof in EXPECTED:
            skills = _skill_names(prof)
            for other, other_skills in EXPECTED.items():
                if other == prof:
                    continue
                with self.subTest(profile=prof, other=other):
                    leaked = skills & (other_skills - EXPECTED[prof])
                    self.assertFalse(leaked,
                                     f'{prof} видит скиллы {other}: {sorted(leaked)}')

    def test_03_soul_is_role_specific(self):
        for prof in EXPECTED:
            with self.subTest(profile=prof):
                soul = (HOMES / prof / 'SOUL.md').read_text(encoding='utf-8')
                self.assertNotIn('воркер-парсер', soul.lower(),
                                 f'{prof}: SOUL.md — копия парсера')
                self.assertNotIn('200 проектов/день', soul)

    def test_04_memories_not_copied_from_template(self):
        for prof in ('empty', 'video-shorts'):
            with self.subTest(profile=prof):
                mem = HOMES / prof / 'memories' / 'MEMORY.md'
                if mem.exists():
                    text = mem.read_text(encoding='utf-8')
                    self.assertNotIn('maximhot', text,
                                     f'{prof}: память от шаблона')
                    self.assertNotIn('UTF-8 curl pitfall', text)

    def test_05_routes_pinned(self):
        cfg = yaml.safe_load(SLUG_CFG.read_text(encoding='utf-8'))
        routes = cfg['gateway']['profile_routes']
        by_thread = {r.get('thread_id'): r['profile'] for r in routes
                     if r.get('thread_id')}
        self.assertEqual(by_thread.get('764'), 'pdf-edit-pro')
        self.assertEqual(by_thread.get('641'), 'video-shorts')
        self.assertTrue(cfg['gateway']['multiplex_profiles'])

    def test_06_no_foreign_sessions_in_clean_profiles(self):
        import sqlite3
        for prof in ('empty', 'video-shorts'):
            with self.subTest(profile=prof):
                db = HOMES / prof / 'state.db'
                c = sqlite3.connect(db)
                n = c.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]
                c.close()
                self.assertEqual(n, 0, f'{prof}: {n} чужих сессий')


if __name__ == '__main__':
    unittest.main()
