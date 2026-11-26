"""TDD для автономного каталога скиллов (без связей с профилями)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import skill_library as sl


class TestSkillLibrary(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self.db = self._tmp.name
        sl.DB_PATH = self.db
        sl.ensure_schema()

    def tearDown(self):
        try:
            os.unlink(self.db)
        except OSError:
            pass

    def test_01_upsert_and_get(self):
        sl.upsert("nano-pdf-editing",
                  description="Правка PDF", tags=["pdf", "documents"],
                  source="local", body="---\nname: nano-pdf-editing\n---\n",
                  owner="pdf-edit-pro")
        got = sl.get("nano-pdf-editing")
        self.assertEqual(got["name"], "nano-pdf-editing")
        self.assertEqual(got["source"], "local")
        self.assertEqual(got["owner"], "pdf-edit-pro")
        self.assertEqual(set(got["tags"]), {"pdf", "documents"})

    def test_02_tags_grouping(self):
        sl.upsert("s1", tags=["pdf", "design"])
        sl.upsert("s2", tags=["pdf"])
        sl.upsert("s3", tags=["video"])
        by_tag = sl.by_tag()
        self.assertEqual(sorted(by_tag["pdf"]), ["s1", "s2"])
        self.assertEqual(by_tag["video"], ["s3"])

    def test_03_search_by_tag_and_query(self):
        sl.upsert("seo-audit", description="SEO аудит", tags=["seo"])
        sl.upsert("pdf-pro", description="PDF editing", tags=["pdf"])
        self.assertEqual([x["name"] for x in sl.search(tag="pdf")], ["pdf-pro"])
        self.assertIn("seo-audit", [x["name"] for x in sl.search(q="аудит")])

    def test_04_no_duplicates_on_upsert(self):
        sl.upsert("same", description="v1", tags=["x"])
        sl.upsert("same", description="v2", tags=["x", "y"])
        self.assertEqual(len(sl.all_skills()), 1)
        self.assertEqual(sl.get("same")["description"], "v2")

    def test_05_list_all_and_stats(self):
        sl.upsert("s1", tags=["pdf"], source="local")
        sl.upsert("s2", tags=["video"], source="clawhub")
        names = [x["name"] for x in sl.all_skills()]
        self.assertEqual(sorted(names), ["s1", "s2"])
        st = sl.stats()
        self.assertEqual(st["total"], 2)
        self.assertEqual(st["sources"]["local"], 1)
        self.assertEqual(st["tags"]["pdf"], 1)

    def test_06_delete_cleans_tags(self):
        sl.upsert("gone", tags=["x", "y"])
        sl.delete("gone")
        self.assertIsNone(sl.get("gone"))
        self.assertEqual(sl.by_tag(), {})


if __name__ == "__main__":
    unittest.main()
