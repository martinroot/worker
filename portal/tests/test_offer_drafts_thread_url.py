"""После отклика: ссылка на переписку, скриншот и сохранение URL в БД.

Владелец: «в тг чат после отклика нужно переходить на страницу проекта,
запоминать URL с перепиской в базу и отправлять скриншот нужного отклика +
ссылку».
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
DRAFT = {"id": "e5" * 16, "source": "workzilla", "external_id": "WZ-22536853"}


class ResponseThreadUrlTests(unittest.TestCase):
    def test_thread_url_is_saved_to_project_and_order(self):
        conn = FakeConnection()
        url = "https://client.work-zilla.com/freelancer/22536853"
        with patch.object(offer_drafts, "init_db"), \
             patch.object(offer_drafts, "_connect", return_value=conn):
            offer_drafts.save_response_thread(ORDER, DRAFT, url)
        joined = "\n".join(s for s, _ in conn.fake_cursor.calls)
        self.assertIn("market_projects", joined)
        self.assertEqual(conn.commits, 1)
        params = [p for _, p in conn.fake_cursor.calls if p]
        self.assertTrue(any(url in str(v) for p in params for v in p))

    def test_blank_url_is_not_written(self):
        conn = FakeConnection()
        with patch.object(offer_drafts, "init_db"), \
             patch.object(offer_drafts, "_connect", return_value=conn):
            offer_drafts.save_response_thread(ORDER, DRAFT, "")
        self.assertEqual(conn.fake_cursor.calls, [])
        self.assertEqual(conn.commits, 0)

    def test_non_workzilla_url_is_rejected(self):
        conn = FakeConnection()
        with patch.object(offer_drafts, "init_db"), \
             patch.object(offer_drafts, "_connect", return_value=conn):
            with self.assertRaises(ValueError):
                offer_drafts.save_response_thread(
                    ORDER, DRAFT, "https://kwork.ru/projects/1")
        self.assertEqual(conn.commits, 0)


if __name__ == "__main__":
    unittest.main()