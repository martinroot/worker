import datetime
import json
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

import dashboard


class FakeCursor:
    def __init__(self):
        self.sql = ""

    def execute(self, sql, *_args):
        self.sql = sql

    def fetchall(self):
        if "FROM orders GROUP BY status" in self.sql:
            return [("done", 1), ("needinfo", 1)]
        if "FROM orders GROUP BY source" in self.sql:
            return [("workzilla", 2)]
        if "FROM market_projects GROUP BY source" in self.sql:
            return [("sandbox", 34)]
        if "FROM market_projects GROUP BY status" in self.sql:
            return [("new", 33), ("dispatched", 1)]
        if "FROM tasks GROUP BY status" in self.sql:
            return [("todo", 1)]
        if "FROM orders ORDER BY id DESC" in self.sql:
            payload = json.dumps({
                "external_id": "WZ-42",
                "title": "Project <script>alert(1)</script>",
                "description": "Description <img src=x onerror=alert(1)>",
                "price": 500,
            })
            if "payload" in self.sql:
                return [(
                    "WO-42", "workzilla", "copy", "A42", 500, "needinfo",
                    datetime.datetime(2026, 10, 20, 12, 0), payload,
                    "waiting for customer", "client-name",
                )]
            return [("WO-42", "workzilla", "copy", "A42", 500, "needinfo", datetime.datetime(2026, 10, 20, 12, 0))]
        return []

    def close(self):
        pass


class FakeConnection:
    def cursor(self, *_args):
        return FakeCursor()

    def close(self):
        pass


class FakeStatusCursor:
    def __init__(self, connection):
        self.connection = connection
        self.rowcount = 0
        self.params = ()
        self.sql = ""

    def execute(self, sql, params=()):
        self.sql = sql
        self.params = params
        if sql.startswith("UPDATE orders SET status="):
            self.connection.status = params[0]
            self.rowcount = 1

    def fetchone(self):
        if self.sql.startswith("SELECT status FROM orders"):
            return (self.connection.status,)
        return None

    def close(self):
        pass


class FakeStatusConnection:
    def __init__(self):
        self.status = "needinfo"

    def cursor(self, *_args):
        return FakeStatusCursor(self)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


class DashboardProjectTests(unittest.TestCase):
    def test_order_title_opens_safe_details_with_workflow_status(self):
        app = FastAPI()
        dashboard.install(app, lambda: FakeConnection(), lambda: "2026-10-20 12:00:00")

        response = TestClient(app).get("/dashboard")

        self.assertEqual(response.status_code, 200)
        self.assertIn("JobLock · проекты", response.text)
        self.assertNotIn("Воронка заказов", response.text)
        self.assertIn("Project &lt;script&gt;alert(1)&lt;/script&gt;", response.text)
        self.assertIn("<details", response.text)
        self.assertIn("Description &lt;img src=x onerror=alert(1)&gt;", response.text)
        self.assertIn("Ждём клиента", response.text)
        self.assertIn("waiting for customer", response.text)
        self.assertIn("<select class=\"order-status\"", response.text)
        self.assertNotIn("<script>alert(1)</script>", response.text)
        self.assertNotIn("<img src=x onerror=alert(1)>", response.text)

    def test_status_choice_updates_only_the_selected_order(self):
        app = FastAPI()
        connection = FakeStatusConnection()
        dashboard.install(app, lambda: connection, lambda: "2026-10-20 12:00:00")

        response = TestClient(app).patch(
            "/api/dashboard/orders/WO-42/status", json={"status": "blocked"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"ok": True, "number": "WO-42", "status": "blocked"})
        self.assertEqual(connection.status, "blocked")


if __name__ == "__main__":
    unittest.main()
