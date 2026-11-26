"""Тесты хранилища профилей-шаблонов на sqlite.

Владелец: «нам нужно на портале полный разбор профилей-шаблонов. MD / Скилы /
Агенты / Портфолио / Заказы / Итерации-обучений… нужно прям в базе учиться
вести и описывать профили и их компетенции».

Тесты гоняются на sqlite с той же схемой, что у profile_store: профиль —
живой документ, который пополняется скиллами, портфолио и итерациями.
"""
import sqlite3
import unittest
from unittest.mock import patch

import profile_store

DDL = (
    """CREATE TABLE profile_templates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE, title TEXT NOT NULL DEFAULT '',
        kind TEXT NOT NULL DEFAULT 'manager', model TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'draft', description TEXT,
        knowledge_md TEXT, keywords TEXT NOT NULL DEFAULT '',
        origin TEXT NOT NULL DEFAULT '', created_at TEXT, updated_at TEXT)""",
    """CREATE TABLE profile_skills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        template_id INTEGER NOT NULL, name TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '', body TEXT,
        version INTEGER NOT NULL DEFAULT 1,
        status TEXT NOT NULL DEFAULT 'active',
        updated_at TEXT, UNIQUE(template_id, name))""",
    """CREATE TABLE profile_portfolio (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        template_id INTEGER NOT NULL, order_ref TEXT NOT NULL DEFAULT '',
        artifact TEXT NOT NULL DEFAULT '', result TEXT, proof TEXT,
        created_at TEXT, UNIQUE(template_id, order_ref))""",
    """CREATE TABLE profile_iterations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        template_id INTEGER NOT NULL, summary TEXT NOT NULL, change_note TEXT,
        reason TEXT NOT NULL DEFAULT '', order_ref TEXT NOT NULL DEFAULT '',
        score INTEGER, created_at TEXT)""",
    """CREATE TABLE profile_template_orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        template_id INTEGER NOT NULL, source TEXT NOT NULL DEFAULT '',
        external_id TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT '', closed_at TEXT,
        UNIQUE(template_id, source, external_id))""",
)


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        cur = self.conn.cursor()
        for ddl in DDL:
            cur.execute(ddl)
        self.conn.commit()

        outer = self.conn

        class Cur:
            def __init__(self):
                self._cur = outer.cursor()
                self.rowcount = -1
                self.lastrowid = 0

            def execute(self, sql, args=()):
                q = sql.replace("%s", "?")
                res = self._cur.execute(q, tuple(args or ()))
                self.rowcount = res.rowcount
                self.lastrowid = self._cur.lastrowid
                return self

            def fetchone(self):
                row = self._cur.fetchone()
                return dict(row) if row else None

            def fetchall(self):
                return [dict(r) for r in self._cur.fetchall()]

        class Conn:
            def cursor(self, *a, **k):
                return Cur()

            def commit(self):
                outer.commit()

            def close(self):
                pass

        self.patches = [
            patch.object(profile_store, "ensure_schema", lambda: None),
            patch.object(profile_store, "_conn", lambda: Conn()),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.conn.close()


class TemplateTests(StoreCase):
    def test_create_and_get(self):
        r = profile_store.create("flyer-design", title="Листовки",
                                 kind="design", keywords="листовка, А4")
        self.assertTrue(r["ok"])
        tpl = profile_store.get("flyer-design")
        self.assertEqual(tpl["kind"], "design")
        self.assertEqual(tpl["status"], "draft")

    def test_create_is_idempotent(self):
        profile_store.create("x-dev", title="один")
        profile_store.create("x-dev", title="второй")
        rows = [r for r in profile_store.list_templates() if r["name"] == "x-dev"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(profile_store.get("x-dev")["title"], "второй")

    def test_bad_name_refused(self):
        for bad in ("", "Flyer Design", "a", "x" * 60, "тест"):
            self.assertFalse(profile_store.create(bad)["ok"], bad)

    def test_update_status(self):
        profile_store.create("x-dev")
        self.assertTrue(profile_store.update("x-dev", status="active",
                                             model="gpt-6-luna")["ok"])
        self.assertEqual(profile_store.get("x-dev")["status"], "active")

    def test_update_rejects_bad_kind(self):
        profile_store.create("x-dev")
        self.assertFalse(profile_store.update("x-dev", kind="hacker")["ok"])

    def test_list_filters_by_status(self):
        profile_store.create("tpl-a")
        profile_store.create("tpl-b")
        profile_store.update("tpl-b", status="active")
        self.assertEqual(len(profile_store.list_templates()), 2)
        self.assertEqual(len(profile_store.list_templates("active")), 1)


class SkillTests(StoreCase):
    def setUp(self):
        super().setUp()
        profile_store.create("dev-tpl")

    def test_put_and_list(self):
        self.assertTrue(profile_store.put_skill(
            "dev-tpl", "parser-flow", description="парсеры", body="## Шаги\n1")["ok"])
        skills = profile_store.skills("dev-tpl")
        self.assertEqual(len(skills), 1)
        self.assertEqual(skills[0]["version"], 1)

    def test_body_change_bumps_version(self):
        profile_store.put_skill("dev-tpl", "s", body="v1")
        profile_store.put_skill("dev-tpl", "s", body="v2")
        self.assertEqual(profile_store.skills("dev-tpl")[0]["version"], 2)

    def test_same_body_keeps_version(self):
        profile_store.put_skill("dev-tpl", "s", body="v1")
        profile_store.put_skill("dev-tpl", "s", body="v1")
        self.assertEqual(profile_store.skills("dev-tpl")[0]["version"], 1)

    def test_missing_template(self):
        self.assertFalse(profile_store.put_skill("nope", "s")["ok"])

    def test_delete_skill(self):
        sid = profile_store.put_skill("dev-tpl", "s", body="b")["id"]
        self.assertTrue(profile_store.delete_skill("dev-tpl", sid)["ok"])
        self.assertEqual(profile_store.skills("dev-tpl"), [])


class PortfolioTests(StoreCase):
    def setUp(self):
        super().setUp()
        profile_store.create("pf-tpl")

    def test_add_and_idempotent(self):
        profile_store.add_portfolio("pf-tpl", order_ref="WZ-1", artifact="a.png",
                                    result="сделано", proof="t.me/x")
        profile_store.add_portfolio("pf-tpl", order_ref="WZ-1", artifact="b.png",
                                    result="переделано")
        items = profile_store.portfolio("pf-tpl")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["artifact"], "b.png")

    def test_missing_template(self):
        self.assertFalse(profile_store.add_portfolio("nope", order_ref="x")["ok"])


class IterationTests(StoreCase):
    def setUp(self):
        super().setUp()
        profile_store.create("iter-tpl")

    def test_add_and_clamp_score(self):
        profile_store.add_iteration("iter-tpl", "добавил проверку PDF",
                                    change="шаг 6", reason="брак", score=150)
        it = profile_store.iterations("iter-tpl")
        self.assertEqual(len(it), 1)
        self.assertEqual(it[0]["score"], 100)

    def test_negative_score_clamped(self):
        profile_store.add_iteration("iter-tpl", "x", score=-5)
        self.assertEqual(profile_store.iterations("iter-tpl")[0]["score"], 0)

    def test_empty_summary_refused(self):
        self.assertFalse(profile_store.add_iteration("iter-tpl", "  ")["ok"])


class OrderTests(StoreCase):
    def setUp(self):
        super().setUp()
        profile_store.create("ord-tpl")

    def test_attach_and_dedupe(self):
        order = {"source": "workzilla", "external_id": "22546102",
                 "title": "Упаковка"}
        profile_store.attach_order("ord-tpl", order, status="ready")
        profile_store.attach_order("ord-tpl", order, status="done")
        items = profile_store.orders("ord-tpl")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["status"], "done")

    def test_attach_without_ids_refused(self):
        self.assertFalse(profile_store.attach_order("ord-tpl", {"title": "x"})["ok"])

    def test_missing_template(self):
        self.assertFalse(profile_store.attach_order(
            "nope", {"source": "s", "external_id": "1"})["ok"])


class DossierTests(StoreCase):
    def test_full_dossier(self):
        profile_store.create("ds-tpl", title="Дизайн", kind="design")
        profile_store.put_skill("ds-tpl", "s1", body="b")
        profile_store.add_portfolio("ds-tpl", order_ref="WZ-2", artifact="x.png")
        profile_store.add_iteration("ds-tpl", "первая итерация")
        profile_store.attach_order("ds-tpl", {"source": "workzilla",
                                         "external_id": "1", "title": "t"})
        dos = profile_store.dossier("ds-tpl")
        self.assertEqual(dos["template"]["title"], "Дизайн")
        self.assertEqual(len(dos["skills"]), 1)
        self.assertEqual(len(dos["portfolio"]), 1)
        self.assertEqual(len(dos["iterations"]), 1)
        self.assertEqual(len(dos["orders"]), 1)

    def test_unknown_template_is_none(self):
        self.assertIsNone(profile_store.dossier("nope"))


if __name__ == "__main__":
    unittest.main()