# -*- coding: utf-8 -*-
"""Профили-шаблоны: компетенции, которые копятся из заказов.

Владелец: «нам нужно на портале полный разбор профилей-шаблонов. MD / Скилы /
Агенты / Портфолио / Заказы / Итерации-обучений. Сделай прям раздел большой,
для работы. Нужно прям в базе учиться вести и описывать профили и их
компетенции».

Модель данных (всё в MySQL, чтобы описание профиля жило в базе, а не в голове):

  profile_templates      — сам шаблон: имя, тип, модель, статус, описание, MD
  profile_skills         — скиллы шаблона: имя, версия, тело, статус
  profile_portfolio      — портфолио: артефакт и что доказано на заказе
  profile_iterations     — итерации обучения: что изменили и зачем
  profile_template_orders — какие заказы шли по этому шаблону

Ключевая идея: шаблон — живой документ. Каждая выполненная работа добавляет
строки в портфолио/итерации, а не переписывает шаблон целиком.
"""
from __future__ import annotations

import copy
import json
import re
from datetime import datetime, timezone

KINDS = ("design", "video", "text", "dev", "browser", "retouch", "seo",
         "manager")
STATUSES = ("draft", "active", "retired")

_SAFE = re.compile(r"^[a-z][a-z0-9_-]{1,47}$")

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS profile_templates (
        id INT UNSIGNED NOT NULL AUTO_INCREMENT,
        name VARCHAR(48) NOT NULL,
        title VARCHAR(191) NOT NULL DEFAULT '',
        kind VARCHAR(24) NOT NULL DEFAULT 'manager',
        model VARCHAR(120) NOT NULL DEFAULT '',
        status VARCHAR(16) NOT NULL DEFAULT 'draft',
        description TEXT NULL,
        knowledge_md MEDIUMTEXT NULL,
        keywords VARCHAR(500) NOT NULL DEFAULT '',
        origin VARCHAR(120) NOT NULL DEFAULT '',
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            ON UPDATE CURRENT_TIMESTAMP,
        PRIMARY KEY (id),
        UNIQUE KEY ux_profile_templates_name (name),
        KEY ix_profile_templates_kind (kind),
        KEY ix_profile_templates_status (status)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS profile_skills (
        id INT UNSIGNED NOT NULL AUTO_INCREMENT,
        template_id INT UNSIGNED NOT NULL,
        name VARCHAR(120) NOT NULL,
        description VARCHAR(400) NOT NULL DEFAULT '',
        body MEDIUMTEXT NULL,
        version INT UNSIGNED NOT NULL DEFAULT 1,
        status VARCHAR(16) NOT NULL DEFAULT 'active',
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            ON UPDATE CURRENT_TIMESTAMP,
        PRIMARY KEY (id),
        UNIQUE KEY ux_profile_skills (template_id, name),
        KEY ix_profile_skills_status (status)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS profile_portfolio (
        id INT UNSIGNED NOT NULL AUTO_INCREMENT,
        template_id INT UNSIGNED NOT NULL,
        order_ref VARCHAR(120) NOT NULL DEFAULT '',
        artifact VARCHAR(191) NOT NULL DEFAULT '',
        result TEXT NULL,
        proof VARCHAR(191) NOT NULL DEFAULT '',
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (id),
        KEY ix_profile_portfolio_tpl (template_id),
        UNIQUE KEY ux_profile_portfolio_ref (template_id, order_ref)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS profile_iterations (
        id INT UNSIGNED NOT NULL AUTO_INCREMENT,
        template_id INT UNSIGNED NOT NULL,
        summary VARCHAR(500) NOT NULL,
        change_note MEDIUMTEXT NULL,
        reason VARCHAR(500) NOT NULL DEFAULT '',
        order_ref VARCHAR(120) NOT NULL DEFAULT '',
        score INT NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (id),
        KEY ix_profile_iterations_tpl (template_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS profile_template_orders (
        id INT UNSIGNED NOT NULL AUTO_INCREMENT,
        template_id INT UNSIGNED NOT NULL,
        source VARCHAR(48) NOT NULL DEFAULT '',
        external_id VARCHAR(120) NOT NULL,
        title VARCHAR(300) NOT NULL DEFAULT '',
        status VARCHAR(24) NOT NULL DEFAULT '',
        closed_at DATETIME NULL,
        PRIMARY KEY (id),
        UNIQUE KEY ux_profile_order (template_id, source, external_id),
        KEY ix_profile_order_tpl (template_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
)

_READY = False


def _conn():
    import pymysql
    from app import DB
    cfg = copy.copy(DB)
    cfg.setdefault("cursorclass", pymysql.cursors.DictCursor)
    return pymysql.connect(**cfg, autocommit=True)


def ensure_schema() -> None:
    global _READY
    if _READY:
        return
    conn = _conn()
    try:
        cur = conn.cursor()
        for ddl in _SCHEMA:
            cur.execute(ddl)
        _READY = True
    finally:
        conn.close()


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")


def _valid_name(name: str) -> bool:
    return bool(_SAFE.match(str(name or "").strip().lower()))


def _row_dict(row) -> dict | None:
    if not row:
        return None
    for key, val in list(row.items()):
        if hasattr(val, "isoformat"):
            row[key] = val.isoformat(sep=" ")
    return row


# ---------------------------------------------------------------- шаблоны


def create(name: str, *, title: str = "", kind: str = "manager",
           model: str = "", description: str = "", knowledge_md: str = "",
           keywords: str = "", origin: str = "") -> dict:
    """Создаёт шаблон. Повторный вызов с тем же именем обновляет поля."""
    ensure_schema()
    slug = str(name or "").strip().lower()
    if not _valid_name(slug):
        return {"ok": False, "error": "Имя шаблона: латиница, 2-48 символов."}
    kind = kind if kind in KINDS else "manager"
    conn = _conn()
    try:
        cur = conn.cursor()
        # UPDATE-then-INSERT вместо ON DUPLICATE KEY UPDATE: работает и в MySQL,
        # и в sqlite (на нём гоняются тесты).
        cur.execute(
            "UPDATE profile_templates SET title=%s, kind=%s, model=%s, "
            "description=%s, knowledge_md=%s, keywords=%s WHERE name=%s",
            (title or slug, kind, model, description or None,
             knowledge_md or None, keywords or "", slug))
        if cur.rowcount:
            cur.execute("SELECT id FROM profile_templates WHERE name=%s", (slug,))
            tid = cur.fetchone()["id"]
        else:
            cur.execute(
                "INSERT INTO profile_templates "
                "(name,title,kind,model,status,description,knowledge_md,keywords,origin) "
                "VALUES (%s,%s,%s,%s,'draft',%s,%s,%s,%s)",
                (slug, title or slug, kind, model, description or None,
                 knowledge_md or None, keywords or "", origin or ""))
            tid = cur.lastrowid
    finally:
        conn.close()
    return {"ok": True, "id": tid, "name": slug}


def get(name: str) -> dict | None:
    ensure_schema()
    conn = _conn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM profile_templates WHERE name=%s", (name,))
        return _row_dict(cur.fetchone())
    finally:
        conn.close()


def update(name: str, **fields) -> dict:
    """Меняет переданные поля шаблона (title, kind, model, status, тексты)."""
    ensure_schema()
    allowed = {"title", "kind", "model", "status", "description",
               "knowledge_md", "keywords"}
    data = {k: v for k, v in fields.items() if k in allowed}
    if not data:
        return {"ok": False, "error": "Нечего менять."}
    if data.get("kind") and data["kind"] not in KINDS:
        return {"ok": False, "error": "Неизвестный тип шаблона: %s" % data["kind"]}
    if data.get("status") and data["status"] not in STATUSES:
        return {"ok": False, "error": "Неизвестный статус: %s" % data["status"]}
    conn = _conn()
    try:
        cur = conn.cursor()
        sets = ", ".join("%s=%%s" % k for k in data)
        cur.execute("UPDATE profile_templates SET %s WHERE name=%%s"
                    % sets, list(data.values()) + [name])
        ok = cur.rowcount > 0
    finally:
        conn.close()
    return {"ok": ok, "name": name}


def list_templates(status: str = "") -> list[dict]:
    ensure_schema()
    conn = _conn()
    try:
        cur = conn.cursor()
        sql = ("SELECT t.*, "
               "(SELECT COUNT(*) FROM profile_skills s WHERE s.template_id=t.id "
               " AND s.status='active') AS skills_count, "
               "(SELECT COUNT(*) FROM profile_portfolio p WHERE p.template_id=t.id) "
               " AS portfolio_count, "
               "(SELECT COUNT(*) FROM profile_iterations i WHERE i.template_id=t.id) "
               " AS iterations_count, "
               "(SELECT COUNT(*) FROM profile_template_orders o WHERE o.template_id=t.id) "
               " AS orders_count "
               "FROM profile_templates t")
        args = []
        if status:
            sql += " WHERE t.status=%s"
            args.append(status)
        sql += " ORDER BY t.updated_at DESC"
        cur.execute(sql, args)
        return [_row_dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def _tid(name: str) -> int | None:
    row = get(name)
    return int(row["id"]) if row else None


# ---------------------------------------------------------------- скиллы


def put_skill(template: str, skill_name: str, *, description: str = "",
              body: str = "", status: str = "active") -> dict:
    """Добавляет/обновляет скилл шаблона, поднимая версию при изменении тела."""
    ensure_schema()
    tid = _tid(template)
    if not tid:
        return {"ok": False, "error": "Шаблон не найден: %s" % template}
    name = str(skill_name or "").strip()
    if not name:
        return {"ok": False, "error": "Пустое имя скилла."}
    conn = _conn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT id, body FROM profile_skills "
                    "WHERE template_id=%s AND name=%s", (tid, name))
        row = cur.fetchone()
        if row:
            bump = (row["body"] or "") != (body or "")
            cur.execute(
                "UPDATE profile_skills SET description=%s, body=%s, status=%s, "
                "version=version+%s WHERE id=%s",
                (description or "", body or "", status, 1 if bump else 0, row["id"]))
            sid = row["id"]
        else:
            cur.execute(
                "INSERT INTO profile_skills (template_id,name,description,body,status) "
                "VALUES (%s,%s,%s,%s,%s)",
                (tid, name, description or "", body or "", status))
            sid = cur.lastrowid
    finally:
        conn.close()
    return {"ok": True, "id": sid, "template": template, "skill": name}


def skills(template: str) -> list[dict]:
    ensure_schema()
    tid = _tid(template)
    if not tid:
        return []
    conn = _conn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM profile_skills WHERE template_id=%s "
                    "ORDER BY status DESC, name", (tid,))
        return [_row_dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def delete_skill(template: str, skill_id: int) -> dict:
    ensure_schema()
    tid = _tid(template)
    if not tid:
        return {"ok": False, "error": "Шаблон не найден."}
    conn = _conn()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM profile_skills WHERE id=%s AND template_id=%s",
                    (int(skill_id), tid))
        ok = cur.rowcount > 0
    finally:
        conn.close()
    return {"ok": ok}


# ---------------------------------------------------------------- портфолио


def add_portfolio(template: str, *, order_ref: str, artifact: str = "",
                  result: str = "", proof: str = "") -> dict:
    """Артефакт в портфолио: ссылка на заказ + что именно сделано."""
    ensure_schema()
    tid = _tid(template)
    if not tid:
        return {"ok": False, "error": "Шаблон не найден: %s" % template}
    conn = _conn()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE profile_portfolio SET artifact=%s, result=%s, proof=%s "
            "WHERE template_id=%s AND order_ref=%s",
            (str(artifact or "")[:191], result or None, str(proof or "")[:191],
             tid, str(order_ref or "")[:120]))
        if not cur.rowcount:
            cur.execute(
                "INSERT INTO profile_portfolio "
                "(template_id,order_ref,artifact,result,proof) "
                "VALUES (%s,%s,%s,%s,%s)",
                (tid, str(order_ref or "")[:120], str(artifact or "")[:191],
                 result or None, str(proof or "")[:191]))
        pid = cur.lastrowid
    finally:
        conn.close()
    return {"ok": True, "id": pid, "template": template}


def portfolio(template: str) -> list[dict]:
    ensure_schema()
    tid = _tid(template)
    if not tid:
        return []
    conn = _conn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM profile_portfolio WHERE template_id=%s "
                    "ORDER BY id DESC", (tid,))
        return [_row_dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


# ---------------------------------------------------------------- итерации


def add_iteration(template: str, summary: str, *, change: str = "",
                  reason: str = "", order_ref: str = "",
                  score: int | None = None) -> dict:
    """Итерация обучения: что изменили, зачем, на каком заказе."""
    ensure_schema()
    tid = _tid(template)
    if not tid:
        return {"ok": False, "error": "Шаблон не найден: %s" % template}
    if not str(summary or "").strip():
        return {"ok": False, "error": "Пустое описание итерации."}
    if score is not None:
        try:
            score = max(0, min(100, int(score)))
        except Exception:
            score = None
    conn = _conn()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO profile_iterations "
            "(template_id,summary,change_note,reason,order_ref,score) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (tid, str(summary)[:500], change or None,
             str(reason or "")[:500], str(order_ref or "")[:120], score))
        iid = cur.lastrowid
    finally:
        conn.close()
    return {"ok": True, "id": iid, "template": template}


def iterations(template: str) -> list[dict]:
    ensure_schema()
    tid = _tid(template)
    if not tid:
        return []
    conn = _conn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM profile_iterations WHERE template_id=%s "
                    "ORDER BY id DESC", (tid,))
        return [_row_dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


# ---------------------------------------------------------------- заказы


def attach_order(template: str, order: dict, *, status: str = "") -> dict:
    """Привязывает заказ к шаблону — из этого растёт история и портфолио."""
    ensure_schema()
    tid = _tid(template)
    if not tid:
        return {"ok": False, "error": "Шаблон не найден: %s" % template}
    source = str(order.get("source") or "")
    external = str(order.get("external_id") or "")
    if not source or not external:
        return {"ok": False, "error": "У заказа нет source/external_id."}
    conn = _conn()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE profile_template_orders SET title=%s, status=%s "
            "WHERE template_id=%s AND source=%s AND external_id=%s",
            (str(order.get("title") or "")[:300],
             str(status or order.get("status") or ""), tid, source, external))
        if not cur.rowcount:
            cur.execute(
                "INSERT INTO profile_template_orders "
                "(template_id,source,external_id,title,status) "
                "VALUES (%s,%s,%s,%s,%s)",
                (tid, source, external, str(order.get("title") or "")[:300],
                 str(status or order.get("status") or "")))
        oid = cur.lastrowid
    finally:
        conn.close()
    return {"ok": True, "id": oid, "template": template}


def orders(template: str) -> list[dict]:
    ensure_schema()
    tid = _tid(template)
    if not tid:
        return []
    conn = _conn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM profile_template_orders WHERE template_id=%s "
                    "ORDER BY id DESC", (tid,))
        return [_row_dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


# ---------------------------------------------------------------- сборка


def dossier(name: str) -> dict | None:
    """Полное досье шаблона: MD + скиллы + портфолио + заказы + итерации."""
    tpl = get(name)
    if not tpl:
        return None
    return {
        "template": tpl,
        "skills": skills(name),
        "portfolio": portfolio(name),
        "iterations": iterations(name),
        "orders": orders(name),
    }


def stats() -> dict:
    """Сводка для раздела: сколько шаблонов, скиллов, заказов, итераций."""
    ensure_schema()
    conn = _conn()
    try:
        cur = conn.cursor()
        out = {}
        for key, sql in (
            ("templates", "SELECT COUNT(*) c FROM profile_templates"),
            ("skills", "SELECT COUNT(*) c FROM profile_skills"),
            ("portfolio", "SELECT COUNT(*) c FROM profile_portfolio"),
            ("iterations", "SELECT COUNT(*) c FROM profile_iterations"),
            ("orders", "SELECT COUNT(*) c FROM profile_template_orders"),
        ):
            cur.execute(sql)
            out[key] = cur.fetchone()["c"]
        cur.execute("SELECT kind, COUNT(*) c FROM profile_templates GROUP BY kind")
        out["by_kind"] = {r["kind"]: r["c"] for r in cur.fetchall()}
    finally:
        conn.close()
    return out