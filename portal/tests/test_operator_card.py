"""Карточка оператора в топике: модель, скиллы, ссылка, ТЗ, оркестрация.

Владелец: «До инициализации агента выводить техническую информацию по заказу
для оператора в топике с закрепом. Модель, скилы, ссылка, тз, оркестрация и т.д.
именно как карточка заголовок».
"""
import unittest

import operator_card


ORDER = {
    "id": 77,
    "source": "workzilla",
    "external_id": "22544469",
    "order_number": "WO-abc123",
    "title": "Создать рекламную листовку",
    "description": "Акция «Чёрная пятница», жёлто-чёрный фон, макет А5.",
    "price": 1000,
    "project_url": "https://client.work-zilla.com/freelancer/22544469",
}

PROFILE = {
    "profile": "ord-wo-ec2aa08d",
    "template": "design",
    "topic_id": 479,
    "model": "openai/gpt-6-luna",
    "skills": ["joblock-active-order", "dogfood", "sandbox-order-delivery",
               "github", "execute-code-authoring"],
    "orchestrator": "@ds_cyber",
}


class CardContentTests(unittest.TestCase):
    def setUp(self):
        self.text = operator_card.build(ORDER, PROFILE)

    def test_has_header_title(self):
        self.assertIn("Заказ", self.text)
        self.assertIn("22544469", self.text)

    def test_shows_model(self):
        self.assertIn("gpt-6-luna", self.text)

    def test_shows_profile_and_template(self):
        self.assertIn("ord-wo-ec2aa08d", self.text)
        self.assertIn("design", self.text)

    def test_shows_link(self):
        """В отличие от сообщения агенту, оператору ссылка нужна."""
        self.assertIn("client.work-zilla.com/freelancer/22544469", self.text)

    def test_shows_brief(self):
        self.assertIn("Чёрная пятница", self.text)

    def test_shows_skills(self):
        self.assertIn("joblock-active-order", self.text)
        self.assertIn("5", self.text)

    def test_shows_orchestrator(self):
        self.assertIn("ds_cyber", self.text)

    def test_shows_budget(self):
        self.assertIn("1000", self.text)

    def test_shows_order_number(self):
        self.assertIn("WO-abc123", self.text)


class OrderingTests(unittest.TestCase):
    """Карточка идёт ПЕРВОЙ — до сообщений агента."""

    def test_card_is_first_message(self):
        self.assertEqual(operator_card.position(), 0)

    def test_card_is_pinned_candidate(self):
        self.assertTrue(operator_card.should_pin())


class LengthTests(unittest.TestCase):
    def test_card_fits_telegram_limit(self):
        long_order = dict(ORDER, description="Я" * 8000,
                          title="О" * 300)
        self.assertLessEqual(len(operator_card.build(long_order, PROFILE)), 4000)

    def test_card_escapes_html(self):
        bad = dict(ORDER, title="<script>x</script>")
        text = operator_card.build(bad, PROFILE)
        self.assertNotIn("<script>", text)

    def test_works_without_profile(self):
        text = operator_card.build(ORDER, {})
        self.assertIn("22544469", text)


if __name__ == "__main__":
    unittest.main()