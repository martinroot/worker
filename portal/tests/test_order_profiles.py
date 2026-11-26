"""Профиль на заказ: свой шаблон, своя история, свой материал, возобновление."""
import unittest
from unittest.mock import MagicMock, patch

import order_profiles


ORDER = {"id": 77, "source": "workzilla", "external_id": "WZ-22536582",
         "order_number": "WO-2b3be180", "title": "Сайт", "description": "Нужен сайт визитка"}
TEMPLATE = "webdev"


class FakeCursor:
    def __init__(self, row=None):
        self.row = row
        self.calls = []
        self.rowcount = 1

    def execute(self, sql, params=None):
        self.calls.append((" ".join(sql.split()), params))

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.row if isinstance(self.row, list) else []


class FakeConn:
    def __init__(self, row=None):
        self.fake = FakeCursor(row)
        self.commits = 0

    def cursor(self):
        return self.fake

    def commit(self):
        self.commits += 1

    def close(self):
        pass


class SlugTests(unittest.TestCase):
    def test_slug_is_derived_from_order_number(self):
        self.assertEqual(order_profiles.slug_for(ORDER), "ord-wo-2b3be180")

    def test_slug_is_latin_safe_and_bounded(self):
        slug = order_profiles.slug_for({"order_number": "Длинный №Заказ/со слэшами" * 4})
        self.assertLessEqual(len(slug), 32)
        self.assertRegex(slug, order_profiles._SAFE_SLUG)

    def test_slug_falls_back_to_source_and_external_id(self):
        slug = order_profiles.slug_for({"source": "kwork", "external_id": "KW-99"})
        self.assertTrue(slug.startswith("ord-"))

    def test_two_orders_never_share_a_slug(self):
        a = order_profiles.slug_for({"order_number": "WO-aaaa1111"})
        b = order_profiles.slug_for({"order_number": "WO-bbbb2222"})
        self.assertNotEqual(a, b)


class ProvisionTests(unittest.TestCase):
    def _manager(self):
        manager = MagicMock()
        manager.profile_root = "/tmp/profiles"
        manager.profiles.return_value = [{"name": TEMPLATE, "model": "m"}]
        manager.fork_profile.return_value = {"ok": True, "profile": "ord-wo-2b3be180"}
        return manager

    def test_creates_profile_from_template_and_persists_material(self):
        manager = self._manager()
        intake = MagicMock()
        intake.build_order_payload.return_value = {"order_id": 77, "description": "ТЗ"}
        with patch.object(order_profiles, "_connect", return_value=FakeConn()), \
             patch.object(order_profiles, "get", return_value=None):
            result = order_profiles.provision(
                ORDER, TEMPLATE, chat_id="-1", user_id=1,
                profile_manager=manager, intake=intake)
        self.assertTrue(result["ok"])
        self.assertTrue(result["created"])
        manager.fork_profile.assert_called_once()
        self.assertEqual(manager.fork_profile.call_args.args[0], TEMPLATE)
        intake.persist_order_context.assert_called_once()

    def test_unknown_template_is_refused_before_any_write(self):
        manager = self._manager()
        with patch.object(order_profiles, "_connect") as connect:
            result = order_profiles.provision(
                ORDER, "missing", chat_id="-1", user_id=1, profile_manager=manager)
        self.assertFalse(result["ok"])
        connect.assert_not_called()

    def test_existing_profile_is_reused_not_forked_again(self):
        manager = self._manager()
        existing = {"profile_name": "ord-wo-2b3be180", "checkpoint": "шаг 3"}
        with patch.object(order_profiles, "get", return_value=existing):
            result = order_profiles.provision(
                ORDER, TEMPLATE, chat_id="-1", user_id=1, profile_manager=manager)
        self.assertTrue(result["ok"])
        self.assertFalse(result["created"])
        self.assertEqual(result["checkpoint"], "шаг 3")
        manager.fork_profile.assert_not_called()

    def test_order_without_brief_is_refused(self):
        manager = self._manager()
        result = order_profiles.provision(
            {"source": "workzilla", "external_id": "WZ-1", "description": "  "},
            TEMPLATE, chat_id="-1", user_id=1, profile_manager=manager)
        self.assertFalse(result["ok"])
        manager.fork_profile.assert_not_called()


class ResumeTests(unittest.TestCase):
    def test_resume_switches_and_counts(self):
        manager = MagicMock()
        manager.profile_root = "/tmp/profiles"
        manager.profiles.return_value = [{"name": "ord-wo-2b3be180", "model": "m"}]
        manager.switch.return_value = {"ok": True}
        row = {"profile_name": "ord-wo-2b3be180", "checkpoint": "шаг 3: сверстал"}
        conn = FakeConn()
        with patch.object(order_profiles, "get", return_value=row), \
             patch.object(order_profiles, "_connect", return_value=conn), \
             patch.object(order_profiles, "mark_resumed", return_value=True) as resumed:
            result = order_profiles.resume(ORDER, chat_id="-1", user_id=1, profile_manager=manager)
        self.assertTrue(result["ok"])
        manager.switch.assert_called_once()
        self.assertEqual(result["checkpoint"], "шаг 3: сверстал")
        resumed.assert_called_once()

    def test_resume_without_profile_explains_itself(self):
        with patch.object(order_profiles, "get", return_value=None):
            result = order_profiles.resume(ORDER, chat_id="-1", user_id=1, profile_manager=MagicMock())
        self.assertFalse(result["ok"])
        self.assertIn("нет своего профиля", result["message"])

    def test_missing_profile_on_disk_is_not_silently_recreated(self):
        manager = MagicMock()
        manager.profiles.return_value = []
        with patch.object(order_profiles, "get",
                          return_value={"profile_name": "ord-ghost", "checkpoint": ""}):
            result = order_profiles.resume(ORDER, chat_id="-1", user_id=1, profile_manager=manager)
        self.assertFalse(result["ok"])
        manager.switch.assert_not_called()


class CheckpointTests(unittest.TestCase):
    def test_record_checkpoint_persists_progress(self):
        conn = FakeConn()
        with patch.object(order_profiles, "ensure_schema"), \
             patch.object(order_profiles, "_connect", return_value=conn):
            order_profiles.record_checkpoint("workzilla", "WZ-1", "шаг 2 готов")
        sql, params = conn.fake.calls[0]
        self.assertIn("checkpoint=%s", sql)
        self.assertEqual(params[0], "шаг 2 готов")


if __name__ == "__main__":
    unittest.main()