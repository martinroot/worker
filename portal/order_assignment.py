# -*- coding: utf-8 -*-
"""Per-order Hermes profile assignment and native webhook intake."""
from __future__ import annotations

import copy
import hashlib
import json
import threading
import uuid
from typing import Any

ORDER_CHAT_ID = "-1004478446318"
OWNER_ID = "353169388"
TABLE = "hermes_order_assignments"
_SCHEMA_LOCK = threading.Lock()
_SCHEMA_READY = False


def _connect():
    import pymysql
    from app import DB
    settings = copy.copy(DB)
    settings.setdefault("cursorclass", pymysql.cursors.DictCursor)
    return pymysql.connect(**settings)


class AssignmentStore:
    """MariaDB-backed current assignment and last Hermes intake receipt per source-qualified order."""

    def __init__(self, connect_factory=_connect):
        self.connect_factory = connect_factory

    def ensure_schema(self) -> None:
        global _SCHEMA_READY
        if _SCHEMA_READY:
            return
        with _SCHEMA_LOCK:
            if _SCHEMA_READY:
                return
            conn = self.connect_factory()
            try:
                cur = conn.cursor()
                cur.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
                    source VARCHAR(64) NOT NULL,
                    external_id VARCHAR(191) NOT NULL,
                    profile_name VARCHAR(64) NOT NULL,
                    status VARCHAR(24) NOT NULL,
                    delivery_id VARCHAR(64) NOT NULL,
                    brief_sha256 CHAR(64) NOT NULL,
                    brief_length INT UNSIGNED NOT NULL,
                    assigned_by VARCHAR(32) NOT NULL,
                    assigned_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    submitted_at DATETIME NULL,
                    last_error VARCHAR(1000) NULL,
                    PRIMARY KEY (source, external_id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
                conn.commit()
                _SCHEMA_READY = True
            finally:
                conn.close()

    def get(self, source: str, external_id: str) -> dict | None:
        self.ensure_schema()
        conn = self.connect_factory()
        try:
            cur = conn.cursor()
            cur.execute(f"SELECT source,external_id,profile_name,status,delivery_id,brief_sha256,brief_length,assigned_by,assigned_at,submitted_at,last_error FROM {TABLE} WHERE source=%s AND external_id=%s",
                        (source, external_id))
            return cur.fetchone()
        finally:
            conn.close()

    def retarget_profile(self, old_name: str, new_name: str) -> int:
        """Keep per-order assignments valid when an actual Hermes profile is renamed."""
        self.ensure_schema()
        conn=self.connect_factory()
        try:
            cur=conn.cursor()
            cur.execute(f"UPDATE {TABLE} SET profile_name=%s WHERE profile_name=%s",(new_name,old_name))
            changed=int(getattr(cur,'rowcount',0) or 0)
            conn.commit()
            return changed
        finally:
            conn.close()

    def begin_dispatch(self, source: str, external_id: str, profile: str, delivery_id: str,
                       brief: str, user_id: int | str) -> dict:
        self.ensure_schema()
        digest = hashlib.sha256(brief.encode("utf-8")).hexdigest()
        conn = self.connect_factory()
        try:
            conn.begin()
            cur = conn.cursor()
            cur.execute(f"SELECT profile_name,status,delivery_id,brief_sha256 FROM {TABLE} WHERE source=%s AND external_id=%s FOR UPDATE",
                        (source, external_id))
            old = cur.fetchone()
            if old and old.get("status") == "dispatching":
                conn.rollback()
                return {"ok": False, "state": "dispatching", "profile": old.get("profile_name")}
            if (old and old.get("profile_name") == profile and old.get("status") == "submitted"
                    and old.get("brief_sha256") == digest):
                conn.rollback()
                return {"ok": False, "state": "submitted", "profile": profile,
                        "delivery_id": old.get("delivery_id")}
            cur.execute(f"""INSERT INTO {TABLE}
                (source,external_id,profile_name,status,delivery_id,brief_sha256,brief_length,assigned_by,last_error)
                VALUES (%s,%s,%s,'dispatching',%s,%s,%s,%s,NULL)
                ON DUPLICATE KEY UPDATE profile_name=VALUES(profile_name),status='dispatching',
                    delivery_id=VALUES(delivery_id),brief_sha256=VALUES(brief_sha256),
                    brief_length=VALUES(brief_length),assigned_by=VALUES(assigned_by),
                    assigned_at=CURRENT_TIMESTAMP,submitted_at=NULL,last_error=NULL""",
                (source, external_id, profile, delivery_id, digest, len(brief), str(user_id)))
            conn.commit()
            return {"ok": True, "delivery_id": delivery_id, "brief_sha256": digest}
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def finish_dispatch(self, source: str, external_id: str, delivery_id: str,
                        accepted: bool, error: str = "") -> None:
        self.ensure_schema()
        conn = self.connect_factory()
        try:
            cur = conn.cursor()
            cur.execute(f"""UPDATE {TABLE} SET status=%s,submitted_at=IF(%s='submitted',NOW(),NULL),last_error=%s
                WHERE source=%s AND external_id=%s AND delivery_id=%s""",
                ("submitted" if accepted else "failed", "submitted" if accepted else "failed",
                 (error or None)[:1000] if error else None, source, external_id, delivery_id))
            conn.commit()
        finally:
            conn.close()


STORE = AssignmentStore()


def get_assignment(source: str, external_id: str) -> dict | None:
    return STORE.get(source, external_id)


def _evaluation(order: dict) -> dict:
    try:
        analysis = order.get("analysis_json") or {}
        if isinstance(analysis, str):
            analysis = json.loads(analysis)
        if isinstance(analysis, str):
            analysis = json.loads(analysis)
        p2 = analysis.get("pass2") or {} if isinstance(analysis, dict) else {}
        if isinstance(p2, str):
            p2 = json.loads(p2)
        return p2 if isinstance(p2, dict) else {}
    except Exception:
        return {}


def dispatch_order(order: dict, profile: str, *, chat_id, user_id,
                   repository: AssignmentStore | Any = None,
                   profile_manager=None, intake=None) -> dict:
    """Assign the order, switch its Hermes profile, and inject its full TЗ as a signed native webhook event."""
    import profile_switch
    import hermes_order_intake

    manager = profile_manager or profile_switch.MANAGER
    intake = intake or hermes_order_intake
    repo = repository or STORE
    if str(chat_id) != ORDER_CHAT_ID or str(user_id) != OWNER_ID:
        return {"ok": False, "message": "Назначать профиль и отправлять ТЗ может владелец только в чате заказов."}
    source = str(order.get("source") or "")
    external_id = str(order.get("external_id") or "")
    description = str(order.get("description") or "")
    if not source or not external_id:
        return {"ok": False, "message": "В заказе отсутствует source или external_id; не отправляю пустой ID."}
    if not description.strip():
        return {"ok": False, "message": "В заказе нет текста ТЗ; профиль не переключал и пустой запуск не создавал."}
    if profile not in {p["name"] for p in manager.profiles()}:
        return {"ok": False, "message": "Неизвестный Hermes-профиль: " + str(profile)}

    delivery_id = uuid.uuid4().hex
    evaluation = _evaluation(order)
    payload = intake.build_order_payload(order, evaluation, delivery_id)
    brief_snapshot = json.dumps({
        "order_id": payload.get("order_id"), "title": payload.get("title"),
        "context_schema": 1,
        "price": payload.get("price"), "currency": payload.get("currency"),
        "project_url": payload.get("project_url"), "description": payload.get("description"),
        "plan": payload.get("plan"), "attachments": payload.get("attachments"),
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    begin = repo.begin_dispatch(source, external_id, profile, delivery_id, brief_snapshot, user_id)
    if not begin.get("ok"):
        state = begin.get("state")
        if state == "submitted":
            return {"ok": False, "message": "Этот заказ уже передан в профиль %s (delivery %s); повтор не отправлял." %
                    (begin.get("profile"), begin.get("delivery_id"))}
        return {"ok": False, "message": "Передача этого заказа уже выполняется в профиле %s." % begin.get("profile", "?")}

    try:
        profile_dir = manager.profile_root / profile
        context_path = intake.persist_order_context(profile_dir, payload)
        intake.ensure_profile_skill(profile_dir)
        payload["context_path"] = str(context_path)
        was_active = manager.active_profile() == profile
        changed_route = intake.ensure_profile_route(profile, profile_dir, manager.hermes_cli,
                                                    runner=manager.runner)
        switched = manager.switch(profile, chat_id=chat_id, user_id=user_id)
        if not switched.get("ok"):
            repo.finish_dispatch(source, external_id, delivery_id, False, switched.get("message", "profile switch failed"))
            return {"ok": False, "message": switched.get("message", "Не удалось переключить Hermes-профиль.")}
        # If this is the already-active profile, route/config changes require a gateway reload.
        if changed_route and was_active:
            restarted = manager.restart_profile(profile)
            if not restarted.get("ok"):
                repo.finish_dispatch(source, external_id, delivery_id, False, restarted.get("message", "gateway restart failed"))
                return {"ok": False, "message": restarted.get("message", "Webhook не применился; перезапусти профиль.")}
        sent = intake.submit_order(profile, manager.profile_root / profile, payload)
        if not sent.get("ok"):
            repo.finish_dispatch(source, external_id, delivery_id, False, sent.get("message", "native Hermes webhook rejected"))
            return {"ok": False, "message": "Профиль %s активен, но Hermes не принял ТЗ: %s" %
                    (profile, sent.get("message", sent.get("status", "unknown error")))}
        repo.finish_dispatch(source, external_id, delivery_id, True)
        return {"ok": True, "profile": profile, "delivery_id": sent.get("delivery_id", delivery_id),
                "message": "Заказ %s назначен профилю %s; полное ТЗ передано в нативную Hermes-сессию (delivery %s)." %
                           (external_id, profile, sent.get("delivery_id", delivery_id))}
    except Exception as exc:
        repo.finish_dispatch(source, external_id, delivery_id, False, str(exc)[:900])
        return {"ok": False, "message": "Не удалось передать заказ в Hermes-профиль %s: %s" % (profile, str(exc)[:180])}
