# -*- coding: utf-8 -*-
"""Сессия заказа → материал для шаблона.

Владелец: «после каждого выполнения мы эту сессию должны уметь превратить в
профиль». Задача модуля — вытащить из сессии то, что стоит перенести в шаблон:

  • транскрипт — что агент делал, чем, что получилось;
  • дистиллят — короткий скилл (шаги + грабли) и факты для памяти.

Транскрипт сначала чистится: токены/ключи/пароли в шаблон попасть не должны.
Вывод инструментов в дистиллят не идёт — только имена, иначе промпт распухает.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

#: Поля, по которым ищем сессию заказа в базе сессий шлюза.
CHAT_GATEWAY = "-1004489232913"

#: Обрезка длинных сообщений в транскрипте.
MSG_LIMIT = 1200
TOOL_LIMIT = 3000

_SECRET_PATTERNS = [
    re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{20,}\b"),      # токен бота
    re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"),              # OpenAI-подобный ключ
    re.compile(r"\bBearer\s+[A-Za-z0-9._-]{16,}"),       # заголовок авторизации
    re.compile(r"\b(?:password|пароль)\s*[:=]\s*\S+", re.I),
]

_SUMMARY = "[…]"


def _state_db() -> Path:
    """База сессий активного шлюза: она у профиля `slug`."""
    root = Path(r"C:\Users\Administrator\AppData\Local\hermes")
    for name in ("slug", "default"):
        path = root / "profiles" / name / "state.db"
        if path.is_file() and path.stat().st_size > 0:
            return path
    return root / "state.db"


def find_session(topic_id) -> str:
    """Сессия заказа по номеру топика: ключ шлюза `<...>:group:<chat>:<topic>`."""
    import sqlite3
    key = "%s:%s" % (CHAT_GATEWAY, topic_id)
    db = _state_db()
    if not db.is_file():
        return ""
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % db.as_posix(), uri=True)
    except Exception:
        return ""
    try:
        cur = conn.cursor()
        cur.execute("SELECT id FROM sessions WHERE session_key LIKE ? "
                    "ORDER BY id DESC LIMIT 1", ("%" + key,))
        row = cur.fetchone()
        return row[0] if row else ""
    except Exception:
        return ""
    finally:
        conn.close()


def transcript(session_id: str) -> list:
    """Сообщения сессии [(role, content, tool_name), …] в исходном порядке."""
    import sqlite3
    db = _state_db()
    if not session_id or not db.is_file():
        return []
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % db.as_posix(), uri=True)
    except Exception:
        return []
    try:
        cur = conn.cursor()
        cur.execute("SELECT role, content, tool_name FROM messages "
                    "WHERE session_id=? ORDER BY id", (session_id,))
        return [(r[0], r[1], r[2]) for r in cur.fetchall()]
    except Exception:
        return []
    finally:
        conn.close()


def _clean(text: str) -> str:
    text = str(text or "")
    for pat in _SECRET_PATTERNS:
        text = pat.sub("[REDACTED]", text)
    return text.strip()


def has_work(rows) -> bool:
    """Есть ли в сессии хоть один ответ ассистента (а не только метаданные)."""
    for role, content, _ in rows or []:
        if role == "assistant" and str(content or "").strip():
            return True
    return False


def transcript_text(rows, limit: int = 24000) -> str:
    """Читаемый транскрипт: диалог + имена инструментов, без их вывода."""
    from collections import Counter
    tools = Counter()
    parts = []
    for role, content, tool_name in rows or []:
        if role == "session_meta":
            continue
        body = _clean(content)
        if tool_name:
            tools[tool_name] += 1
            # Вывод инструмента в дистиллят не нужен — только имя и размер.
            head = body[:200].replace("\n", " ")
            parts.append("[инструмент %s] %s" % (tool_name, head))
            continue
        if role == "assistant":
            # Пустые ответы ассистента (решение вызвать инструмент) пропускаем.
            if not body:
                continue
            parts.append("Ассистент: " + body[:MSG_LIMIT])
        elif role == "user":
            parts.append("Заказчик: " + body[:MSG_LIMIT])
    if tools:
        used = ", ".join("%s×%d" % (n, c) for n, c in tools.most_common(10))
        parts.insert(0, "Инструменты за сессию: " + used)
    text = "\n\n".join(parts)
    return text[:limit]


_SKILL_PROMPT = (
    "Ты превращаешь выполненный заказ в ПЕРЕИСПОЛЬЗУЕМЫЙ шаблон для агента.\n"
    "Верни СТРОГО JSON без markdown:\n"
    '{"skill_name":"slug-из-латиницы","skill_description":"когда применять, одно предложение",'
    '"skill_body":"markdown: шаги и грабли","memory":["факт, полезный на похожих заказах"],'
    '"kind":"one of: design text dev browser retouch seo manager",'
    '"keywords":"ключевые слова через запятую для подбора"}\n\n'
    "Правила:\n"
    "- skill_body: только ПОВТОРЯЕМАЯ процедура (шаги, инструменты, проверки, грабли). "
    "Никаких имён заказчиков, номеров заказов, ссылок на биржу и цен.\n"
    "- memory: 2-5 общих фактов о таком типе работы, без конкретики одного заказа.\n"
    "- Если сессия выродилась в уточняющий диалог и работы не было — "
    'skill_body: "НЕТ-ПОВТОРЯЕМОЙ-РАБОТЫ".\n'
    "- Пиши по-русски, коротко и по делу."
)


def _json_объект(content: str) -> dict:
    """Первый валидный JSON-объект из ответа модели.

    Модель иногда оборачивает JSON в ```fenced``` блок или добавляет текст —
    поэтому ищем сбалансированные скобки, а не режем по `[`/`]`.
    """
    text = str(content or "")
    start = text.find("{")
    while start != -1:
        depth = 0
        in_str = False
        escape = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(text[start:i + 1])
                    except Exception:
                        break
                    if isinstance(obj, dict):
                        return obj
                    break
        start = text.find("{", start + 1)
    return {}


def спросить_модель(transcript: str, order: dict) -> dict:
    """Один вызов OpenRouter. Секреты не логируем."""
    import urllib.request
    import mll2

    тело = {
        "model": mll2.настройки()["model"],
        "messages": [
            {"role": "system", "content": _SKILL_PROMPT},
            {"role": "user", "content":
                "Заказ: %s\nТЗ: %s\n\nТранскрипт сессии:\n%s" % (
                    order.get("title") or "", (order.get("description") or "")[:800],
                    transcript)},
        ],
        "max_tokens": 2200,
        "temperature": 0.2,
    }
    # hy4-flash без явного флага включает reasoning и возвращает пустой content.
    if str(тело["model"]).startswith("tencent/hy4"):
        тело["reasoning"] = {"enabled": False}
    req = urllib.request.Request(
        mll2.URL, data=json.dumps(тело, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + mll2._ключ()})
    d = mll2._запросить_с_ретраем(req)
    import mll_models
    return _json_объект(mll_models.response_content(d))


def skill_slug(name: str) -> str:
    """Латинский slug для скилла: Hermes кладёт скиллы в каталог по имени."""
    raw = str(name or "").strip().lower()
    raw = re.sub(r"[^a-z0-9]+", "-", raw).strip("-")
    return raw[:48].strip("-") or "order-skill"


def distill(transcript: str, order: dict) -> dict:
    """Дистиллят сессии: скилл + память + тип + ключевые слова."""
    text = (transcript or "").strip()
    if not text:
        return {"ok": False, "error": "Пустой транскрипт — дистиллировать нечего."}

    raw = спросить_модель(text, order)
    body = str(raw.get("skill_body") or "").strip()
    if not body or "НЕТ-ПОВТОРЯЕМОЙ-РАБОТЫ" in body:
        return {"ok": False, "error": "В сессии нет повторяемой работы — скилл не создан.",
                "raw": raw}

    kind = str(raw.get("kind") or "").strip().lower()
    from profile_graduation import KINDS
    if kind not in KINDS:
        kind = "manager"

    memory = [str(x).strip() for x in (raw.get("memory") or []) if str(x).strip()]
    return {
        "ok": True,
        "skill": {
            "name": skill_slug(raw.get("skill_name") or order.get("title") or "order"),
            "description": str(raw.get("skill_description") or "").strip()[:300],
            "body": body,
            "kind": kind,
        },
        "memory": memory[:6],
        "keywords": str(raw.get("keywords") or "").strip(),
        "kind": kind,
    }