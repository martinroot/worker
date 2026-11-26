# -*- coding: utf-8 -*-
"""Persistent, idempotent proposal drafts and approval state."""
from __future__ import annotations

import copy
import json
import re
import uuid


def _connect():
    import pymysql
    from app import DB
    cfg = copy.copy(DB)
    cfg.setdefault("cursorclass", pymysql.cursors.DictCursor)
    return pymysql.connect(**cfg, autocommit=True)


def init_db() -> None:
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "CREATE TABLE IF NOT EXISTS market_bid_drafts ("
            " id CHAR(32) PRIMARY KEY, market_project_id BIGINT NOT NULL,"
            " source VARCHAR(32) NOT NULL, external_id VARCHAR(64) NOT NULL,"
            " draft_text MEDIUMTEXT NULL, model VARCHAR(160) NULL, prompt_hash CHAR(64) NULL,"
            " status VARCHAR(24) NOT NULL, active_key VARCHAR(120) NULL UNIQUE,"
            " telegram_chat_id VARCHAR(32) NULL, telegram_message_id BIGINT NULL,"
            " cost_usd DECIMAL(12,8) NULL, last_error VARCHAR(1000) NULL,"
            " created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,"
            " updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,"
            " approved_at DATETIME NULL, sent_at DATETIME NULL,"
            " INDEX ix_market_bid_order (source,external_id,created_at),"
            " INDEX ix_market_bid_status (status)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
        )
        cur.execute("ALTER TABLE market_bid_drafts ADD COLUMN IF NOT EXISTS last_checked_at DATETIME NULL")
        cur.execute("ALTER TABLE market_bid_drafts ADD COLUMN IF NOT EXISTS last_check_result VARCHAR(24) NULL")
        cur.execute("ALTER TABLE market_bid_drafts ADD COLUMN IF NOT EXISTS last_check_note VARCHAR(500) NULL")
    finally:
        conn.close()


def _get_by_id(cur, draft_id: str):
    cur.execute("SELECT * FROM market_bid_drafts WHERE id=%s LIMIT 1", (draft_id,))
    return cur.fetchone()


def reserve(order: dict) -> tuple[dict, bool]:
    """Create a generating row or return the existing active row for this order."""
    init_db()
    source = str(order.get("source") or "")[:32]
    external_id = str(order.get("external_id") or "")[:64]
    project_id = int(order.get("id") or 0)
    if not source or not external_id or project_id <= 0:
        raise ValueError("Недостаточно идентификаторов заказа")
    active_key = source + ":" + external_id
    draft_id = uuid.uuid4().hex
    conn = _connect()
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                "INSERT INTO market_bid_drafts (id,market_project_id,source,external_id,status,active_key) "
                "VALUES (%s,%s,%s,%s,'generating',%s)",
                (draft_id, project_id, source, external_id, active_key),
            )
            return _get_by_id(cur, draft_id), True
        except Exception:
            cur.execute("SELECT * FROM market_bid_drafts WHERE active_key=%s LIMIT 1", (active_key,))
            existing = cur.fetchone()
            if existing:
                return existing, False
            raise
    finally:
        conn.close()


def finish_generation(draft_id: str, result: dict) -> bool:
    init_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE market_bid_drafts SET draft_text=%s,model=%s,prompt_hash=%s,cost_usd=%s,status='draft' "
            "WHERE id=%s AND status='generating'",
            (result["text"], result.get("model"), result.get("prompt_hash"),
             result.get("cost_usd"), draft_id),
        )
        return cur.rowcount == 1
    finally:
        conn.close()


def fail_generation(draft_id: str, error: str) -> None:
    init_db()
    conn = _connect()
    try:
        conn.cursor().execute(
            "UPDATE market_bid_drafts SET status='generation_failed',active_key=NULL,last_error=%s "
            "WHERE id=%s AND status='generating'",
            (str(error)[:1000], draft_id),
        )
    finally:
        conn.close()


def get(draft_id: str):
    if len(str(draft_id)) != 32 or not all(c in "0123456789abcdef" for c in str(draft_id).lower()):
        return None
    init_db()
    conn = _connect()
    try:
        return _get_by_id(conn.cursor(), str(draft_id))
    finally:
        conn.close()


def latest_for_order(order: dict):
    source = str(order.get("source") or "")[:32]
    external_id = str(order.get("external_id") or "")[:64]
    if not source or not external_id:
        return None
    init_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM market_bid_drafts WHERE source=%s AND external_id=%s "
            "ORDER BY created_at DESC LIMIT 1",
            (source, external_id),
        )
        return cur.fetchone()
    finally:
        conn.close()


def ensure_from_pass2(order: dict, pass2: dict | None = None):
    """Persist the saved Pass 2 reply once; never replace an existing human edit."""
    if not isinstance(pass2, dict):
        try:
            analysis = order.get("analysis_json") or "{}"
            analysis = json.loads(analysis) if isinstance(analysis, str) else analysis
            pass2 = (analysis or {}).get("pass2") or {}
        except Exception:
            pass2 = {}
    reply = str(pass2.get("reply_draft") or "").strip()
    if not reply:
        return None

    existing = latest_for_order(order)
    if existing:
        status = str(existing.get("status") or "")
        if existing.get("draft_text") or status in {"generating", "approved", "sending", "sent", "uncertain"}:
            return existing

    draft, created = reserve(order)
    if not created:
        return draft
    result = {
        "text": reply,
        "model": pass2.get("model"),
        "prompt_hash": pass2.get("prompt_hash"),
        "cost_usd": pass2.get("cost_usd"),
    }
    if not finish_generation(draft["id"], result):
        return get(draft["id"])
    return get(draft["id"])


def attach_message(draft_id: str, chat_id, message_id) -> bool:
    init_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE market_bid_drafts SET telegram_chat_id=%s,telegram_message_id=%s WHERE id=%s",
            (str(chat_id), int(message_id), draft_id),
        )
        return cur.rowcount == 1
    finally:
        conn.close()


def edit(draft_id: str, text: str) -> bool:
    init_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE market_bid_drafts SET draft_text=%s,status='draft' WHERE id=%s AND status IN ('draft','test_prepared')",
            (text, draft_id),
        )
        return cur.rowcount == 1
    finally:
        conn.close()


def approve(draft_id: str) -> bool:
    init_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE market_bid_drafts SET status='approved',approved_at=NOW() "
            "WHERE id=%s AND status='draft'",
            (draft_id,),
        )
        return cur.rowcount == 1
    finally:
        conn.close()


def begin_response(draft_id: str) -> bool:
    """Atomically claim one owner-approved response action, test or live."""
    draft_id = str(draft_id or "").lower()
    if len(draft_id) != 32 or any(char not in "0123456789abcdef" for char in draft_id):
        raise ValueError("Недопустимый ID черновика")
    init_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE market_bid_drafts SET status='responding',approved_at=NOW() "
            "WHERE id=%s AND status IN ('draft','test_prepared')",
            (draft_id,),
        )
        return cur.rowcount == 1
    finally:
        conn.close()


def begin_send(draft_id: str) -> bool:
    init_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE market_bid_drafts SET status='sending' WHERE id=%s AND status='approved'",
            (draft_id,),
        )
        return cur.rowcount == 1
    finally:
        conn.close()


def return_to_draft(draft_id: str) -> bool:
    """Restore an approved-but-not-started draft when a preflight gate blocks execution."""
    init_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE market_bid_drafts SET status='draft' WHERE id=%s AND status IN ('approved','sending','responding')",
                    (draft_id,))
        return cur.rowcount == 1
    finally:
        conn.close()



def set_status(draft_id: str, status: str, error: str = "") -> bool:
    allowed = {"sent", "test_prepared", "send_failed", "uncertain", "cancelled"}
    if status not in allowed:
        raise ValueError("Недопустимый статус черновика")
    init_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        if status == "sent":
            cur.execute(
                "UPDATE market_bid_drafts SET status=%s,active_key=NULL,sent_at=NOW(),last_error=NULL "
                "WHERE id=%s AND status IN ('approved','sending','responding')",
                (status, draft_id),
            )
        else:
            cur.execute(
                "UPDATE market_bid_drafts SET status=%s,active_key=NULL,last_error=%s WHERE id=%s "
                "AND status IN ('approved','sending','responding','draft')",
                (status, str(error)[:1000] or None, draft_id),
            )
        return cur.rowcount == 1
    finally:
        conn.close()


def mark_test_prepared(draft_id: str) -> bool:
    """Atomically release the draft and record a successful fill-only check."""
    draft_id = str(draft_id or "").lower()
    if len(draft_id) != 32 or any(char not in "0123456789abcdef" for char in draft_id):
        raise ValueError("Недопустимый ID черновика")
    init_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE market_bid_drafts SET status='test_prepared',active_key=NULL,"
            "last_checked_at=NOW(),last_check_result='test_prepared',last_check_note=%s,last_error=NULL "
            "WHERE id=%s AND status='responding'",
            ("workzilla_form_filled_no_submit", draft_id),
        )
        return cur.rowcount == 1
    finally:
        conn.close()


def existing_bid(source: str, external_id: str) -> bool:
    """Fail closed on a live or ambiguous source-qualified application; ignore old test markers."""
    import bids
    bids._bid_init()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT state,note FROM fabra_bids WHERE source=%s AND external_id=%s LIMIT 1",
                    (source, external_id))
        row = cur.fetchone()
        if not row:
            return False
        state=str(row.get("state") or "")
        if state == "sent" and str(row.get("note") or "").startswith("[test]"):
            return False
        return state in {"sent", "sending", "uncertain", "approved"}
    finally:
        conn.close()


def claim_marketplace(order: dict, draft: dict) -> bool:
    """Claim exactly one live attempt before opening the exchange form."""
    import bids
    bids._bid_init()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT state,note FROM fabra_bids WHERE source=%s AND external_id=%s LIMIT 1",
                    (order["source"], order["external_id"]))
        existing = cur.fetchone()
        if existing:
            state = str(existing.get("state") or "")
            test_record = state == "sent" and str(existing.get("note") or "").startswith("[test]")
            if not test_record and state != "failed":
                return False
            cur.execute(
                "UPDATE fabra_bids SET project_id=%s,price=%s,title=%s,state='sending',reply=%s,"
                "note=%s,sent_at=NULL,updated_at=NOW() WHERE source=%s AND external_id=%s AND state=%s",
                (order["id"], float(order.get("price") or 0), str(order.get("title") or "")[:300],
                 draft["draft_text"], "Telegram owner-approved draft; sending", order["source"],
                 order["external_id"], state),
            )
            return cur.rowcount == 1
        cur.execute(
            "INSERT INTO fabra_bids (project_id,source,external_id,price,title,state,reply,note,updated_at) "
            "VALUES (%s,%s,%s,%s,%s,'sending',%s,%s,NOW())",
            (order["id"], order["source"], order["external_id"], float(order.get("price") or 0),
             str(order.get("title") or "")[:300], draft["draft_text"], "Telegram owner-approved draft; sending"),
        )
        return True
    finally:
        conn.close()


def record_marketplace_result(order: dict, draft: dict, status: str, note: str) -> None:
    if status not in {"sent", "failed", "uncertain"}:
        raise ValueError("Недопустимый статус отправки")
    draft_status = {"sent": "sent", "failed": "send_failed", "uncertain": "uncertain"}[status]
    check_result = {"sent": "accepted", "failed": "rejected", "uncertain": "uncertain"}[status]
    conn = _connect()
    try:
        conn.begin()
        cur = conn.cursor()
        cur.execute(
            "UPDATE fabra_bids SET state=%s,note=%s,sent_at=IF(%s='sent',NOW(),NULL),updated_at=NOW() "
            "WHERE source=%s AND external_id=%s AND state='sending'",
            (status, str(note)[:600], status, order["source"], order["external_id"]),
        )
        if cur.rowcount != 1:
            raise RuntimeError("marketplace response claim disappeared")
        cur.execute(
            "UPDATE market_bid_drafts SET status=%s,active_key=NULL,"
            "sent_at=IF(%s='sent',NOW(),NULL),last_checked_at=NOW(),last_check_result=%s,"
            "last_check_note=%s,last_error=IF(%s='sent',NULL,%s) "
            "WHERE id=%s AND status IN ('responding','approved','sending')",
            (draft_status, status, check_result, str(note)[:500] or None,
             status, str(note)[:1000] or None, draft["id"]),
        )
        if cur.rowcount != 1:
            raise RuntimeError("draft response state changed before finalization")
        if status == "sent":
            cur.execute(
                "UPDATE market_projects SET status='dispatched',status_note=%s,reply_text=%s,"
                "replied_at=NOW(),parser_updated_at=NOW() WHERE id=%s",
                ("отклик подтверждён Workzilla", draft["draft_text"], order["id"]),
            )
            if order.get("order_number"):
                cur.execute("UPDATE orders SET status='dispatched' WHERE number=%s", (order["order_number"],))
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()


_CHECK_RESULTS = frozenset({
    "checking", "available", "closed", "already_applied", "test_prepared",
    "accepted", "rejected", "uncertain", "unknown",
})


def save_response_thread(order: dict, draft: dict, url: str) -> bool:
    """Запоминает ссылку на переписку по заказу (страница проекта биржи).

    Владелец: «запоминать URL с перепиской в базу». Ссылка нужна, чтобы из
    Telegram и из карточки заказа можно было сразу открыть обсуждение именно
    этого заказа, а не искать его в ленте.

    Пишем только soff-qualified URL биржи: случайный внешний адрес в базу не
    попадает. Пустой URL — не ошибка, а «нечего запоминать».
    """
    order = order or {}
    project_id = int(order.get("id") or 0)
    source = str(order.get("source") or "").lower()
    address = str(url or "").strip()
    if not address:
        return False
    if source != "workzilla" or not _workzilla_thread_url(address, order.get("external_id")):
        raise ValueError("недопустимая ссылка на переписку")
    init_db()
    conn = _connect()
    try:
        conn.begin()
        cur = conn.cursor()
        cur.execute(
            "UPDATE market_projects SET project_url=%s,parser_updated_at=NOW() WHERE id=%s",
            (address, project_id),
        )
        number = order.get("order_number")
        if number:
            # orders.payload — JSON; кладём ссылку, не затирая остальные поля.
            cur.execute("SELECT payload FROM orders WHERE number=%s FOR UPDATE", (number,))
            row = cur.fetchone()
            payload = {}
            if row:
                raw = row.get("payload") if isinstance(row, dict) else row[0]
                if isinstance(raw, str) and raw.strip():
                    try:
                        parsed = json.loads(raw)
                        payload = parsed if isinstance(parsed, dict) else {}
                    except Exception:
                        payload = {}
            payload["response_thread_url"] = address
            cur.execute(
                "UPDATE orders SET payload=%s WHERE number=%s",
                (json.dumps(payload, ensure_ascii=False), number),
            )
        conn.commit()
        return True
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()


def _workzilla_thread_url(url: str, external_id) -> bool:
    from urllib.parse import urlparse
    if not re.fullmatch(r"WZ-\d+|\d+", str(external_id or "")):
        return False
    digits = re.sub(r"\D", "", str(external_id))
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or parsed.hostname != "client.work-zilla.com":
        return False
    return f"/freelancer/{digits}" in parsed.path


def mark_unavailable(order: dict, reason: str) -> bool:
    """Помечает проект и связанный заказ закрытыми биржей.

    17.11: Workzilla отдаёт «Задание больше недоступно», когда заказчик уже
    выбрал исполнителя или снял заказ. Раньше такой проект оставался `ready`
    и каждый следующий тик снова тащил его в отклики — «долбить». Ставим
    `closed` с причиной и отметкой времени, чтобы коннекторы и оценщики
    больше его не брали.

    Идемпотентно: повторный вызов по уже закрытому заказу ничего не ломает
    и не падает.
    """
    order = order or {}
    project_id = int(order.get("id") or 0)
    if project_id <= 0:
        return False
    note = str(reason or "задание недоступно на бирже")[:500]
    init_db()
    conn = _connect()
    try:
        conn.begin()
        cur = conn.cursor()
        cur.execute(
            "UPDATE market_projects SET status='closed',status_note=%s,parser_updated_at=NOW() "
            "WHERE id=%s",
            (note, project_id),
        )
        number = order.get("order_number")
        if number:
            # orders.result — longtext с CHECK json_valid (MariaDB), поэтому
            # причину пишем JSON-строкой, а не сырым текстом: иначе 4025 и
            # откат всего перехода. Колонки status_note у orders нет.
            cur.execute(
                "UPDATE orders SET status='closed',result=%s WHERE number=%s",
                (json.dumps({"note": note}, ensure_ascii=False), number),
            )
        conn.commit()
        return True
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()


def record_check(draft_id: str, result: str, note: str = "") -> bool:
    """Record the last marketplace read/check without changing the saved reply text."""
    if result not in _CHECK_RESULTS:
        raise ValueError("Недопустимый результат проверки")
    draft_id = str(draft_id or "").lower()
    if len(draft_id) != 32 or any(char not in "0123456789abcdef" for char in draft_id):
        raise ValueError("Недопустимый ID черновика")
    init_db()
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "UPDATE market_bid_drafts SET last_checked_at=NOW(),last_check_result=%s,last_check_note=%s "
            "WHERE id=%s AND status NOT IN ('sent','cancelled','generation_failed')",
            (result, str(note or "")[:500] or None, draft_id),
        )
        return cur.rowcount == 1
    finally:
        conn.close()


def latest_response_check(source: str = "workzilla") -> dict | None:
    """Return only public check metadata; never expose draft text or customer details."""
    if source not in {"workzilla", "kwork", "fl", "insolvo", "freelance_ru", "profi_ru"}:
        return None
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT last_checked_at,last_check_result,last_check_note FROM market_bid_drafts "
            "WHERE source=%s AND last_checked_at IS NOT NULL ORDER BY last_checked_at DESC LIMIT 1",
            (source,),
        )
        row = cur.fetchone()
        if not row:
            return None
        checked = row.get("last_checked_at") if isinstance(row, dict) else row[0]
        result = row.get("last_check_result") if isinstance(row, dict) else row[1]
        note = row.get("last_check_note") if isinstance(row, dict) else row[2]
        if hasattr(checked, "isoformat"):
            checked = checked.isoformat(sep=" ")
        return {
            "last_checked_at": str(checked) if checked is not None else None,
            "last_check_result": str(result) if result is not None else None,
            "last_check_note": str(note)[:500] if note is not None else "",
        }
    finally:
        conn.close()
