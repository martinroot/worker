import json
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

import orders_page


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self.result = None
        self.rowcount = 0

    def execute(self, sql, params=()):
        if sql.startswith("SELECT number,source,status,payload FROM orders"):
            self.result = dict(self.conn.order) if self.conn.order and self.conn.order["number"] == params[0] else None
        elif sql.startswith("SELECT id,status,replied_at") and "FROM market_projects" in sql:
            self.result = dict(self.conn.project) if self.conn.project else None
        elif sql.startswith("UPDATE market_projects"):
            self.conn.project["status"] = "dispatched"
            self.conn.project["status_note"] = params[0]
            self.conn.project["replied_at"] = "now"
            self.conn.writes += 1
            self.rowcount = 1
        elif sql.startswith("UPDATE orders"):
            self.conn.order["status"] = "dispatched"
            self.conn.writes += 1
            self.rowcount = 1
        else:
            raise AssertionError(f"unexpected SQL: {sql}")

    def fetchone(self):
        return self.result

    def close(self):
        pass


class FakeConnection:
    def __init__(self, order_status="ready", project_status="ready"):
        self.order = {
            "number": "WO-42", "source": "workzilla", "status": order_status,
            "payload": json.dumps({"external_id": "12345"}),
        }
        self.project = {
            "id": 7, "status": project_status, "replied_at": None,
            "source": "workzilla", "external_id": "12345", "analysis_json": "{}",
        }
        self.commits = 0
        self.rollbacks = 0
        self.writes = 0

    def begin(self):
        pass

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        pass


class RespondedStatusTests(unittest.TestCase):
    def test_ready_order_row_links_to_internal_detail_page(self):
        order = {
            "number": "WO-42", "source": "workzilla", "url": "", "title": "Test order",
            "kanon": "ready", "портал": "ready", "реестр": "", "amount": 100,
            "created": "2026-11-16", "updated": "", "result": "", "agent": "",
            "target": "", "city": "", "count": 1,
            "pass2": {"score": 80, "verdict": "ready"},
        }
        app = FastAPI()
        orders_page.install(app, lambda: None, lambda: "now")
        with patch.object(orders_page, "_данные", return_value=([order], {"ready": 1}, {"портал": 1, "реестр": 0})):
            response = TestClient(app).get("/orders?state=ready")
        self.assertEqual(response.status_code, 200)
        self.assertIn('href="/orders/WO-42"', response.text)
        self.assertNotIn("mark-responded", response.text)

    def test_detail_page_has_full_brief_status_external_link_and_response_button(self):
        data={"ok":True,"number":"WO-42","source":"workzilla","title":"Тест",
              "description":"Полное техническое задание","url":"https://client.work-zilla.com/freelancer/42",
              "price":100,"order_status":"ready","project_status":"ready","status_note":"",
              "replied_at":None,"kanon":"ready","pass2":{"score":80,"verdict":"ready",
              "risks":["Риск"],"time":"1 ч","cost":100,"plan":["Шаг 1"],"questions":["Вопрос"]}}
        app=FastAPI();orders_page.install(app,lambda:None,lambda:"now")
        with patch.object(orders_page,"order_details",return_value=JSONResponse(data)):
            response=TestClient(app).get("/orders/WO-42")
        self.assertEqual(response.status_code,200)
        for text in ("Полное техническое задание","Статус","ready","Откликнулся","Шаг 1","Вопрос","https://client.work-zilla.com/freelancer/42"):
            self.assertIn(text,response.text)
        self.assertIn('id="markResponded"',response.text)

    def test_freelance_detail_page_shows_platform_metadata_and_market_link(self):
        data={"ok":True,"number":"FR-15628","source":"freelance_ru","external_id":"FR-15628",
              "title":"Тест Freelance","description":"Полное ТЗ","url":"https://freelance.ru/task/view/15628",
              "price":2000,"order_status":"new","project_status":"new","status_note":"",
              "replied_at":None,"kanon":"new","source_details":{"category":"ИИ и Нейросети",
              "deadline":"1 день","experience":"Не важен","replies":3,"views":55,
              "tags":["Дистанционно: Да"],"requirements":["Удобное время: вечер"]},"pass2":None}
        app=FastAPI();orders_page.install(app,lambda:None,lambda:"now")
        with patch.object(orders_page,"order_details",return_value=JSONResponse(data)):
            response=TestClient(app).get("/orders/FR-15628")
        self.assertEqual(response.status_code,200)
        for text in ("Данные площадки","ИИ и Нейросети","1 день","Не важен","Отклики","3","Просмотры","55","Теги","Дистанционно: Да","Условия","Удобное время: вечер","https://freelance.ru/task/view/15628"):
            self.assertIn(text,response.text)

    def test_responded_detail_page_shows_status_without_action_button(self):
        data={"ok":True,"number":"WO-42","source":"workzilla","title":"Тест",
              "description":"Полное техническое задание","url":"","price":100,
              "order_status":"dispatched","project_status":"dispatched","status_note":"Ждём клиента",
              "replied_at":"2026-11-16 19:00:00","kanon":"responded","pass2":None}
        app=FastAPI();orders_page.install(app,lambda:None,lambda:"now")
        with patch.object(orders_page,"order_details",return_value=JSONResponse(data)):
            response=TestClient(app).get("/orders/WO-42")
        self.assertEqual(response.status_code,200)
        self.assertIn("Откликнулся",response.text)
        self.assertNotIn("mark-responded",response.text)

    def test_marking_ready_order_moves_both_db_statuses_to_dispatched(self):
        conn = FakeConnection()
        app = FastAPI()
        orders_page.install(app, lambda: conn, lambda: "now")
        response = TestClient(app).post("/api/orders/WO-42/responded")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "dispatched")
        self.assertEqual(conn.order["status"], "dispatched")
        self.assertEqual(conn.project["status"], "dispatched")
        self.assertEqual(conn.commits, 1)

    def test_repeat_click_is_idempotent(self):
        conn = FakeConnection()
        app = FastAPI()
        orders_page.install(app, lambda: conn, lambda: "now")
        client = TestClient(app)
        first = client.post("/api/orders/WO-42/responded")
        writes_after_first = conn.writes
        second = client.post("/api/orders/WO-42/responded")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()["already"])
        self.assertEqual(conn.writes, writes_after_first)

    def test_non_ready_order_cannot_be_marked_responded(self):
        conn = FakeConnection(order_status="needinfo", project_status="white")
        app = FastAPI()
        orders_page.install(app, lambda: conn, lambda: "now")
        response = TestClient(app).post("/api/orders/WO-42/responded")
        self.assertEqual(response.status_code, 409)
        self.assertNotEqual(conn.order["status"], "dispatched")
        self.assertEqual(conn.commits, 0)
        self.assertEqual(conn.rollbacks, 1)


if __name__ == "__main__":
    unittest.main()
