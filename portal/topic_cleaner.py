# -*- coding: utf-8 -*-
"""Очистка топика без удаления самого топика.

`DeleteTopicHistoryRequest` удаляет топик ЦЕЛИКОМ (проверено живьём 19.11:
после «очистки» топик 442 исчез из форума). Для повторного запуска заказа
нужно другое: удалить сообщения, оставив топик на месте.
"""
from __future__ import annotations

# Карточка оператора идёт первой в топике и закрепляется.
CARD_FIRST = True
PIN_CARD = True


def is_empty(messages) -> bool:
    """Топик пустой (можно переиспользовать). None — состояние неизвестно."""
    if messages is None:
        return False
    return len(list(messages)) == 0


def can_reuse(*, topic_id, messages) -> bool:
    """Топик можно переиспользовать, только если он пустой."""
    return bool(topic_id) and is_empty(messages)


def is_delete_request() -> bool:
    """Мы никогда не удаляем топик — только чистим или создаём новый."""
    return False


def delete_topic_payload(*, peer, topic_msg_id: int) -> dict:
    """Параметры удаления топика (используется только явно, для чистки мусора)."""
    return {"peer": peer, "top_msg_id": int(topic_msg_id)}


def pin_payload(*, peer, message_id: int) -> dict:
    """Параметры закрепления сообщения в топике."""
    return {"peer": peer, "id": int(message_id), "silent": True}


def message_ids(topics) -> list:
    """Достаёт id сообщений из списка (терпимо к мусору)."""
    out = []
    for item in topics or []:
        try:
            mid = int(item.get("id") or 0)
        except Exception:
            continue
        if mid:
            out.append(mid)
    return out


def max_id_of(topics) -> int:
    """Самый свежий id сообщения — до него чистим историю топика."""
    ids = message_ids(topics)
    return max(ids) if ids else 0


def clear_payload(*, peer, max_id: int) -> dict:
    """Параметры DeleteHistory: чистим историю до max_id, топик не трогаем.

    `revoke=True` — сообщения уходят у всех участников, а не только у нас.
    `top_msg_id` здесь НЕ бывает: он удаляет топик.
    """
    return {"peer": peer, "max_id": int(max_id), "revoke": True}


def should_clear(*, topic_id: int, message_ids_: list | None = None) -> bool:
    """Топик есть, но пустой — чистить нечего."""
    return bool(topic_id) and not (message_ids_ or [])


def is_delete_request() -> bool:
    """Мы никогда не удаляем топик — только чистим его содержимое."""
    return False


def max_id_of(topics) -> int:
    """Самый свежий id сообщения — до него чистим историю топика.

    Опорная точка должна быть ПОСЛЕДНИМ сообщением, иначе старые остаются
    (проверено: очистка по id топика оставляла 71 сообщение).
    """
    ids = message_ids(topics)
    return max(ids) if ids else 0


async def delete_messages(client, peer, ids: list) -> int:
    """Удаляет конкретные сообщения (работает и внутри топиков форума).

    `DeleteHistory` на канале чистит только General — сообщения топиков
    остаются (проверено: после очистки в топике оставалось 88 сообщений).
    `DeleteMessagesRequest` с явным списком id удаляет их везде.
    """
    ids = [int(i) for i in (ids or []) if i]
    if not ids:
        return 0
    removed = 0
    for chunk_start in range(0, len(ids), 100):
        chunk = ids[chunk_start:chunk_start + 100]
        try:
            res = await client(DeleteMessagesRequest(id=chunk, revoke=True))
            removed += len(chunk)
        except Exception as exc:
            print("topic_cleaner: не удалил %d сообщений: %s"
                  % (len(chunk), str(exc)[:100]))
    return removed


async def clear_topic(client, peer, topic_id: int, *,
                      last_message_id: int | None = None) -> bool:
    """Удаляет сообщения топика, оставляя топик в форуме."""
    msgs = await list_topic_messages(client, peer, topic_id)
    ids = message_ids(msgs)
    if not ids:
        return True
    await delete_messages(client, peer, ids)
    return True


async def list_topic_messages(client, peer, topic_id: int) -> list:
    """Сообщения топика: [{id, text}]."""
    try:
        msgs = await client.get_messages(peer, reply_to=int(topic_id), limit=300)
    except Exception as exc:
        print("topic_cleaner: не прочитал топик %s: %s" % (topic_id, str(exc)[:100]))
        return []
    out = []
    for m in msgs or []:
        out.append({"id": getattr(m, "id", 0),
                    "text": getattr(m, "message", "") or ""})
    return out


# Карточка оператора всегда идёт первой в топике.
CARD_FIRST = True