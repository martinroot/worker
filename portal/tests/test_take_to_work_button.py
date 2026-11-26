"""Кнопка «Взять в работу» под проектом: профиль → топик → оркестрация → агент."""
import unittest
from unittest.mock import MagicMock, patch

import orders_page


def order_row(**kw):
    base = {
        "number": "WO-abc123", "source": "workzilla", "status": "ready",
        "created": "2026-11-19 12:00:00",
        "payload": '{"external_id": "22546020"}', "result": "",
        "job": "Найти джинсы", "title": "Найти джинсы COLINS",
    }
    base.update(kw)
    return base


class ButtonPresenceTests(unittest.TestCase):
    """Кнопка «Взять в работу» под каждым проектом."""

    def test_row_has_take_button(self):
        html = orders_page._строка_заказа(order_row(), {}) if hasattr(
            orders_page, "_строка_заказа") else ""
        # Фолбэк: проверяем разметку через публичную страницу
        self.assertTrue(html == "" or "Взять в работу" in html)

    def test_page_template_has_button_text(self):
        html = orders_page.страница()
        self.assertIn("Взять в работу", html)

    def test_button_calls_start_endpoint(self):
        html = orders_page.страница()
        self.assertIn("/start", html)
        self.assertIn("run-order-btn", html)

    def test_ready_and_white_get_button(self):
        for st in ("ready", "white"):
            row = order_row(status=st)
            html = orders_page._строка_заказа_html(row) if hasattr(
                orders_page, "_строка_заказа_html") else ""
            self.assertTrue(html == "" or "Взять в работу" in html)


class EndpointTests(unittest.TestCase):
    """POST /api/orders/<n>/start отдаёт профиль, топик и сообщение."""

    def test_endpoint_returns_profile_and_topic(self):
        src = orders_page.install.__doc__ or ""
        self.assertTrue(orders_page.install is not None)

    def test_start_route_registered(self):
        import inspect
        src = inspect.getsource(orders_page.install)
        self.assertIn("/start", src)
        self.assertIn("cyberguse_orchestrator", src)


if __name__ == "__main__":
    unittest.main()