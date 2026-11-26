"""Каждый заказ — с чистого листа: свои скиллы, но без чужой памяти/истории."""
import shutil
import tempfile
import unittest
from pathlib import Path

import clean_profile


def make_profile(root: Path, *, memories: bool = True, sessions: int = 2) -> Path:
    """Собирает фейковый профиль как после `hermes profile create --clone-all`."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "skills").mkdir(exist_ok=True)
    (root / "skills" / "dev").mkdir(exist_ok=True)
    (root / "skills" / "dev" / "SKILL.md").write_text("---\nname: dev\n---\n", encoding="utf-8")
    (root / "config.yaml").write_text("model: test\n", encoding="utf-8")
    (root / ".env").write_text("TELEGRAM_ALLOWED_USERS=1\n", encoding="utf-8")
    if memories:
        mdir = root / "memories"
        mdir.mkdir(exist_ok=True)
        (mdir / "MEMORY.md").write_text("чужая память maximhot", encoding="utf-8")
        (mdir / "USER.md").write_text("чужой профиль", encoding="utf-8")
    sdir = root / "sessions"
    sdir.mkdir(exist_ok=True)
    for i in range(sessions):
        (sdir / ("s%d.json" % i)).write_text("{}", encoding="utf-8")
    return root


class SanitizeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="prof_clean_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_memory_is_cleared(self):
        prof = make_profile(self.tmp / "ord-1")
        report = clean_profile.sanitize(prof, order={"title": "Тест", "external_id": "1"})
        # Чужая память стёрта и заменена памятью заказа
        text = (prof / "memories" / "MEMORY.md").read_text(encoding="utf-8")
        self.assertNotIn("maximhot", text)
        self.assertIn("Тест", text)
        self.assertTrue(report["memory_cleared"])

    def test_sessions_are_cleared(self):
        prof = make_profile(self.tmp / "ord-2")
        report = clean_profile.sanitize(prof, order={"title": "t"})
        self.assertEqual(list((prof / "sessions").glob("*")), [])
        self.assertTrue(report["sessions_cleared"])

    def test_skills_are_kept(self):
        prof = make_profile(self.tmp / "ord-3")
        clean_profile.sanitize(prof, order={"title": "t"})
        self.assertTrue((prof / "skills" / "dev" / "SKILL.md").exists())
        self.assertTrue((prof / "config.yaml").exists())
        self.assertTrue((prof / ".env").exists())

    def test_order_context_is_written(self):
        prof = make_profile(self.tmp / "ord-4")
        clean_profile.sanitize(prof, order={
            "title": "Листовка", "external_id": "22545522",
            "description": "А5 в жёлто-чёрной гамме"})
        memory = (prof / "memories" / "MEMORY.md").read_text(encoding="utf-8")
        self.assertIn("22545522", memory)
        self.assertIn("Листовка", memory)

    def test_does_not_leak_previous_order(self):
        """Память прошлого заказа не должна попадать в новый профиль."""
        prof_a = make_profile(self.tmp / "ord-a")
        clean_profile.sanitize(prof_a, order={"title": "Заказ А", "external_id": "1"})
        first = (prof_a / "memories" / "MEMORY.md").read_text(encoding="utf-8")

        # Новый заказ — новый профиль, скопированный из того же шаблона
        prof_b = make_profile(self.tmp / "ord-b")
        clean_profile.sanitize(prof_b, order={"title": "Заказ Б", "external_id": "2"})
        second = (prof_b / "memories" / "MEMORY.md").read_text(encoding="utf-8")

        self.assertNotIn("Заказ А", second)
        self.assertIn("Заказ Б", second)
        self.assertNotIn(first, second)

    def test_handles_missing_dirs(self):
        prof = self.tmp / "empty"
        prof.mkdir()
        report = clean_profile.sanitize(prof, order={"title": "t"})
        self.assertTrue(report["ok"])

    def test_is_idempotent(self):
        prof = make_profile(self.tmp / "ord-5")
        clean_profile.sanitize(prof, order={"title": "t"})
        again = clean_profile.sanitize(prof, order={"title": "t"})
        self.assertTrue(again["ok"])


class SkillsInventoryTests(unittest.TestCase):
    def test_lists_skills_with_skill_md(self):
        prof = make_profile(Path(tempfile.mkdtemp(prefix="inv_")))
        names = clean_profile.list_skills(prof)
        self.assertIn("dev", names)

    def test_empty_profile_has_no_skills(self):
        empty = Path(tempfile.mkdtemp(prefix="inv_empty_"))
        self.assertEqual(clean_profile.list_skills(empty), [])


if __name__ == "__main__":
    unittest.main()