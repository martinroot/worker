import unittest

import mll_filter


class Cursor:
    rowcount = 94

    def execute(self, sql, params=()):
        self.sql = sql
        self.params = params


class DuplicateOrderStatusSyncTests(unittest.TestCase):
    def test_market_project_duplicates_are_mirrored_to_unprocessed_orders(self):
        cursor=Cursor()
        changed=mll_filter._синхронизировать_дубли_заказов(cursor)
        self.assertEqual(changed,94)
        self.assertIn("JOIN market_projects",cursor.sql)
        self.assertIn("mp.status='dublicate'",cursor.sql)
        self.assertIn("o.status IN ('new','white','black')",cursor.sql)


if __name__=='__main__': unittest.main()
