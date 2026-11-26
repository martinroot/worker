"""Тесты оркестрации через userbot @ds_cyber: топик на заказ + CoT-план."""
from __future__ import annotations

import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import cyberguse_orchestrator as orch


ORDER = {
    "id": 7, "source": "workzilla", "external_id": "22545281",
    "order_number": "WO-test1", "title": "Настройка сертификатов",
    "description": "Нужно настроить сертификаты на сервере, SSH дам.",
    "price": 4500,
}


class TopicCreationTests(unittest.TestCase):
    """Топик создаётся от лица @ds_cyber (bot не может)."""

    def test_topic_title_is_readable(self):
        title = orch.topic_title(ORDER)
        self.assertIn("22545281", title)
        self.assertIn("Настройка", title)

    def test_topic_title_is_bounded(self):
        long = dict(ORDER, title="О" * 300)
        self.assertLessEqual(len(orch.topic_title(long)), 90)

    def test_create_topic_uses_create_forum_topic(self):
        client = MagicMock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)
        res = MagicMock()
        msg = MagicMock()
        msg.id = 555
        msg.message = "T"
        upd = MagicMock()
        upd.message = msg
        res.updates = [upd]

        import asyncio

        async def fake_call(request, *a, **k):
            return res

        client.side_effect = None
        client = fake_call
        topic_id = asyncio.run(orch._create_topic(client, "peer", "T", 123))
        self.assertEqual(topic_id, 555)

    def test_create_topic_returns_none_on_error(self):
        client = MagicMock()

        async def boom(*a, **k):
            raise RuntimeError("TOPIC_ID_INVALID")

        client.side_effect = boom

        async def run():
            return await orch._create_topic(client, "peer", "T", 1)

        import asyncio
        self.assertIsNone(asyncio.run(run()))


def _client_stub():
    """Клиент-заглушка: get_entity работает, disconnect не падает."""
    client = MagicMock()

    async def get_entity(peer):
        ent = MagicMock()
        ent.id = peer
        return ent

    async def disconnect():
        return None

    client.get_entity = get_entity
    client.disconnect = disconnect
    return client


class OrchestrationTests(unittest.TestCase):
    """Порядок: профиль → топик → сообщение → план."""

    def test_orchestrates_profile_topic_message_plan(self):
        calls = []

        async def fake_create(client, peer, title, rid):
            calls.append("create_topic")
            return 4242

        async def fake_send(client, peer, text, **kw):
            calls.append(("send", str(text)[:20], kw.get("reply_to")))
            msg = MagicMock()
            msg.id = 900
            return msg

        def fake_profiles(*a, **k):
            calls.append("profile")
            return {"ok": True, "profile": "ord-wo-test1"}

        with patch.object(orch, "_create_topic", side_effect=fake_create), \
             patch.object(orch, "_send", side_effect=fake_send), \
             patch.object(orch.order_profiles, "provision", side_effect=fake_profiles), \
             patch.object(orch, "connect", new=AsyncMock(return_value=_client_stub())), \
             patch.object(orch, "_skills_of", return_value=["joblock-active-order"]):
            result = orch.run_sync(ORDER, profile_template="dev")

        self.assertTrue(result["ok"], result)
        self.assertEqual(calls[0], "profile")
        self.assertEqual(calls[1], "create_topic")
        self.assertEqual(result["topic_id"], 4242)

    def test_stops_when_profile_fails(self):
        def fake_profiles(*a, **k):
            return {"ok": False, "message": "нет ТЗ"}

        with patch.object(orch.order_profiles, "provision", side_effect=fake_profiles), \
             patch.object(orch, "_create_topic") as ct:
            result = orch.run_sync(dict(ORDER, description=""), profile_template="dev")
        self.assertFalse(result["ok"])
        ct.assert_not_called()


class PlanTests(unittest.TestCase):
    """CoT-план: агент видит скиллы и этапы."""

    def test_run_sync_survives_running_event_loop(self):
        """FastAPI уже крутит цикл — run_sync не должен на нём падать."""
        import asyncio

        async def inside():
            # Внутри работающего цикла: раньше тут падал asyncio.run
            with patch.object(orch, "orchestrate",
                              new=AsyncMock(return_value={"ok": True, "topic_id": 1})):
                return orch.run_sync(ORDER, profile_template="dev")

        result = asyncio.run(inside())
        self.assertTrue(result["ok"])

    def test_plan_includes_skills_and_steps(self):
        text = orch.build_plan_text(
            skills=["joblock-active-order", "web-stack-integration-qa"],
            order=ORDER, materials=["brief.pdf"], history=[])
        self.assertIn("joblock-active-order", text)
        self.assertIn("1", text)

    def test_plan_without_skills_is_honest(self):
        text = orch.build_plan_text(skills=[], order=ORDER)
        self.assertIn("План", text)

    def test_plan_mentions_files_when_present(self):
        text = orch.build_plan_text(skills=["dev"], order=ORDER,
                                    materials=["a.pdf", "b.docx"])
        self.assertIn("2", text)

    def test_plan_is_bounded(self):
        text = orch.build_plan_text(
            skills=["s%d" % i for i in range(60)],
            order=ORDER, materials=[], history=[])
        self.assertLessEqual(len(text), 4000)


class PromptTests(unittest.TestCase):
    """CoT-инструкция для КиберГуся."""

    def test_prompt_requires_step_by_step_reasoning(self):
        p = orch.ORCHESTRATOR_PROMPT.lower()
        self.assertIn("пошаг", p) if "пошаг" in p else self.assertIn("шаг", p)

    def test_prompt_forbids_bot_to_bot_expectation(self):
        """КиберГусь пишет сам — бот не читает сообщения ботов."""
        p = orch.ORCHESTRATOR_PROMPT.lower()
        self.assertIn("сам", p)


if __name__ == "__main__":
    unittest.main()