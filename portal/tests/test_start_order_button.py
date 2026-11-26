"""Тесты кнопки «Выполнить»: профиль из шаблона → отправка в топик → план."""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

import planner_layer
import start_order


ORDER = {
    "id": 42,
    "source": "workzilla",
    "external_id": "22542454",
    "order_number": "WO-abc123",
    "title": "Рекламная листовка",
    "description": "Нужна листовка А5 в жёлто-чёрной гамме.",
    "price": 1500,
    "project_url": "https://client.work-zilla.com/freelancer/22542454",
}


class StartOrderPayloadTests(unittest.TestCase):
    def test_payload_has_order_files_and_plan(self):
        payload = start_order.build_payload(
            ORDER,
            evaluation={"score": 88, "scam": 5, "agentic": 80},
            files=[{"name": "brief.pdf", "path": "/tmp/brief.pdf", "size": 100}],
        )
        self.assertEqual(payload["source"], "workzilla")
        self.assertEqual(payload["external_id"], "22542454")
        self.assertEqual(payload["title"], "Рекламная листовка")
        self.assertIn("жёлто-чёрной", payload["description"])
        self.assertEqual(len(payload["files"]), 1)
        self.assertIn("score", payload["evaluation"])

    def test_payload_without_files_is_valid(self):
        payload = start_order.build_payload(ORDER, evaluation=None, files=[])
        self.assertEqual(payload["files"], [])
        self.assertIsNone(payload["evaluation"])

    def test_payload_requires_description(self):
        broken = dict(ORDER, description="  ")
        with self.assertRaises(ValueError):
            start_order.build_payload(broken, evaluation=None, files=[])


class StartOrderDispatchTests(unittest.TestCase):
    def test_creates_profile_switches_then_orchestrates(self):
        calls = []
        with patch.object(start_order.order_profiles, "provision",
                          side_effect=lambda order_arg, template_arg, **k: calls.append("profile")
                          or {"ok": True, "profile": "wo-abc123"}), \
             patch.object(start_order.profile_switch.MANAGER, "switch",
                          side_effect=lambda *a, **k: calls.append("switch")
                          or {"ok": True}), \
             patch("cyberguse_orchestrator.run_sync",
                   side_effect=lambda *a, **k: calls.append("orchestrate")
                   or {"ok": True, "topic_id": 764, "profile": "wo-abc123"}):
            result = start_order.dispatch(ORDER, template="design",
                                          chat_id=-100777, thread_id=7)
        self.assertTrue(result["ok"])
        # Порядок важен: изоляция — сначала переключить шлюз, потом писать в топик.
        self.assertEqual(calls, ["profile", "switch", "orchestrate"])
        self.assertEqual(result["topic_id"], 764)

    def test_profile_failure_stops_dispatch(self):
        with patch.object(start_order.order_profiles, "provision",
                          return_value={"ok": False, "message": "нет ТЗ"}), \
             patch.object(start_order.profile_switch.MANAGER, "switch", return_value={"ok": True}), \
             patch.object(start_order, "telega_post_order") as post:
            result = start_order.dispatch(ORDER, template="x", chat_id=1, thread_id=2)
        self.assertFalse(result["ok"])
        post.assert_not_called()

    def test_orchestrator_failure_is_reported(self):
        with patch.object(start_order.order_profiles, "provision",
                          return_value={"ok": True, "profile": "p1"}), \
             patch.object(start_order.profile_switch.MANAGER, "switch",
                          return_value={"ok": True}), \
             patch("cyberguse_orchestrator.run_sync",
                   return_value={"ok": False, "error": "topic not found"}):
            result = start_order.dispatch(ORDER, template="x",
                                          chat_id=1, thread_id=2)
        self.assertFalse(result["ok"])
        self.assertIn("topic", result.get("error", ""))

class PlannerLayerTests(unittest.TestCase):
    def test_plan_uses_agent_skills(self):
        plan = planner_layer.build_plan(
            skills=["joblock-active-order", "web-stack-integration-qa", "github"],
            order={"title": "Листовка", "description": "А5"},
        )
        text = json.dumps(plan, ensure_ascii=False).lower()
        self.assertIn("joblock-active-order", text)
        self.assertEqual(plan["steps"][0]["n"], 1)

    def test_plan_steps_are_numbered(self):
        plan = planner_layer.build_plan(skills=["a", "b"], order={"title": "t", "description": "d"})
        numbers = [s["n"] for s in plan["steps"]]
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)))

    def test_plan_handles_no_skills(self):
        """Без скиллов остаётся один честный общий шаг, а не пустой план."""
        plan = planner_layer.build_plan(skills=[], order={"title": "t", "description": "d"})
        self.assertEqual(len(plan["steps"]), 1)
        self.assertEqual(plan["steps"][0]["stage"], "Подготовка")

    def test_render_is_telegram_friendly(self):
        plan = planner_layer.build_plan(skills=["web-stack-integration-qa"],
                                        order={"title": "Сайт", "description": "правка"})
        text = planner_layer.render(plan)
        self.assertIn("План", text)
        self.assertLessEqual(len(text), 4000)
        self.assertNotIn("```", text)

    def test_render_escapes_html(self):
        plan = {"order": "x", "steps": [{"n": 1, "do": "<script>", "skill": "s"}],
                "goal": "g"}
        text = planner_layer.render(plan)
        self.assertNotIn("<script>", text)


class ProfileTemplateTests(unittest.TestCase):
    def test_default_template_is_valid_profile(self):
        self.assertTrue(start_order.DEFAULT_TEMPLATE.strip())
        self.assertNotEqual(start_order.DEFAULT_TEMPLATE, "")

    def test_unknown_template_is_rejected(self):
        with patch.object(start_order.order_profiles, "provision",
                          return_value={"ok": False, "message": "Шаблон не найден"}):
            result = start_order.dispatch(ORDER, template="nope", chat_id=1, thread_id=2)
        self.assertFalse(result["ok"])


if __name__ == "__main__":
    unittest.main()