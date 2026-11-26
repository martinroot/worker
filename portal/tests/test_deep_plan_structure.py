"""План-ТЗ: заголовки блоков + пункты 1.1 / 1.2, как ТЗ агенту."""
import unittest

import deep_plan


ORDER = {
    "title": "Создать рекламную листовку",
    "description": "Акция «Чёрная пятница», жёлто-чёрный фон, макет А5.",
}


def plan(skills):
    return deep_plan.build(skills=skills, order=ORDER)


class StructureTests(unittest.TestCase):
    def setUp(self):
        self.text = plan(["joblock-active-order", "dogfood",
                          "sandbox-order-delivery", "github"])

    def test_has_header(self):
        self.assertIn("План-ТЗ", self.text)

    def test_has_block_headings(self):
        self.assertIn("Блок 1.", self.text)
        self.assertIn("Блок 7.", self.text)

    def test_has_numbered_subitems(self):
        """1.1, 1.2, 1.3 — как просил владелец."""
        self.assertIn("1.1 ", self.text)
        self.assertIn("1.2 ", self.text)
        self.assertIn("2.1 ", self.text)

    def test_each_block_has_readiness_criterion(self):
        self.assertGreaterEqual(self.text.count("Готово, когда:"), 5)

    def test_shows_skill_per_block(self):
        self.assertIn("joblock-active-order", self.text)

    def test_mentions_customer_brief(self):
        self.assertIn("От заказчика:", self.text)

    def test_mentions_result_expectation(self):
        self.assertIn("Результат:", self.text)


class GapTests(unittest.TestCase):
    def test_missing_skill_is_named_as_gap(self):
        text = plan(["joblock-active-order"])
        self.assertIn("Доработать в профиле:", text)

    def test_empty_skills_is_honest(self):
        text = plan([])
        self.assertIn("нет скиллов", text.lower())

    def test_all_skills_present_has_no_gap_block(self):
        skills = ["joblock-active-order", "operating-picture",
                  "execute-code-authoring", "web-stack-integration-qa",
                  "dogfood", "test-driven-development",
                  "sandbox-order-delivery"]
        text = plan(skills)
        self.assertNotIn("Доработать в профиле:", text)


class LimitsTests(unittest.TestCase):
    def test_plan_fits_telegram_limit(self):
        text = plan(["s%d" % i for i in range(80)])
        self.assertLessEqual(len(text), 4000)

    def test_escapes_html_in_description(self):
        order = dict(ORDER, description="<script>alert(1)</script>")
        text = deep_plan.build(skills=["dogfood"], order=order)
        self.assertNotIn("<script>", text)

    def test_long_description_is_bounded(self):
        order = dict(ORDER, description="Я" * 9000)
        text = deep_plan.build(skills=["dogfood"], order=order)
        self.assertLessEqual(len(text), 4000)


if __name__ == "__main__":
    unittest.main()