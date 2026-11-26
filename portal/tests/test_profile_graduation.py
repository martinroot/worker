"""Тесты выпуска шаблона из выполненного заказа.

Владелец: «после каждого выполнения мы эту сессию должны уметь превратить в
профиль, нужно придумать механизм как это сделать».
"""
import unittest
from unittest.mock import patch

import session_distill
import profile_graduation


ORDER = {
    "id": 1, "source": "workzilla", "external_id": "22546102",
    "order_number": "WO-abc123", "title": "Упаковать страницу в Instagram",
    "description": "Нужно оформить шапку профиля", "price": 1000,
}


class TranscriptTests(unittest.TestCase):
    def test_reads_messages_of_a_session(self):
        """Транскрипт сессии берём из её sqlite, а не из памяти профиля."""
        rows = [
            ("user", "сделай пост", None),
            ("assistant", "готов", None),
            ("tool", '{"ok": true}', "skill_view"),
            ("assistant", "сделано", None),
            ("session_meta", "", None),
        ]
        text = session_distill.transcript_text(rows)
        self.assertIn("сделай пост", text)
        self.assertIn("сделано", text)
        # session_meta — служебная запись, в дистиллят не идёт
        self.assertNotIn("session_meta", text)

    def test_tool_calls_are_counted_but_not_dumped(self):
        """Инструменты — это сигнал навыка, но их вывод не нужен дословно."""
        rows = [
            ("user", "заказ", None),
            ("tool", "x" * 5000, "browser_exec"),
            ("tool", "y" * 5000, "terminal"),
            ("assistant", "готово", None),
        ]
        text = session_distill.transcript_text(rows)
        self.assertLess(len(text), 4000)
        self.assertIn("browser_exec", text)

    def test_empty_session_is_refused(self):
        self.assertFalse(session_distill.has_work([("session_meta", "", None)]))
        self.assertTrue(session_distill.has_work([("assistant", "готово", None)]))

    def test_skips_credentials_in_transcript(self):
        rows = [("user", "мой токен 8123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw", None),
                ("assistant", "ok", None)]
        text = session_distill.transcript_text(rows)
        self.assertNotIn("AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw", text)
        self.assertIn("[REDACTED]", text)
        # Обычный короткий текст после двоеточия (не токен) не должен исчезать.
        self.assertIn("Заказчик", text)


class DistillTests(unittest.TestCase):
    def test_distill_returns_skill_and_memory(self):
        fake = {
            "skill_name": "instagram-packaging",
            "skill_description": "Оформление профиля Instagram под заказ.",
            "skill_body": "## Шаги\n1. Собрать материалы\n2. Сделать макет",
            "memory": ["Для упаковки профиля нужен логотип и фото 1080x1080."],
            "kind": "design",
        }
        with patch.object(session_distill, "спросить_модель", return_value=fake):
            out = session_distill.distill("транскрипт", ORDER)
        self.assertTrue(out["ok"])
        self.assertEqual(out["skill"]["name"], "instagram-packaging")
        self.assertTrue(out["memory"])

    def test_distill_rejects_blank_skill(self):
        with patch.object(session_distill, "спросить_модель",
                          return_value={"skill_name": "", "skill_body": ""}):
            out = session_distill.distill("транскрипт", ORDER)
        self.assertFalse(out["ok"])
        self.assertIn("скилл", out["error"])

    def test_slug_is_latin_and_short(self):
        s = session_distill.skill_slug("Упаковка Instagram")
        self.assertRegex(s, r"^[a-z][a-z0-9-]{0,47}$")


class GraduationTests(unittest.TestCase):
    def setUp(self):
        self.ord = {"profile": "ord-wo-abc123", "template": "design",
                    "source": "workzilla", "external_id": "22546102",
                    "order_number": "WO-abc123", "title": "Упаковка Instagram"}

    def test_creates_template_profile_from_order_profile(self):
        calls = {}

        def fake_create(args, timeout):
            calls["args"] = args
            return profile_graduation.Result(returncode=0, stdout="", stderr="")

        mgr = profile_graduation.ProfileFacade(create_runner=fake_create)
        with patch.object(session_distill, "find_session", return_value="sess-1"), \
             patch.object(session_distill, "transcript", return_value=[("user", "задание", None),
                                                                       ("assistant", "готово", None)]), \
             patch.object(session_distill, "distill", return_value={
                 "ok": True,
                 "skill": {"name": "instagram-packaging", "description": "d",
                           "body": "## Шаги\n1"},
                 "memory": ["факт"], "kind": "design"}), \
             patch.object(profile_graduation, "write_skill"), \
             patch.object(profile_graduation, "write_memory"), \
             patch.object(profile_graduation, "register_template"):
            out = mgr.graduate(self.ord, template_name="instagram-design",
                               chat_id=profile_graduation.ORDER_CHAT_ID,
                               user_id=profile_graduation.OWNER_ID)
        self.assertTrue(out["ok"], out)
        self.assertEqual(calls["args"][calls["args"].index("create") + 1], "instagram-design")
        self.assertIn("--clone-all", calls["args"])
        self.assertIn("--clone-from", calls["args"])
        self.assertEqual(calls["args"][calls["args"].index("--clone-from") + 1],
                         "ord-wo-abc123")

    def test_refuses_without_owner(self):
        mgr = profile_graduation.ProfileFacade(create_runner=lambda *a, **k: None)
        out = mgr.graduate(self.ord, template_name="x",
                           chat_id="999", user_id="1")
        self.assertFalse(out["ok"])
        self.assertIn("владел", out["error"].lower())

    def test_refuses_existing_template_name(self):
        mgr = profile_graduation.ProfileFacade(create_runner=lambda *a, **k: None,
                                               existing={"instagram-design"})
        out = mgr.graduate(self.ord, template_name="instagram-design",
                           chat_id=profile_graduation.ORDER_CHAT_ID,
                           user_id=profile_graduation.OWNER_ID)
        self.assertFalse(out["ok"])
        self.assertIn("существует", out["error"].lower())

    def test_refuses_empty_session(self):
        mgr = profile_graduation.ProfileFacade(create_runner=lambda *a, **k: None)
        with patch.object(session_distill, "find_session", return_value="sess"), \
             patch.object(session_distill, "transcript", return_value=[("assistant", "ok", None)]), \
             patch.object(session_distill, "has_work", return_value=False):
            out = mgr.graduate(self.ord, template_name="x",
                               chat_id=profile_graduation.ORDER_CHAT_ID,
                               user_id=profile_graduation.OWNER_ID)
        self.assertFalse(out["ok"])


class MatchTests(unittest.TestCase):
    def test_keywords_match_word_forms(self):
        """«листовка» в реестре должна находить «листовку» в заказе."""
        import profile_graduation as pg
        with patch.object(pg, "_registry_list", return_value=[
                {"name": "flyer", "kind": "design",
                 "keywords": "листовка, флаер, А4", "origin": "x"}]):
            self.assertEqual(pg.match_template("Создать листовку для акции", ""), "flyer")
            self.assertEqual(pg.match_template("Нужен флаер А4", ""), "flyer")

    def test_no_false_match(self):
        import profile_graduation as pg
        with patch.object(pg, "_registry_list", return_value=[
                {"name": "flyer", "kind": "design",
                 "keywords": "листовка, флаер", "origin": "x"}]):
            self.assertEqual(pg.match_template("Написать текст для сайта", ""), "")


class RegistryTests(unittest.TestCase):
    def test_template_is_registered_for_pick(self):
        """Выпущенный шаблон должен попадать в подбор по смыслу заказа."""
        saved = {}

        def fake_save(rec):
            saved.update(rec)
            return True

        with patch.object(profile_graduation, "_registry_save", side_effect=fake_save), \
             patch.object(profile_graduation, "_registry_list", return_value=[]):
            profile_graduation.register_template({
                "name": "instagram-design", "kind": "design",
                "keywords": "instagram, упаковка, профиль",
                "origin": "workzilla:22546102",
            })
        self.assertEqual(saved["name"], "instagram-design")

    def test_keywords_come_from_distill(self):
        with patch.object(session_distill, "спросить_модель", return_value={
            "skill_name": "x", "skill_description": "d", "skill_body": "b",
            "memory": [], "kind": "design", "keywords": "листовка, макет"}):
            out = session_distill.distill("t", ORDER)
        self.assertIn("листовка", out["keywords"])

    def test_kind_is_checked_against_allowed(self):
        with patch.object(session_distill, "спросить_модель", return_value={
            "skill_name": "x", "skill_body": "b", "kind": "hacking"}):
            out = session_distill.distill("t", ORDER)
        self.assertIn(out["kind"], profile_graduation.KINDS)


if __name__ == "__main__":
    unittest.main()