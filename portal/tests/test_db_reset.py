"""TDD: полная очистка воронки с сохранением базы скиллов и профилей."""
import unittest
from unittest import mock

import db_reset


class TestDbReset(unittest.TestCase):
    def test_funnel_tables_included(self):
        self.assertIn('market_projects', db_reset.RESET_TABLES)
        self.assertIn('orders', db_reset.RESET_TABLES)
        self.assertIn('market_bid_drafts', db_reset.RESET_TABLES)

    def test_foundations_preserved(self):
        for t in ('skill_catalog', 'skill_tags', 'profile_templates', 'profile_skills'):
            self.assertNotIn(t, db_reset.RESET_TABLES)

    def test_reset_does_backup_before_delete(self):
        with mock.patch.object(db_reset, 'backup') as bk, \
             mock.patch.object(db_reset, '_connect') as conn:
            cur = conn.return_value.cursor.return_value
            cur.fetchone.return_value = (0,)
            db_reset.reset_funnel()
        bk.assert_called_once()
        self.assertTrue(any('DELETE FROM' in str(c.args[0]) for c in cur.execute.call_args_list))
