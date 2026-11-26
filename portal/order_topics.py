"""Мост «заказ → тема → сессия шлюза».

Зачем: владелец (17.11) заметил, что сессии и истории в шлюзе РАЗДЕЛЕНЫ по
топикам — «нужно понять, как этим рулить, чтобы нужному заказу на нужный шлюз
сохранялись сообщения».

Факты, снятые живьём:
  * Hermes строит ключ сессии как `<ns>:telegram:group:<chat>:<thread>` —
    то есть КАЖДЫЙ топик уже получает свою сессию и свою историю (в state.db
    профиля `slug` видны `...:164` и `...:169` с разными наборами сообщений);
  * таблица `telegram_dm_topic_bindings` в группах не используется (её нет),
    привязка темы к сессии живёт в `gateway_routing`;
  * Bot API не умеет читать топики, поэтому соответствие «заказ → топик»
    держим у себя (`chat_topics`), а session_id достаём из состояния шлюза.

Итог: один заказ = одна тема = одна сессия шлюза с собственной историей.
"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any


def profile_state_db(profile: str | None = None) -> Path:
    """Путь к state.db нужного профиля Hermes."""
    name = (profile or os.environ.get("HERMES_PROFILE") or "slug").strip() or "slug"
    root = Path(os.environ.get("HERMES_PROFILES_DIR") or
                (Path.home() / "AppData" / "Local" / "hermes" / "profiles"))
    return root / name / "state.db"


def session_for_topic(chat: Any, thread_id: Any, profile: str | None = None) -> dict:
    """Сессия шлюза, привязанная к топику: session_id + сколько в ней сообщений.

    Fail-closed: нет state.db или нет маршрута — `ok=False` с причиной, чтобы
    бот не выдумывал «привязано».
    """
    chat_id, thread = str(chat or "").strip(), str(thread_id or "").strip()
    if not chat_id or not thread:
        return {"ok": False, "error": "нужны chat_id и thread_id"}
    db = profile_state_db(profile)
    if not db.is_file():
        return {"ok": False, "error": "state.db шлюза не найден: %s" % db}
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % db.as_posix(), uri=True)
    except Exception as exc:
        return {"ok": False, "error": "state.db недоступен: %s" % str(exc)[:120]}
    try:
        cur = conn.cursor()
        cur.execute("SELECT session_key, entry_json FROM gateway_routing")
        for key, raw in cur.fetchall():
            try:
                entry = json.loads(raw or "{}")
            except Exception:
                continue
            origin = entry.get("origin") or {}
            if str(origin.get("chat_id") or "") != chat_id:
                continue
            if str(origin.get("thread_id") or "") != thread:
                continue
            session_id = str(entry.get("session_id") or "")
            messages = 0
            if session_id:
                cur2 = conn.cursor()
                cur2.execute("SELECT COUNT(*) FROM messages WHERE session_id=?", (session_id,))
                messages = int(cur2.fetchone()[0] or 0)
            return {"ok": True, "chat_id": chat_id, "thread_id": thread,
                    "session_key": key, "session_id": session_id,
                    "messages": messages, "profile": profile or "slug",
                    "updated_at": entry.get("updated_at")}
    except Exception as exc:
        return {"ok": False, "error": "сбой чтения маршрутов: %s" % str(exc)[:120]}
    finally:
        conn.close()
    return {"ok": False, "error": "маршрут для топика %s в чате %s не найден" % (thread, chat_id)}


def list_topic_sessions(chat: Any, profile: str | None = None) -> list[dict]:
    """Все топики чата, у которых есть своя сессия шлюза."""
    chat_id = str(chat or "").strip()
    db = profile_state_db(profile)
    if not db.is_file():
        return []
    conn = sqlite3.connect("file:%s?mode=ro" % db.as_posix(), uri=True)
    out: list[dict] = []
    try:
        cur = conn.cursor()
        cur.execute("SELECT session_key, entry_json FROM gateway_routing")
        for key, raw in cur.fetchall():
            try:
                entry = json.loads(raw or "{}")
            except Exception:
                continue
            origin = entry.get("origin") or {}
            if str(origin.get("chat_id") or "") != chat_id:
                continue
            thread = str(origin.get("thread_id") or "")
            if not thread:
                continue
            session_id = str(entry.get("session_id") or "")
            messages = 0
            if session_id:
                cur2 = conn.cursor()
                cur2.execute("SELECT COUNT(*) FROM messages WHERE session_id=?", (session_id,))
                messages = int(cur2.fetchone()[0] or 0)
            out.append({"thread_id": thread, "session_id": session_id,
                        "session_key": key, "messages": messages,
                        "updated_at": entry.get("updated_at")})
    finally:
        conn.close()
    return out


def bind(chat: Any, source: str, external_id: str, thread_id: Any,
         *, profile: str | None = None) -> dict:
    """Запоминает, что заказ живёт в этом топике/сессии шлюза."""
    import chat_topics
    chat_id = chat_topics._chat(chat)
    chat_topics.ensure_schema()
    chat_topics.remember_topic(chat_id, source, external_id, int(thread_id),
                               name="%s · %s" % (external_id, source))
    session = session_for_topic(chat_id, thread_id, profile)
    return {"ok": True, "chat_id": chat_id, "source": source, "external_id": external_id,
            "thread_id": int(thread_id), "session": session}


def order_report(order: dict, *, chat: Any = None, profile: str | None = None) -> dict:
    """Полная картина по заказу: есть ли тема и какая сессия шлюза её ведёт."""
    import chat_topics
    chat_id = chat_topics._chat(chat)
    source = str(order.get("source") or "")
    external_id = str(order.get("external_id") or "")
    topic = chat_topics.get_topic(chat_id, source, external_id)
    if not topic:
        return {"ok": True, "chat_id": chat_id, "topic": None, "session": None,
                "message": "тема для заказа не создана"}
    session = session_for_topic(chat_id, topic.get("message_thread_id"), profile)
    return {"ok": True, "chat_id": chat_id, "topic": dict(topic), "session": session,
            "message": "заказ закреплён за темой" if session.get("ok") else "тема есть, сессия не найдена"}