"""Автотема: тема на каждый новый заказ без участия владельца.

Владелец (17.11): «а бот сможет сам создавать топики новые? Мне будет очень
геморойно запускать руками каждый топик создавать».

Модель: при появлении готового заказа (`status='ready'`) вызывается
`ensure_for_order(order)`. Если темы нет — бот создаёт её сам и запоминает
соответствие. Если группа не форум или у бота нет права — возвращает причину,
и следующий тик попробует снова (идемпотентно, без дублей).

Важно: это НЕ отправка отклика. Тема — просто личная ветка под заказ.
"""
from __future__ import annotations

import time
from typing import Any

#: Сколько секунд ждать между попытками, если темы пока недоступны.
RETRY_AFTER = 300.0
#: Сколько заказов максимум создаём за один проход, чтобы не устроить шторм.
MAX_PER_RUN = 5

_LAST_TRY: dict[str, float] = {}


def enabled() -> bool:
    """Автосоздание топиков включено?

    По умолчанию ВЫКЛЮЧЕНО: владелец (18.11) попросил создавать топики только
    из бота, пока не появится подтверждение заказов. Флаг — аварийный
    рубильник для возобновления фонового режима.
    """
    import os
    return str(os.environ.get("JOBLOCK_AUTO_TOPICS") or "").strip().lower() in ("1", "true", "on")


def _key(order: dict) -> str:
    return "%s:%s" % (order.get("source") or "", order.get("external_id") or "")


def _throttled(order: dict) -> bool:
    """Не дёргаем Telegram чаще RETRY_AFTER на один и тот же заказ."""
    key = _key(order)
    now = time.time()
    if now - _LAST_TRY.get(key, 0.0) < RETRY_AFTER:
        return True
    _LAST_TRY[key] = now
    return False


def ensure_for_order(order: dict, *, chat: Any = None) -> dict:
    """Гарантирует тему для заказа. Идемпотентно, безопасно для повторных тиков."""
    import chat_topics
    chat_id = chat_topics._chat(chat)
    source = str(order.get("source") or "")
    external_id = str(order.get("external_id") or "")
    if not source or not external_id:
        return {"ok": False, "skipped": True, "reason": "нет source/external_id"}

    chat_topics.ensure_schema()
    existing = chat_topics.get_topic(chat_id, source, external_id)
    if existing:
        return {"ok": True, "created": False, "reused": True,
                "thread_id": existing.get("message_thread_id"),
                "name": existing.get("name"), "status": existing.get("status")}

    if _throttled(order):
        return {"ok": False, "skipped": True, "reason": "повторная попытка слишком рано"}

    result = chat_topics.create_topic(chat_id, order)
    return result


def sweep_ready_orders(limit: int = MAX_PER_RUN) -> dict:
    """Проходит по готовым заказам без темы и создаёт им топики.

    По умолчанию выключено (см. `enabled`): топики создаёт бот по команде.
    """
    if not enabled():
        return {"ok": True, "created": 0, "skipped": 0, "failed": 0,
                "scanned": 0, "reason": "автотемы выключены (JOBLOCK_AUTO_TOPICS)"}
    import json as _json

    import offer_drafts
    conn = offer_drafts._connect()
    try:
        cur = conn.cursor()
        # Реальная схема `orders`: number/source/status/amount + payload (JSON).
        cur.execute(
            "SELECT id, number, source, status, amount, payload, created "
            "FROM orders WHERE status='ready' ORDER BY created DESC LIMIT %s",
            (int(limit) * 4,))
        rows = list(cur.fetchall())
    finally:
        conn.close()

    created, skipped, failed = 0, 0, 0
    for row in rows:
        row = dict(row)
        payload = {}
        try:
            payload = _json.loads(row.get("payload") or "{}")
        except Exception:
            payload = {}
        order = {
            "id": row.get("id"),
            "source": row.get("source") or "",
            "external_id": payload.get("external_id") or row.get("number") or "",
            "order_number": row.get("number") or "",
            "title": payload.get("title") or "",
            "description": payload.get("description") or "",
            "price": payload.get("price") or row.get("amount"),
        }
        result = ensure_for_order(order)
        if result.get("ok") and result.get("created"):
            created += 1
        elif result.get("skipped"):
            skipped += 1
        elif not result.get("ok"):
            failed += 1
        if created >= int(limit):
            break
    return {"ok": True, "created": created, "skipped": skipped,
            "failed": failed, "scanned": len(rows)}