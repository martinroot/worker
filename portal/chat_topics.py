"""Топики (подгруппы) для заказов: создание, закрытие, отправка в топик.

Владелец (17.11): «а возможно ботом в -1004489232913 управлять топиками для
заказов? В ТГ есть функция делать в группе подгруппы».

Что выяснено живьём у Bot API:
  * группа должна быть форумом (`getChat.is_forum == true`) — включается только
    владельцем в приложении, у Bot API метода «включить топики» НЕТ;
  * боту нужно админ-право `can_manage_topics` — без него createForumTopic
    отвечает 400, и мы обязаны сказать это прямо, а не «создал»;
  * Bot API НЕ УМЕЕТ перечислять топики (нет getForumTopics), поэтому
    соответствие «заказ → топик» храним у себя в `chat_topics`.

Один заказ = один топик. Повторный вызов не плодит дубликаты, а возвращает
уже созданный топик и его статус.
"""
from __future__ import annotations

import copy
from typing import Any

#: Telegram ограничивает имя топика.
TOPIC_NAME_LIMIT = 128


def _connect():
    import pymysql
    from app import DB
    cfg = copy.copy(DB)
    cfg.setdefault("cursorclass", pymysql.cursors.DictCursor)
    return pymysql.connect(**cfg, autocommit=True)


def ensure_schema() -> None:
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "CREATE TABLE IF NOT EXISTS chat_topics ("
            " chat_id VARCHAR(32) NOT NULL, "
            " source VARCHAR(32) NOT NULL, "
            " external_id VARCHAR(64) NOT NULL, "
            " message_thread_id BIGINT NOT NULL, "
            " name VARCHAR(255) NOT NULL, "
            " status VARCHAR(16) NOT NULL DEFAULT 'open', "
            " created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            " PRIMARY KEY (chat_id, source, external_id), "
            " UNIQUE KEY uniq_thread (chat_id, message_thread_id)"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4")
    finally:
        conn.close()


def _chat(chat: Any, default_chat: Any = None) -> str:
    """ID чата; по умолчанию — шлюз-чат."""
    import chat_handoff
    return str(chat or "").strip() or chat_handoff.exec_chat()


def forum_status(chat: Any) -> dict:
    """Можно ли боту управлять топиками в этом чате.

    Возвращает причину отказа, а не пустой объект: владелец должен увидеть,
    что именно включить.
    """
    import chat_handoff
    chat_id = _chat(chat)
    token = chat_handoff.gateway_token() or chat_handoff.orders_token()
    info = chat_handoff._api("getChat", {"chat_id": chat_id}, token=token)
    chat_data = info.get("result") or {}
    if not info.get("ok"):
        return {"ok": False, "chat_id": chat_id, "is_forum": False,
                "can_manage_topics": False, "bot_id": None, "status": "",
                "reason": info.get("error") or "getChat failed"}
    is_forum = bool(chat_data.get("is_forum"))
    me = chat_handoff._api("getMe", {}, token=token)
    bot_id = (me.get("result") or {}).get("id")
    member = chat_handoff._api("getChatMember",
                               {"chat_id": chat_id, "user_id": bot_id}, token=token) if bot_id else {}
    member_data = member.get("result") or {}
    status = str(member_data.get("status") or "")
    can_manage = bool(member_data.get("can_manage_topics"))
    reason = ""
    if not is_forum:
        reason = "в группе не включены Topics (Настройки группы → Темы)"
    elif not can_manage:
        reason = "у бота нет админ-права «Управление темами» (can_manage_topics)"
    return {"ok": True, "chat_id": chat_id, "is_forum": is_forum,
            "can_manage_topics": can_manage, "bot_id": bot_id,
            "status": status, "reason": reason,
            "ready": is_forum and can_manage}


def topic_name(order: dict) -> str:
    """Имя топика по заказу: номер + название, с обрезкой по лимиту Telegram."""
    number = str(order.get("order_number") or order.get("external_id") or "").strip()
    title = " ".join(str(order.get("title") or "").split())
    if number and title:
        name = "%s · %s" % (number, title)
    else:
        name = number or title or "Заказ"
    return name[:TOPIC_NAME_LIMIT]


def get_topic(chat: Any, source: str, external_id: str) -> dict | None:
    chat_id = _chat(chat)
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM chat_topics WHERE chat_id=%s AND source=%s "
                    "AND external_id=%s", (chat_id, str(source), str(external_id)))
        row = cur.fetchone()
    finally:
        conn.close()
    return dict(row) if row else None


def list_topics(chat: Any) -> list[dict]:
    chat_id = _chat(chat)
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM chat_topics WHERE chat_id=%s "
                    "ORDER BY created_at DESC", (chat_id,))
        rows = cur.fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def _remember(chat: Any, source: str, external_id: str, thread_id: int, name: str) -> None:
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO chat_topics (chat_id,source,external_id,message_thread_id,name,status) "
            "VALUES (%s,%s,%s,%s,%s,'open') "
            "ON DUPLICATE KEY UPDATE message_thread_id=VALUES(message_thread_id), "
            "name=VALUES(name)", (_chat(chat), str(source), str(external_id), int(thread_id), name))
    finally:
        conn.close()


def set_status(chat: Any, source: str, external_id: str, status: str) -> bool:
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE chat_topics SET status=%s WHERE chat_id=%s AND source=%s "
                    "AND external_id=%s", (str(status), _chat(chat), str(source), str(external_id)))
    finally:
        conn.close()
    return True


def create_topic(chat: Any, order: dict) -> dict:
    """Создаёт топик для заказа; повторный вызов возвращает существующий.

    Fail-closed: если группа не форум или у бота нет права — `ok=False` с
    человеческой причиной, и ничего не создаётся.
    """
    import chat_handoff
    chat_id = _chat(chat)
    source = str(order.get("source") or "")
    external_id = str(order.get("external_id") or "")
    if not source or not external_id:
        return {"ok": False, "error": "у заказа нет source/external_id"}

    existing = get_topic(chat_id, source, external_id)
    if existing:
        return {"ok": True, "chat_id": chat_id, "thread_id": existing["message_thread_id"],
                "name": existing.get("name"), "status": existing.get("status"),
                "created": False, "reused": True}

    rights = forum_status(chat_id)
    if not rights.get("ready"):
        return {"ok": False, "chat_id": chat_id, "created": False,
                "error": rights.get("reason") or "топики недоступны",
                "is_forum": rights.get("is_forum"),
                "can_manage_topics": rights.get("can_manage_topics")}

    ensure_schema()
    name = topic_name(order)
    token = chat_handoff.gateway_token() or chat_handoff.orders_token()
    result = chat_handoff._api("createForumTopic", {"chat_id": chat_id, "name": name},
                               token=token)
    thread_id = (result.get("result") or {}).get("message_thread_id") if isinstance(
        result.get("result"), dict) else None
    if not result.get("ok") or not thread_id:
        return {"ok": False, "chat_id": chat_id, "created": False,
                "error": result.get("error") or "createForumTopic не вернул thread_id"}
    _remember(chat_id, source, external_id, thread_id, name)
    return {"ok": True, "chat_id": chat_id, "thread_id": int(thread_id),
            "name": name, "status": "open", "created": True}


def remember_topic(chat: Any, source: str, external_id: str, thread_id: int,
                   name: str = "") -> dict:
    """Запоминает топик заказа без обращения к Telegram.

    Нужно, когда топик создан вручную (владельцем) или приходит из другого
    источника: Bot API не умеет читать список топиков, поэтому журнал ведём
    сами и никогда его не теряем.
    """
    ensure_schema()
    chat_id = _chat(chat)
    clean_name = " ".join(str(name or "").split())[:TOPIC_NAME_LIMIT] or str(external_id)
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO chat_topics (chat_id,source,external_id,message_thread_id,name,status) "
            "VALUES (%s,%s,%s,%s,%s,'open') "
            "ON DUPLICATE KEY UPDATE message_thread_id=VALUES(message_thread_id), "
            "name=VALUES(name)",
            (chat_id, str(source), str(external_id), int(thread_id), clean_name))
    finally:
        conn.close()
    return {"ok": True, "chat_id": chat_id, "source": source,
            "external_id": external_id, "thread_id": int(thread_id), "name": clean_name}


def close_topic(chat: Any, source: str, external_id: str) -> dict:
    """Закрывает топик (не удаляет): заказ ещё можно вернуть в работу."""
    import chat_handoff
    chat_id = _chat(chat)
    row = get_topic(chat_id, source, external_id)
    if not row:
        return {"ok": False, "error": "топик для этого заказа не найден"}
    token = chat_handoff.gateway_token() or chat_handoff.orders_token()
    result = chat_handoff._api("closeForumTopic", {"chat_id": chat_id,
                                                  "message_thread_id": int(row["message_thread_id"])},
                               token=token)
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error") or "closeForumTopic failed"}
    set_status(chat_id, source, external_id, "closed")
    return {"ok": True, "chat_id": chat_id, "thread_id": row["message_thread_id"],
            "name": row.get("name"), "status": "closed"}


def reopen_topic(chat: Any, source: str, external_id: str) -> dict:
    import chat_handoff
    chat_id = _chat(chat)
    row = get_topic(chat_id, source, external_id)
    if not row:
        return {"ok": False, "error": "топик для этого заказа не найден"}
    token = chat_handoff.gateway_token() or chat_handoff.orders_token()
    result = chat_handoff._api("reopenForumTopic", {"chat_id": chat_id,
                                                   "message_thread_id": int(row["message_thread_id"])},
                               token=token)
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error") or "reopenForumTopic failed"}
    set_status(chat_id, source, external_id, "open")
    return {"ok": True, "chat_id": chat_id, "thread_id": row["message_thread_id"],
            "name": row.get("name"), "status": "open"}


def rename_topic(chat: Any, source: str, external_id: str, name: str) -> dict:
    import chat_handoff
    chat_id = _chat(chat)
    row = get_topic(chat_id, source, external_id)
    if not row:
        return {"ok": False, "error": "топик для этого заказа не найден"}
    new_name = " ".join(str(name or "").split())[:TOPIC_NAME_LIMIT]
    if not new_name:
        return {"ok": False, "error": "пустое имя топика"}
    token = chat_handoff.gateway_token() or chat_handoff.orders_token()
    result = chat_handoff._api("editForumTopic", {"chat_id": chat_id,
                                                 "message_thread_id": int(row["message_thread_id"]),
                                                 "name": new_name}, token=token)
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error") or "editForumTopic failed"}
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE chat_topics SET name=%s WHERE chat_id=%s AND source=%s "
                    "AND external_id=%s", (new_name, chat_id, str(source), str(external_id)))
    finally:
        conn.close()
    return {"ok": True, "thread_id": row["message_thread_id"], "name": new_name}


def send_to_topic(chat: Any, source: str, external_id: str, text: str, *,
                  keyboard: dict | None = None, pin: bool = False) -> dict:
    """Отправляет сообщение В ТОПИК заказа и опционально закрепляет его там."""
    import chat_handoff
    chat_id = _chat(chat)
    row = get_topic(chat_id, source, external_id)
    if not row:
        return {"ok": False, "error": "топик для этого заказа не создан"}
    payload: dict[str, Any] = {
        "chat_id": chat_id,
        "message_thread_id": int(row["message_thread_id"]),
        "text": text, "parse_mode": "HTML", "disable_web_page_preview": True,
    }
    if keyboard:
        payload["reply_markup"] = keyboard
    token = chat_handoff.gateway_token() or chat_handoff.orders_token()
    result = chat_handoff._api("sendMessage", payload, token=token)
    message_id = ((result.get("result") or {}).get("message_id")
                  if isinstance(result.get("result"), dict) else None)
    if message_id:
        chat_handoff.remember_message(chat_id, message_id, is_ours=True)
        if pin:
            chat_handoff._api("pinChatMessage", {
                "chat_id": chat_id,
                "message_thread_id": int(row["message_thread_id"]),
                "message_id": message_id, "disable_notification": True}, token=token)
    result["message_id"] = message_id
    result["thread_id"] = row["message_thread_id"]
    return result


def handoff_to_topic(order: dict, evaluation: dict | None = None, *,
                     chat: Any = None, clean: bool = True) -> dict:
    """Хендофф в ТЕМУ заказа: топик (создать при отсутствии) → выжимка → закреп."""
    import chat_handoff
    chat_id = _chat(chat)
    ensure_schema()
    topic = create_topic(chat_id, order)
    if not topic.get("ok"):
        return {"ok": False, "error": topic.get("error") or "топик не создан",
                "chat_id": chat_id, "topic": topic}
    if clean:
        chat_handoff.clean_history(chat_id, scope="all")
    sent = send_to_topic(chat_id, order.get("source"), order.get("external_id"),
                         chat_handoff.build_brief(order, evaluation), pin=True)
    if not sent.get("ok"):
        return {"ok": False, "error": sent.get("error") or "send failed",
                "chat_id": chat_id, "topic": topic}
    return {"ok": True, "chat_id": chat_id, "topic": topic,
            "thread_id": topic.get("thread_id"), "message_id": sent.get("message_id"),
            "pinned": True, "brief_length": len(chat_handoff.build_brief(order, evaluation))}