"""Per-order Hermes profiles: own template, own history, own material.

Задача владельца (17.11): «из шаблона Профиля делать заказ со своей историей
+ заказчик, контекст, инструменты. Чтобы в любой момент возобновить нужный
профиль с историей, материалом — повторно и продолжить работу с заказом с того
места, где остановился».

Ключевая идея: у каждого заказа СВОЙ профиль Hermes (клон шаблона), поэтому
история чата, контекст и материалы не смешиваются между заказами. Профиль
создаётся один раз на заказ, переиспользуется при каждом возврате и хранит
checkpoint — на чём остановились.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

TABLE = "order_profiles"
#: Профиль заказа — это клон шаблона, имя детерминировано от номера заказа.
SLUG_PREFIX = "ord-"
_SAFE_SLUG = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")


def _connect():
    import pymysql
    from app import DB
    import copy
    cfg = copy.copy(DB)
    cfg.setdefault("cursorclass", pymysql.cursors.DictCursor)
    return pymysql.connect(**cfg, autocommit=True)


_SCHEMA_READY = False


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")


def slug_for(order: dict) -> str:
    """Стабильное латинское имя профиля для заказа.

    Основано на order_number (у негоуже есть source-префикс), с откатом на
    source+external_id. Имя ограничено 32 символами и проверяется тем же
    regex'ом, что и обычные профили, иначе Hermes его не примет.
    """
    number = str(order.get("order_number") or "").strip()
    source = str(order.get("source") or "").strip()
    external = str(order.get("external_id") or "").strip()
    raw = number or f"{source}-{external}"
    slug = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")
    slug = (SLUG_PREFIX + slug)[:32].rstrip("-")
    return slug


def ensure_schema() -> None:
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
            source VARCHAR(64) NOT NULL,
            external_id VARCHAR(191) NOT NULL,
            profile_name VARCHAR(64) NOT NULL,
            template VARCHAR(64) NOT NULL,
            status VARCHAR(24) NOT NULL DEFAULT 'ready',
            checkpoint MEDIUMTEXT NULL,
            checkpoint_at DATETIME NULL,
            resume_count INT UNSIGNED NOT NULL DEFAULT 0,
            last_resumed_at DATETIME NULL,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            PRIMARY KEY (source, external_id),
            KEY ix_order_profiles_status (status)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
        conn.commit()
        _SCHEMA_READY = True
    finally:
        conn.close()


def get(source: str, external_id: str) -> dict | None:
    ensure_schema()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            f"SELECT source,external_id,profile_name,template,status,checkpoint,"
            f"checkpoint_at,resume_count,last_resumed_at,created_at,updated_at "
            f"FROM {TABLE} WHERE source=%s AND external_id=%s", (source, external_id))
        row = cur.fetchone()
        if not row:
            return None
        for key in ("checkpoint_at", "last_resumed_at", "created_at", "updated_at"):
            if hasattr(row.get(key), "isoformat"):
                row[key] = row[key].isoformat(sep=" ")
        return row
    finally:
        conn.close()


def list_profiles() -> list[dict]:
    """Все заказы со своими профилями — для меню «Hermes · история»."""
    ensure_schema()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            f"SELECT source,external_id,profile_name,template,status,checkpoint,"
            f"checkpoint_at,resume_count,last_resumed_at,created_at,updated_at "
            f"FROM {TABLE} ORDER BY updated_at DESC LIMIT 200")
        rows = cur.fetchall()
    finally:
        conn.close()
    out = []
    for row in rows:
        for key in ("checkpoint_at", "last_resumed_at", "created_at", "updated_at"):
            if hasattr(row.get(key), "isoformat"):
                row[key] = row[key].isoformat(sep=" ")
        out.append(row)
    return out


def mark_ready(source: str, external_id: str, checkpoint: str = "", note: str = "") -> bool:
    """Фиксирует, что профиль заказа собран и готов к работе."""
    ensure_schema()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            f"UPDATE {TABLE} SET status='ready',checkpoint=%s,checkpoint_at=NOW() "
            f"WHERE source=%s AND external_id=%s",
            ((checkpoint or note or "")[:2000] or None, source, external_id))
        return cur.rowcount == 1
    finally:
        conn.close()


def record_checkpoint(source: str, external_id: str, checkpoint: str,
                      status: str = "running") -> bool:
    """Сохраняет, на чём остановились — чтобы продолжить с этого места."""
    ensure_schema()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            f"UPDATE {TABLE} SET checkpoint=%s,checkpoint_at=NOW(),status=%s "
            f"WHERE source=%s AND external_id=%s",
            (str(checkpoint)[:2000], status, source, external_id))
        return cur.rowcount == 1
    finally:
        conn.close()


def mark_resumed(source: str, external_id: str) -> bool:
    ensure_schema()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            f"UPDATE {TABLE} SET resume_count=resume_count+1,last_resumed_at=NOW(),"
            f"status='running' WHERE source=%s AND external_id=%s",
            (source, external_id))
        return cur.rowcount == 1
    finally:
        conn.close()


def material_paths(profile_root: Path, profile: str) -> dict[str, str]:
    """Где лежат контекст и материалы конкретного профиля заказа."""
    base = Path(profile_root) / profile
    return {
        "profile_dir": str(base),
        "active_order": str(base / "joblock_orders" / "active_order.json"),
        "orders_dir": str(base / "joblock_orders"),
        "skills": str(base / "skills"),
        "memories": str(base / "memories"),
    }


def provision(order: dict, template: str, *, chat_id, user_id,
              profile_manager=None, intake=None) -> dict:
    """Создаёт (или возвращает) профиль Hermes для этого заказа.

    Профиль — клон шаблона: свои инструменты/скиллы, но ЧИСТАЯ история чата,
    потому что это отдельный заказ. Контекст заказа пишется из полного ТЗ,
    чтобы агент стартовал с материалами, а не с пустого листа.
    """
    import profile_switch
    import hermes_order_intake

    manager = profile_manager or profile_switch.MANAGER
    intake_mod = intake or hermes_order_intake
    profile_root = Path(manager.profile_root)
    source = str(order.get("source") or "")
    external_id = str(order.get("external_id") or "")
    if not source or not external_id:
        return {"ok": False, "message": "У заказа нет source/external_id."}
    if not str(order.get("description") or "").strip():
        return {"ok": False, "message": "У заказа нет текста ТЗ — профиль не создавал."}

    known = {p["name"] for p in manager.profiles()}
    if template not in known:
        return {"ok": False, "message": "Шаблон не найден: " + str(template)}

    slug = slug_for(order)
    existing = get(source, external_id)
    if existing:
        return {"ok": True, "profile": existing["profile_name"], "created": False,
                "checkpoint": existing.get("checkpoint") or "",
                "message": "Профиль заказа уже существует: %s" % existing["profile_name"]}

    if slug in known:
        return {"ok": False,
                "message": "Имя профиля %s уже занято другим профилем; переименуй шаблон." % slug}

    try:
        created = manager.fork_profile(template, slug,
                                       "Профиль заказа %s" % (order.get("order_number") or external_id),
                                       chat_id=chat_id, user_id=user_id)
        if not created.get("ok"):
            return {"ok": False, "message": created.get("message", "Не удалось создать профиль заказа.")}

        profile_dir = profile_root / slug
        # Каждый заказ — с чистого листа: чужая память и история шаблона
        # не должны переезжать в профиль заказа (иначе контексты пересекаются).
        try:
            import clean_profile
            clean_profile.sanitize(profile_dir, order=order)
        except Exception as exc:
            print("order_profiles: не вычистил профиль %s: %s" % (slug, str(exc)[:120]))

        payload = intake_mod.build_order_payload(order, {}, uuid.uuid4().hex)
        intake_mod.persist_order_context(profile_dir, payload)
        intake_mod.ensure_profile_skill(profile_dir)

        conn = _connect()
        try:
            cur = conn.cursor()
            cur.execute(
                f"INSERT INTO {TABLE} (source,external_id,profile_name,template,status,"
                f"checkpoint,checkpoint_at,created_at,updated_at) "
                f"VALUES (%s,%s,%s,%s,'ready',%s,NOW(),NOW(),NOW())",
                (source, external_id, slug, template,
                 ("старт: ТЗ загружено, работа не начата")[:2000]))
        finally:
            conn.close()
        return {"ok": True, "profile": slug, "created": True,
                "materials": material_paths(profile_root, slug),
                "message": "Создан профиль заказа %s из шаблона %s; ТЗ загружено." % (slug, template)}
    except Exception as exc:
        return {"ok": False, "message": "Не удалось создать профиль заказа: " + str(exc)[:200]}


def resume(order: dict, *, chat_id, user_id, profile_manager=None) -> dict:
    """Возобновляет профиль заказа: возвращает профиль, чекпойнт и материалы."""
    import profile_switch
    manager = profile_manager or profile_switch.MANAGER
    profile_root = Path(manager.profile_root)
    source = str(order.get("source") or "")
    external_id = str(order.get("external_id") or "")
    row = get(source, external_id)
    if not row:
        return {"ok": False, "message": "У этого заказа ещё нет своего профиля."}
    if row["profile_name"] not in {p["name"] for p in manager.profiles()}:
        return {"ok": False,
                "message": "Профиль %s не найден на диске (удалён?)." % row["profile_name"]}
    switched = manager.switch(row["profile_name"], chat_id=chat_id, user_id=user_id)
    if not switched.get("ok"):
        return {"ok": False, "message": switched.get("message", "Не удалось переключить профиль.")}
    mark_resumed(source, external_id)
    return {"ok": True, "profile": row["profile_name"], "checkpoint": row.get("checkpoint") or "",
            "materials": material_paths(profile_root, row["profile_name"]),
            "message": "Профиль %s активен; продолжаю с: %s" % (
                row["profile_name"], (row.get("checkpoint") or "начало")[:120])}