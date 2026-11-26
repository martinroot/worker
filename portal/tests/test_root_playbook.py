"""TDD: корневой сценарий качества наследуется ВСЕМИ профилями, включая empty."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import clean_profile


class TestRootPlaybook(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "test-profile"
        (self.root / "skills").mkdir(parents=True)
        (self.root / "memories").mkdir()
        (self.root / "SOUL.md").write_text("# Test\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_01_empty_profile_gets_playbook(self):
        """sanitize() добавляет сценарий даже без заказа (пустой профиль)."""
        clean_profile.sanitize(self.root, order=None, write_order_memory=False)
        pb = self.root / "skills" / "joblock-order-playbook" / "SKILL.md"
        self.assertTrue(pb.exists())
        text = pb.read_text(encoding="utf-8")
        self.assertIn("QA", text)
        self.assertIn("оценк", text.lower())
        self.assertIn("пейплайн", text.lower())

    def test_02_playbook_survives_order_sanitize(self):
        """При создании профиля под заказ сценарий остаётся."""
        clean_profile.sanitize(self.root, order={
            "external_id": "WZ-1", "title": "Тест", "source": "workzilla",
        })
        self.assertTrue((self.root / "skills" / "joblock-order-playbook" / "SKILL.md").exists())

    def test_03_playbook_covers_failure_modes(self):
        """Сценарий явно описывает проблемы, которые мы видели."""
        clean_profile.sanitize(self.root, order=None, write_order_memory=False)
        text = (self.root / "skills" / "joblock-order-playbook" / "SKILL.md").read_text(encoding="utf-8")
        for token in ("дрейф", "скилл", "403", "инвентаризац", "гейт", "контракт"):
            self.assertIn(token, text.lower(), f"нет упоминания: {token}")

    def test_04_all_three_real_profiles_have_it(self):
        homes = Path(r"C:\Users\Administrator\AppData\Local\hermes\profiles")
        for name in ("empty", "video-shorts", "pdf-edit-pro"):
            with self.subTest(profile=name):
                p = homes / name / "skills" / "joblock-order-playbook" / "SKILL.md"
                self.assertTrue(p.exists(), f"{name}: нет корневого сценария")


if __name__ == "__main__":
    unittest.main()
