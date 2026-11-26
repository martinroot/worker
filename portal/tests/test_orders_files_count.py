"""В ленте заказов видно, сколько файлов-материалов привязано к заказу."""
import unittest
from unittest.mock import MagicMock, patch

import orders_page


ORDER = {"number": "1287", "source": "workzilla", "status": "ready",
         "created": "2026-11-18 12:00:00",
         "payload": '{"external_id": "22540696"}', "result": ""}


class FilesCountDataTests(unittest.TestCase):
    def test_files_count_is_returned_for_order(self):
        with patch.object(orders_page, "_заказы_портала",
                          return_value={"1287": dict(ORDER)}), \
             patch.object(orders_page, "_заказы_реестра", return_value={}), \
             patch.object(orders_page, "_счётчик_файлов",
                          return_value={"1287": 3}), \
             patch("pymysql.connect", return_value=MagicMock()):
            заказы, _, _ = orders_page._данные("all")
        self.assertEqual(заказы[0]["files_count"], 3)

    def test_missing_count_is_zero(self):
        with patch.object(orders_page, "_заказы_портала",
                          return_value={"1287": dict(ORDER)}), \
             patch.object(orders_page, "_заказы_реестра", return_value={}), \
             patch.object(orders_page, "_счётчик_файлов", return_value={}), \
             patch("pymysql.connect", return_value=MagicMock()):
            заказы, _, _ = orders_page._данные("all")
        self.assertEqual(заказы[0]["files_count"], 0)


class FilesCountSqlTests(unittest.TestCase):
    def test_counts_only_sent_files(self):
        """Считаем реально доставленные (files_count), а не найденные в ТЗ."""
        cur = MagicMock()
        cur.fetchall.return_value = [{"order_number": "1287", "n": 2}]
        conn = MagicMock()
        conn.cursor.return_value = cur
        with patch.object(orders_page, "_connect_market", return_value=conn):
            orders_page._счётчик_файлов()
        sql = " ".join(cur.execute.call_args[0][0].split())
        self.assertIn("files_count", sql)
        self.assertIn("market_projects", sql)
        self.assertIn("order_number", sql)

    def test_survives_db_error(self):
        with patch.object(orders_page, "_connect_market",
                          side_effect=RuntimeError("no db")):
            self.assertEqual(orders_page._счётчик_файлов(), {})


if __name__ == "__main__":
    unittest.main()