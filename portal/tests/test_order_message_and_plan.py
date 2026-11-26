"""Правила исполнения заказа: сообщение агенту и глубокий план по скиллам."""
from __future__ import annotations

import unittest

import deep_plan
import order_message


ORDER = {
    "id": 9, "source": "workzilla", "external_id": "22545573",
    "title": "Создание таблицы в PowerPoint",
    "description": "Сделать из картинок редактируемую таблицу, 2 слайда.",
    "price": 250,
    "project_url": "https://client.work-zilla.com/freelancer/22545573",
    "order_number": "WO-abc",
}


class NoLinkTests(unittest.TestCase):
    """Ссылку на биржу в топик не шлём: агенту она не нужна."""

    def test_message_has_no_broker_link(self):
        text = order_message.build(ORDER, profile="ord-x")
        self.assertNotIn("client.work-zilla.com", text)
        self.assertNotIn("🔗", text)

    def test_message_has_order_and_profile(self):
        text = order_message.build(ORDER, profile="ord-x")
        self.assertIn("22545573", text)
        self.assertIn("ord-x", text)
        self.assertIn("PowerPoint", text)


class NoClevernessTests(unittest.TestCase):
    """Агент должен выполнять заказ, а не рассуждать."""

    def test_message_orders_execution(self):
        text = order_message.build(ORDER, profile="ord-x")
        low = text.lower()
        self.assertIn("выполн", low)
        self.assertIn("не рассуждай", low)

    def test_message_forbids_site_lore(self):
        text = order_message.build(ORDER, profile="ord-x")
        low = text.lower()
        self.assertIn("не ссылайся", low)


class FileTests(unittest.TestCase):
    """Материалы уходят в ТОТ ЖЕ топик, что и заказ."""

    def test_files_are_listed_for_sending(self):
        files = [{"name": "a.png", "path": "/tmp/a.png", "size": 10}]
        items = order_message.split_files(files)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["name"], "a.png")

    def test_files_without_path_are_skipped(self):
        files = [{"name": "b.png", "url": "https://x/b.png", "size": 3}]
        self.assertEqual(order_message.split_files(files), [])

    def test_plain_string_paths_accepted(self):
        items = order_message.split_files(["/tmp/c.pdf"])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["name"], "c.pdf")

    def test_message_mentions_file_count(self):
        text = order_message.build(ORDER, profile="ord-x",
                                   files=[{"name": "a.png", "path": "/tmp/a.png"}])
        self.assertIn("1", text)


class DeepPlanTests(unittest.TestCase):
    """Глубокий план: какие скиллы что делают и как проверяем."""

    def test_plan_names_skills_per_stage(self):
        skills = ["joblock-active-order", "web-stack-integration-qa",
                  "dogfood", "github", "test-driven-development"]
        text = deep_plan.build(skills=skills, order=ORDER)
        self.assertIn("joblock-active-order", text)
        self.assertIn("dogfood", text)

    def test_plan_has_stages_and_checks(self):
        text = deep_plan.build(skills=["dev", "test-driven-development"], order=ORDER)
        self.assertIn("Проверка", text)

    def test_plan_says_which_skill_to_develop(self):
        """Владелец просил: какие скилы разработать, проверить."""
        text = deep_plan.build(skills=[], order=ORDER)
        low = text.lower()
        self.assertIn("доукомплект", low)

    def test_plan_is_bounded(self):
        text = deep_plan.build(skills=["s%d" % i for i in range(80)], order=ORDER)
        self.assertLessEqual(len(text), 4000)

    def test_plan_escapes_html(self):
        text = deep_plan.build(skills=["<b>x</b>"], order=ORDER)
        self.assertNotIn("<b>x</b>", text)

    def test_plan_without_skills_is_honest(self):
        text = deep_plan.build(skills=[], order=ORDER)
        self.assertIn("скилл", text.lower())


if __name__ == "__main__":
    unittest.main()