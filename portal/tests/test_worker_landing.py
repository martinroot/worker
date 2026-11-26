"""The public Worker.Skin landing is clear, responsive, and locally self-contained."""
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parents[2] / "worker"


class WorkerLandingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (SITE / "index.html").read_text(encoding="utf-8")

    def test_landing_describes_all_seven_requested_modules(self):
        for module in (
            "antidetect", "sandbox", "intake", "communication",
            "dagi", "orchestration", "delivery",
        ):
            with self.subTest(module=module):
                self.assertIn(f'data-module="{module}"', self.html)

    def test_complex_demo_orders_are_randomized_and_exchange_free(self):
        for phrase in ("WordPress", "Фирменный стиль", "исследование рынка", "data-demo-order", "randomizeOrders", 'id="demoSelection"'):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase.lower(), self.html.lower())
        for exchange in ("Fiverr", "Kwork", "Workzilla", "Insolvo", "marketplace"):
            with self.subTest(exchange=exchange):
                self.assertNotIn(exchange.lower(), self.html.lower())
        self.assertIn("демо-сценарии", self.html.lower())

    def test_hero_labels_combined_flow_as_target_not_live(self):
        self.assertIn("Контур одного проекта", self.html)
        self.assertIn("MODEL", self.html)
        self.assertNotIn("единый контур", self.html.lower())

    def test_live_dashboard_has_module_status_activity_filters_and_ops_links(self):
        for token in (
            'id="activity"', 'id="moduleStatusGrid"', 'id="activityFeed"',
            'id="refreshStatus"', '/worker/api/status', 'data-activity-filter="all"',
            'data-activity-filter="online"', 'data-activity-filter="partial"',
            'href="/portal/templates"', 'href="/portal/execution"', 'href="/portal/log_v2"',
        ):
            with self.subTest(token=token):
                self.assertIn(token, self.html)

    def test_live_dashboard_filters_current_module_status_not_marketplace_logs(self):
        self.assertIn("labels", self.html)
        self.assertIn("Текущий снимок состояния", self.html)
        self.assertNotIn("last_seen", self.html)

    def test_public_activity_discloses_redaction(self):
        self.assertIn("без названий, ID, ТЗ и сообщений", self.html)
        self.assertIn("aria-live=\"polite\"", self.html)

    def test_bootstrap_6_alpha_is_pinned_and_locally_served(self):
        self.assertIn("bootstrap-6.0.0-alpha.1.min.css", self.html)
        self.assertTrue((SITE / "bootstrap-6.0.0-alpha.1.min.css").is_file())
        self.assertIn("alpha", self.html.lower())

    def test_navigation_and_cta_use_real_page_anchors(self):
        for fragment in ("#demo-orders", "#modules", "#workflow"):
            self.assertIn(f'href="{fragment}"', self.html)
            self.assertIn(f'id="{fragment[1:]}"', self.html)
        self.assertIn('href="/portal/execution"', self.html)

    def test_bootstrap_alpha_has_explicit_portal_desktop_grids(self):
        self.assertIn(".hero-grid{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,.85fr)", self.html)
        self.assertIn(".modules-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))", self.html)

    def test_mobile_bootstrap_rows_are_contained_by_container_gutters(self):
        self.assertIn(".container-xxl{max-width:1240px;width:calc(100% - 48px);margin-inline:auto}", self.html)
        self.assertIn("@media(max-width:420px)", self.html)

    def test_responsive_and_accessible_basics_are_present(self):
        self.assertIn('name="viewport"', self.html)
        self.assertIn('lang="ru"', self.html)
        self.assertIn("prefers-reduced-motion", self.html)
        self.assertIn("@media", self.html)


if __name__ == "__main__":
    unittest.main()
