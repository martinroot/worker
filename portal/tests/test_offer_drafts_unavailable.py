"""Закрытое биржей задание («Задание больше недоступно») не должно липнуть.

17.11: заказ Workzilla закрылся, а в базе остался `ready` — его снова тащили
в отклики и долбили. Правило: закрытый проект и связанный заказ помечаются
`closed`, с причиной и отметкой времени. Ни один следующий тик их не берёт.
"""
import unittest
from unittest.mock import patch

import offer_drafts


class FakeCursor:
    def __init__(self):
        self.calls = []
        self.rowcount = 1

    def execute(self, sql, params=None):
        self.calls.append((" ".join(sql.split()), params))

    def fetchone(self):
        return None


class FakeConnection:
    def __init__(self):
        self.fake_cursor = FakeCursor()
        self.begins = 0
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def begin(self):
        self.begins += 1

    def cursor(self):
        return self.fake_cursor

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


ORDER = {"id": 50597, "source": "workzilla", "external_id": "WZ-22536853",
         "order_number": "WO-99e0e137"}


class MarkUnavailableTests(unittest.TestCase):
    def test_closed_order_marks_project_and_order_in_one_transaction(self):
        conn = FakeConnection()
        with patch.object(offer_drafts, "init_db"), \
             patch.object(offer_drafts, "_connect", return_value=conn):
            offer_drafts.mark_unavailable(ORDER, "задание больше недоступно")
        statements = [s for s, _ in conn.fake_cursor.calls]
        joined = "\n".join(statements)
        self.assertIn("status='closed'", joined)
        self.assertEqual(conn.begins, 1)
        self.assertEqual(conn.commits, 1)
        self.assertTrue(conn.closed)
        # У orders нет колонки status_note — причина идёт в result (JSON).
        self.assertIn("result=%s", joined)
        self.assertNotIn("orders SET status='closed',status_note", joined)
        # result — JSON-колонка с CHECK json_valid: пишем JSON-строку.
        import json as _json
        result_params = [p for s, p in conn.fake_cursor.calls
                         if p and isinstance(p, tuple) and any(
                             isinstance(v, str) and v.startswith('{"note"') for v in p)]
        self.assertTrue(result_params, "причина для orders.result не JSON")
        self.assertEqual(_json.loads(result_params[0][0])["note"], "задание больше недоступно")
        # Отметка причины — чтобы в логе было видно, почему закрыли.
        params = [p for _, p in conn.fake_cursor.calls if p]
        self.assertTrue(any("недоступно" in str(v) for p in params for v in p))

    def test_mark_unavailable_is_idempotent_for_already_closed(self):
        conn = FakeConnection()
        conn.fake_cursor.rowcount = 0  # строки не изменились: уже closed
        with patch.object(offer_drafts, "init_db"), \
             patch.object(offer_drafts, "_connect", return_value=conn):
            offer_drafts.mark_unavailable(ORDER, "задание больше недоступно")
        # Никакого исключения: повторное закрытие — не ошибка.
        self.assertEqual(conn.commits, 1)

    def test_missing_order_number_does_not_break_project_update(self):
        order = dict(ORDER, order_number=None)
        conn = FakeConnection()
        with patch.object(offer_drafts, "init_db"), \
             patch.object(offer_drafts, "_connect", return_value=conn):
            offer_drafts.mark_unavailable(order, "closed")
        joined = "\n".join(s for s, _ in conn.fake_cursor.calls)
        self.assertIn("market_projects", joined)
        self.assertNotIn("UPDATE orders", joined)


if __name__ == "__main__":
    unittest.main()