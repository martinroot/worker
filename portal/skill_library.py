"""Автономный каталог скиллов JobLock: теги, поиск, группировка.

НЕ связан с профилями/шаблонами. Просто структурированная база готовых
скиллов, из которых в будущем будут конструироваться пейплайны.

Поддерживает SQLite (тесты, DB_PATH='*.db') и MySQL (прод, DB_PATH='joblock').
"""
import os
import re

try:
    import pymysql
    from pymysql.cursors import DictCursor
except ImportError:  # pragma: no cover
    pymysql = None
    DictCursor = None
import sqlite3

DB_PATH = os.environ.get("JOBLOCK_DB", "joblock")
_SQLITE = lambda: str(DB_PATH).endswith(".db")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS skill_catalog (
    id          {AUTOINC} PRIMARY KEY,
    name        VARCHAR(120) NOT NULL UNIQUE,
    description VARCHAR(400) NOT NULL DEFAULT '',
    source      VARCHAR(40)  NOT NULL DEFAULT 'local',
    owner       VARCHAR(80)  NOT NULL DEFAULT '',
    path        VARCHAR(300) NOT NULL DEFAULT '',
    body        MEDIUMTEXT   NOT NULL,
    version     INT UNSIGNED NOT NULL DEFAULT 1,
    status      VARCHAR(16)  NOT NULL DEFAULT 'active',
    created_at  DATETIME,
    updated_at  DATETIME
);
CREATE TABLE IF NOT EXISTS skill_tags (
    id      {AUTOINC} PRIMARY KEY,
    skill   VARCHAR(120) NOT NULL,
    tag     VARCHAR(60)  NOT NULL,
    UNIQUE(skill, tag)
);
CREATE INDEX IF NOT EXISTS idx_skill_tags_tag ON skill_tags(tag);
"""


def _q(sql, kind):
    return sql.replace("%s", "?") if kind == "sqlite" else sql


class _Cur:
    """Адаптер: mysql %s -> sqlite ? без правки каждого запроса."""
    def __init__(self, cur, kind):
        self._c, self._k = cur, kind

    def execute(self, sql, args=()):
        return self._c.execute(_q(sql, self._k), args)

    def fetchone(self):
        return self._c.fetchone()

    def fetchall(self):
        return self._c.fetchall()


def _conn():
    if _SQLITE():
        c = sqlite3.connect(DB_PATH)
        c.row_factory = sqlite3.Row
        return c, "sqlite"
    if pymysql is None:
        raise RuntimeError("pymysql required for MySQL DB")
    return pymysql.connect(host="127.0.0.1", user="root", password="",
                           database=str(DB_PATH), charset="utf8mb4",
                           cursorclass=DictCursor), "mysql"


def ensure_schema():
    c, kind = _conn()
    auto = "INTEGER" if kind == "sqlite" else "INT(10) UNSIGNED AUTO_INCREMENT"
    sql = _SCHEMA.replace("{AUTOINC}", auto)
    if kind == "sqlite":
        sql = sql.replace("MEDIUMTEXT", "TEXT")
        sql = sql.replace("DATETIME", "TEXT")
    cur = c.cursor()
    for stmt in [s.strip() for s in sql.split(";") if s.strip()]:
        cur.execute(stmt)
    c.commit()
    c.close()


def _now():
    from datetime import datetime
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _tags_of(cur, name):
    cur.execute("SELECT tag FROM skill_tags WHERE skill=%s ORDER BY tag", (name,))
    return [r["tag"] for r in cur.fetchall()]


def _pack(cur, row):
    d = dict(row)
    d["tags"] = _tags_of(cur, d["name"])
    return d


def upsert(name, *, description="", tags=(), source="local", owner="",
           path="", body="", version=1, status="active"):
    """Добавить или обновить скилл. Теги заменяются целиком."""
    if not name or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./-]{0,119}", name):
        raise ValueError("invalid skill name: %r" % name)
    c, kind = _conn()
    cur = _Cur(c.cursor(), kind)
    now = _now()
    cur.execute("SELECT id FROM skill_catalog WHERE name=%s", (name,))
    exists = cur.fetchone()
    if exists:
        cur.execute(
            "UPDATE skill_catalog SET description=%s, source=%s, owner=%s, "
            "path=%s, body=%s, version=%s, status=%s, updated_at=%s WHERE name=%s",
            (description, source, owner, path, body, version, status, now, name))
    else:
        cur.execute(
            "INSERT INTO skill_catalog (name,description,source,owner,path,body,"
            "version,status,created_at,updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (name, description, source, owner, path, body, version, status, now, now))
    cur.execute("DELETE FROM skill_tags WHERE skill=%s", (name,))
    for tag in sorted(set(t.strip().lower() for t in tags if t and t.strip())):
        cur.execute("INSERT INTO skill_tags (skill,tag) VALUES (%s,%s)", (name, tag))
    c.commit()
    c.close()
    return get(name)


def get(name):
    c, kind = _conn()
    cur = _Cur(c.cursor(), kind)
    cur.execute("SELECT * FROM skill_catalog WHERE name=%s", (name,))
    row = cur.fetchone()
    out = _pack(cur, row) if row else None
    c.close()
    return out


def all_skills(status="active"):
    c, kind = _conn()
    cur = _Cur(c.cursor(), kind)
    cur.execute("SELECT * FROM skill_catalog WHERE status=%s ORDER BY name", (status,))
    out = [_pack(cur, r) for r in cur.fetchall()]
    c.close()
    return out


def search(tag="", q=""):
    c, kind = _conn()
    cur = _Cur(c.cursor(), kind)
    if tag:
        cur.execute(
            "SELECT s.* FROM skill_catalog s JOIN skill_tags t ON t.skill=s.name "
            "WHERE t.tag=%s AND s.status='active' ORDER BY s.name", (tag.lower(),))
    elif q:
        like = "%" + q.lower() + "%"
        cur.execute(
            "SELECT DISTINCT s.* FROM skill_catalog s LEFT JOIN skill_tags t "
            "ON t.skill=s.name WHERE s.status='active' AND "
            "(LOWER(s.name) LIKE %s OR LOWER(s.description) LIKE %s OR t.tag LIKE %s) "
            "ORDER BY s.name", (like, like, like))
    else:
        cur.execute("SELECT * FROM skill_catalog WHERE status='active' ORDER BY name")
    out = [_pack(cur, r) for r in cur.fetchall()]
    c.close()
    return out


def by_tag():
    c, kind = _conn()
    cur = _Cur(c.cursor(), kind)
    cur.execute(
        "SELECT t.tag, s.name FROM skill_tags t JOIN skill_catalog s "
        "ON s.name=t.skill WHERE s.status='active' ORDER BY t.tag, s.name")
    grouped = {}
    for r in cur.fetchall():
        grouped.setdefault(r["tag"], []).append(r["name"])
    c.close()
    return grouped


def stats():
    c, kind = _conn()
    cur = _Cur(c.cursor(), kind)
    cur.execute("SELECT COUNT(*) n FROM skill_catalog WHERE status='active'")
    total = cur.fetchone()["n"]
    cur.execute("SELECT source, COUNT(*) n FROM skill_catalog WHERE status='active' GROUP BY source")
    sources = {r["source"]: r["n"] for r in cur.fetchall()}
    cur.execute("SELECT tag, COUNT(*) n FROM skill_tags GROUP BY tag")
    tags = {r["tag"]: r["n"] for r in cur.fetchall()}
    c.close()
    return {"total": total, "sources": sources, "tags": tags}


def delete(name):
    c, kind = _conn()
    cur = _Cur(c.cursor(), kind)
    cur.execute("DELETE FROM skill_tags WHERE skill=%s", (name,))
    cur.execute("DELETE FROM skill_catalog WHERE name=%s", (name,))
    c.commit()
    c.close()
