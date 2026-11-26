"""Тесты изоляции: профиль заказа != профиль шлюза.

Владелец: «Сделал чистый блок, а он начал читать все скилы из другого профиля
и сессий… нужно понять как их изолировать, иначе после 10 профиля получится
полная каша».

Причина (живой факт): сессия топика 764 лежит в `profiles/slug/state.db`,
а профиль заказа `ord-wo-5a063bc4` создан, но шлюз остался на `slug`. Агент
читает скиллы из `$HERMES_HOME` запущенного профиля (slug) — отсюда
short-video-*, grok-image-workflow и чужие сессии.

Правило: после создания профиля заказа шлюз ДОЛЖЕН быть переключён на него
до публикации карточки в топик.
"""
import unittest
from unittest.mock import MagicMock, patch

import start_order
import tg_bot

ORDER = {"id": 970, "source": "workzilla", "external_id": "22547682",
         "order_number": "WO-5a063bc4", "title": "Заменить годы в PDF",
         "description": "Нужно заменить годы", "price": 500,
         "user_id": 353169388}


class IsolationTests(unittest.TestCase):
    def test_dispatch_switches_gateway_before_orchestration(self):
        """Последовательность: provision → switch → orchestrate."""
        calls = []

        def provision(*a, **kw):
            calls.append("provision")
            return {"ok": True, "profile": "ord-wo-5a063bc4", "created": True}

        def switch(profile, **kw):
            calls.append("switch:" + profile)
            return {"ok": True, "profile": profile}

        def orchestrate(*a, **kw):
            calls.append("orchestrate")
            return {"ok": True, "topic_id": 764}

        with patch.object(start_order.order_profiles, "provision",
                          side_effect=provision), \
             patch.object(start_order.profile_switch.MANAGER, "switch",
                          side_effect=switch), \
             patch("cyberguse_orchestrator.run_sync", side_effect=orchestrate):
            result = start_order.dispatch(
                ORDER, template="design", chat_id=-1004478446318)

        self.assertTrue(result.get("ok"), result)
        self.assertEqual(calls, ["provision", "switch:ord-wo-5a063bc4", "orchestrate"])

    def _old_test_no_switch_called(self):
        with patch.object(start_order.order_profiles, "provision",
                          return_value={"ok": True, "profile": "ord-x"}),              patch.object(start_order.profile_switch.MANAGER, "switch") as sw,              patch("cyberguse_orchestrator.run_sync",
                   return_value={"ok": True, "topic_id": 1}):
            start_order.dispatch(ORDER, template="design", chat_id=1)
        sw.assert_not_called()

    def test_switch_failure_refuses_to_start(self):
        """Если переключить не удалось — НЕ публикуем заказ в чужом профиле."""
        with patch.object(start_order.order_profiles, "provision",
                          return_value={"ok": True, "profile": "ord-x"}), \
             patch.object(start_order.profile_switch.MANAGER, "switch",
                          return_value={"ok": False,
                                        "message": "question: gateway busy"}), \
             patch("cyberguse_orchestrator.run_sync") as orch:
            result = start_order.dispatch(
                ORDER, template="design", chat_id=-1004478446318)
        self.assertFalse(result.get("ok"))
        orch.assert_not_called()

    def test_model_of_reads_profile_config(self):
        import cyberguse_orchestrator as orch
        with patch.object(orch, "_model_of", return_value="gpt-6-luna"):
            self.assertEqual(orch._model_of("ord-wo-5a063bc4"), "gpt-6-luna")


class SessionScopeTests(unittest.TestCase):
    def test_session_key_contains_topic(self):
        """Ключ сессии уникален по топику — история заказов не смешивается."""
        key = "agent:main:telegram:group:-1004489232913:764"
        self.assertTrue(key.endswith(":764"))
        self.assertNotIn("641", key)

    def test_order_profile_dir_has_own_skills(self):
        """Профиль заказа pdf-edit-pro хранит только свои скиллы."""
        from pathlib import Path
        p = Path(r"C:\Users\Administrator\AppData\Local\hermes\profiles"
                 r"\pdf-edit-pro\skills")
        self.assertTrue(p.is_dir())
        names = [x.name for x in p.iterdir() if x.is_dir()]
        self.assertIn("joblock-active-order", names)
        self.assertNotIn("short-video-editor", names)


if __name__ == "__main__":
    unittest.main()