import os
"""Полные QA-тесты JobLock + Jobsy интеграции.

Покрывают:
  * Портал: /api/collector-log (статус сборщиков, ошибки, хронология)
  * Портал: /api/orders (заказы бирж)
  * Jobsy через прокси: /jobsy/api/templates, /jobsy/api/orders
  * Jobsy: создание заказа → назначение шаблона → запуск агента (ошибка Dagi — ожидаема)
  * Отказоустойчивость: jobsy недоступен → 502
"""
from __future__ import annotations

import base64
import json
import shutil
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

PORTAL = "http://195.63.128.99:8080/portal"
JOBSY = "http://127.0.0.1:8000"


def _auth_header() -> dict:
    token = base64.b64encode(("admin:" + os.environ.get("JOBLOCK_PORTAL_BASIC_PASSWORD", "")).encode()).decode()
    return {"Authorization": f"Basic {token}"}


def http_get(url, timeout=10, as_json=True):
    req = Request(url, method="GET", headers=_auth_header())
    with urlopen(req, timeout=timeout) as r:
        body = r.read().decode("utf-8")
        if as_json:
            return r.status, json.loads(body)
        return r.status, body


def http_post(url, body=None, timeout=10):
    data = None
    headers = {"Content-Type": "application/json", **_auth_header()}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = Request(url, data=data, headers=headers, method="POST")
    with urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def http_post_expect_error(url, body=None, timeout=10):
    """Отправляет POST и возвращает (status, body_text) даже при HTTP-ошибке."""
    data = None
    headers = {"Content-Type": "application/json", **_auth_header()}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = Request(url, data=data, headers=headers, method="POST")
    try:
        with urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8")
    except HTTPError as e:
        return e.code, e.read().decode("utf-8")


class PortalCollectorLogTests(unittest.TestCase):
    """Лог сборщиков: структура, статусы, ошибки."""

    def test_collector_log_structure(self):
        status, data = http_get(f"{PORTAL}/api/collector-log")
        self.assertEqual(status, 200)
        self.assertTrue(data.get("ok"))
        for key in ("wz_entries", "wz_pull_alive", "parser_alive", "records",
                     "feeds", "logs", "собран_в"):
            self.assertIn(key, data, f"ключ {key} отсутствует")
        self.assertIsInstance(data["wz_entries"], int)
        self.assertIsInstance(data["wz_pull_alive"], bool)
        self.assertIsInstance(data["parser_alive"], bool)
        self.assertIsInstance(data["records"], list)
        self.assertIsInstance(data["feeds"], list)
        self.assertIsInstance(data["logs"], dict)
        for src in ("workzilla", "kwork", "insolvo", "sandbox"):
            self.assertIn(src, data["logs"], f"источник {src} отсутствует в логах")

    def test_collector_log_records_have_fields(self):
        _, data = http_get(f"{PORTAL}/api/collector-log")
        if data["records"]:
            rec = data["records"][0]
            for field in ("wid", "status", "fetched_at", "error", "messages", "title"):
                self.assertIn(field, rec)

    def test_feeds_have_required_fields(self):
        _, data = http_get(f"{PORTAL}/api/collector-log")
        for feed in data["feeds"]:
            for field in ("источник", "статус", "last_seen", "cards", "error"):
                self.assertIn(field, feed)


class PortalOrdersTests(unittest.TestCase):
    """Заказы портала: структура и статусы."""

    def test_api_orders_structure(self):
        status, data = http_get(f"{PORTAL}/api/orders")
        self.assertEqual(status, 200)
        self.assertIn("count", data)
        self.assertIn("counters", data)
        self.assertIn("orders", data)
        self.assertIsInstance(data["orders"], list)

    def test_orders_have_required_fields(self):
        _, data = http_get(f"{PORTAL}/api/orders")
        for o in data["orders"][:5]:
            # orders_view возвращает поля из wz_cache: exchange, wid, url, и т.д.
            for field in ("number", "exchange", "wid", "url"):
                self.assertIn(field, o, f"поле {field} отсутствует в заказе {o.get('number')}")


class JobsyProxyTests(unittest.TestCase):
    """Jobsy API через портальный прокси /jobsy/*."""

    def test_jobsy_templates_via_proxy(self):
        status, data = http_get(f"{PORTAL}/jobsy/api/templates")
        self.assertEqual(status, 200)
        self.assertIn("templates", data)
        slugs = {t["slug"] for t in data["templates"]}
        for expected in ("copywriter", "developer", "seo-site-text"):
            self.assertIn(expected, slugs, f"шаблон {expected} отсутствует")

    def test_jobsy_template_fields(self):
        _, data = http_get(f"{PORTAL}/jobsy/api/templates")
        for t in data["templates"]:
            for field in ("id", "name", "slug", "title", "category", "description",
                          "price_rub", "unit", "margin", "system_prompt", "inputs",
                          "optional", "tools", "skills"):
                self.assertIn(field, t, f"поле {field} отсутствует в шаблоне {t.get('slug')}")

    def test_jobsy_orders_via_proxy(self):
        status, data = http_get(f"{PORTAL}/jobsy/api/orders")
        self.assertEqual(status, 200)
        self.assertIn("orders", data)
        self.assertIsInstance(data["orders"], list)

    def test_jobsy_not_available_returns_502(self):
        try:
            status, _ = http_get(f"{JOBSY}/api/templates", timeout=3)
            jobsy_up = status == 200
        except Exception:
            jobsy_up = False
        if jobsy_up:
            self.skipTest("jobsy запущен, 502 не проверить")
        else:
            status, data = http_get(f"{PORTAL}/jobsy/api/templates", timeout=5)
            self.assertEqual(status, 502)
            self.assertFalse(data.get("ok", True))


class OrderToTemplateFlowTests(unittest.TestCase):
    """Поток: создание заказа → назначение шаблона → запуск агента."""

    def setUp(self):
        self.created_order = None

    def tearDown(self):
        if not self.created_order:
            return
        folder = Path("C:/var/lib/jobsy/data/orders") / self.created_order
        order_file = folder / "order.json"
        if order_file.exists():
            try:
                order = json.loads(order_file.read_text(encoding="utf-8"))
                if str(order.get("title", "")).startswith("QA "):
                    shutil.rmtree(folder)
            except (OSError, ValueError):
                pass

    def test_create_order(self):
        status, data = http_post(f"{JOBSY}/api/orders", {
            "slug": "copywriter",
            "title": "QA тест заказа",
            "description": "Написать текст для лендинга",
            "price_rub": 100,
        })
        self.assertEqual(status, 200)
        self.assertTrue(data.get("ok"))
        order = data["order"]
        self.assertIn("number", order)
        self.assertEqual(order["slug"], "copywriter")
        self.assertEqual(order["status"], "new")
        self.created_order = order["number"]

    def test_assign_template_to_order(self):
        status, data = http_post(f"{JOBSY}/api/orders", {
            "slug": "seo-site-text",
            "title": "QA назначение шаблона",
            "description": "SEO-текст",
            "price_rub": 200,
        })
        self.assertEqual(status, 200)
        number = data["order"]["number"]
        self.created_order = number

        status, data = http_post(f"{JOBSY}/api/orders/{number}/assign", {
            "agent_id": "developer",
            "agent_name": "Разработчик",
        })
        self.assertEqual(status, 200)
        self.assertTrue(data.get("ok"))
        self.assertEqual(data["order"]["agent_id"], "developer")
        self.assertEqual(data["order"]["status"], "assigned")
        self.created_order = number

    def test_start_agent_returns_dagi_error_expected(self):
        """Без Dagi core (:8791) start должен вернуть ошибку — это ожидаемо."""
        status, data = http_post(f"{JOBSY}/api/orders", {
            "slug": "copywriter",
            "title": "QA старт агента",
            "description": "Тест",
            "price_rub": 50,
        })
        self.assertEqual(status, 200)
        number = data["order"]["number"]
        self.created_order = number

        http_post(f"{JOBSY}/api/orders/{number}/assign", {
            "agent_id": "copywriter", "agent_name": "Копирайтер",
        })

        status, body = http_post_expect_error(f"{JOBSY}/api/orders/{number}/start")
        self.assertEqual(status, 503,
                         f"ожидалась ошибка 503 (нет Dagi), получено {status}: {body[:200]}")
        self.assertIn("Dagi core unavailable", body)
        read_status, snapshot = http_get(f"{JOBSY}/api/orders/{number}")
        self.assertEqual(read_status, 200)
        self.assertEqual(snapshot["order"]["status"], "failed")
        self.assertIn("Dagi core unavailable", snapshot["order"].get("error", ""))
        self.created_order = number

    def test_order_state_endpoint(self):
        status, data = http_post(f"{JOBSY}/api/orders", {
            "slug": "developer",
            "title": "QA состояние заказа",
            "description": "Код",
            "price_rub": 300,
        })
        self.assertEqual(status, 200)
        number = data["order"]["number"]
        self.created_order = number

        status, data = http_get(f"{JOBSY}/api/orders/{number}")
        self.assertEqual(status, 200)
        # jobsy возвращает chat history с полем number внутри или на верхнем уровне
        self.assertTrue(
            data.get("number") == number or data.get("order", {}).get("number") == number,
            f"номер заказа {number} не найден в ответе: {list(data.keys()) if isinstance(data, dict) else type(data)}",
        )
        for field in ("messages", "events", "artifacts"):
            self.assertIsInstance(data.get(field), list, f"{field} должен быть списком для истории чата")
        self.created_order = number


class PortalPageTests(unittest.TestCase):
    """HTML-страницы портала содержат новые разделы."""

    def test_main_page_has_menu(self):
        status, html = http_get(f"{PORTAL}/", as_json=False)
        self.assertEqual(status, 200)
        for item in ("Заказы", "Лог", "Шаблоны", "Исполнение заказов"):
            self.assertIn(item, html, f"пункт меню {item} отсутствует на странице")
        self.assertIn('href="templates"', html)
        self.assertIn('href="execution"', html)
        self.assertNotIn("execCreateBtn", html, "форма исполнения должна быть на отдельной странице")
        self.assertNotIn("template-card", html, "каталог шаблонов должен быть на отдельной странице")

    def test_collector_page_accessible(self):
        status, html = http_get(f"{PORTAL}/collector", as_json=False)
        self.assertEqual(status, 200)
        self.assertIn("Лог сборщиков", html)
        self.assertIn("Сборщик Workzilla", html)
        self.assertIn("Парсер бирж", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
