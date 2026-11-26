"""Тест на авто-подбор шаблона при пустом template."""
import unittest
from unittest.mock import patch

import start_order


ORDER = {
    "source": "workzilla", "external_id": "22546102", "order_number": "WO-x",
    "title": "Опубликовать публикацию", "description": "Нужно опубликовать пост.",
    "price": 100, "project_url": "https://client.work-zilla.com/freelancer/22546102",
}


class EmptyTemplateTests(unittest.TestCase):
    def test_empty_template_is_resolved(self):
        """Пустой template = подобрать по смыслу, а не падать «Шаблон не найден»."""
        seen = {}

        def fake_provision(order_arg, template_arg, **kw):
            seen["template"] = template_arg
            return {"ok": True, "profile": "ord-1"}

        with patch.object(start_order.order_profiles, "provision", side_effect=fake_provision), \
             patch.object(start_order.profile_switch.MANAGER, "switch", return_value={"ok": True}), \
             patch.object(start_order, "telega_post_order",
                          return_value={"ok": True, "message_id": 5}), \
             patch.object(start_order, "telega_send", return_value={"ok": True}), \
             patch.object(start_order.planner_layer, "build_plan",
                          return_value={"goal": "g", "steps": []}):
            res = start_order.dispatch(ORDER, template="", chat_id=-1, thread_id=None)
        self.assertTrue(res["ok"], res)
        self.assertTrue(seen["template"], "шаблон должен быть подобран")

    def test_explicit_template_is_kept(self):
        seen = {}

        def fake_provision(order_arg, template_arg, **kw):
            seen["template"] = template_arg
            return {"ok": True, "profile": "ord-2"}

        with patch.object(start_order.order_profiles, "provision", side_effect=fake_provision), \
             patch.object(start_order.profile_switch.MANAGER, "switch", return_value={"ok": True}), \
             patch.object(start_order, "telega_post_order",
                          return_value={"ok": True, "message_id": 6}), \
             patch.object(start_order, "telega_send", return_value={"ok": True}), \
             patch.object(start_order.planner_layer, "build_plan",
                          return_value={"goal": "g", "steps": []}):
            start_order.dispatch(ORDER, template="dev", chat_id=-1, thread_id=None)
        self.assertEqual(seen["template"], "dev")


if __name__ == "__main__":
    unittest.main()