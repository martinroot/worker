"""Передача заказа в шлюз: чистка чата, краткая выжимка, закреп.

Владелец (17.11): «Нужно, возможно для всех в чате чистить сообщения, как
админ группы. Напоминаю Группа исполнителя -1004489232913».

Факт, снятый через `getChatMember` 17.11: бот шлюза — администратор группы с
`can_delete_messages=true`, то есть Telegram разрешает ему удалить ЛЮБОЕ
сообщение в этом чате, а не только своё.

Что нельзя обойти (ограничения Bot API, не наш код):
  * Bot API не отдаёт список сообщений чата — удалить можно только известный
    `message_id`. Поэтому чистка идёт по журналу + ограниченный проход вниз от
    самой свежей точки (`sweep`);
  * сообщения старше 48 часов Telegram удалить не даёт — это `failed`, а не
    «сломалось».

Токен берётся из `.env` профиля Hermes и НИКОГДА не печатается в лог/чат.
"""
from __future__ import annotations

import copy
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ENV_PATH = Path(__file__).with_name(".env")
#: Сколько символов ТЗ попадает в закреплённую выжимку.
BRIEF_LIMIT = 700
#: Сколько подряд неудачных удалений считать концом диапазона.
MISS_LIMIT = 20


def _env(name: str, default: str = "") -> str:
    value = str(os.environ.get(name) or "").strip()
    if value:
        return value
    if not ENV_PATH.is_file():
        return default
    try:
        for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except Exception:
        return default
    return default


def gateway_token() -> str:
    """Токен Hermes-шлюза: его бот состоит в шлюз-чате и является админом."""
    profile = (os.environ.get("HERMES_PROFILE") or "slug").strip() or "slug"
    root = Path(os.environ.get("HERMES_PROFILES_DIR") or
                (Path.home() / "AppData" / "Local" / "hermes" / "profiles"))
    candidate = root / profile / ".env"
    if not candidate.is_file():
        for alternative in root.glob("*/.env"):
            candidate = alternative
            break
    if not candidate.is_file():
        return ""
    try:
        for line in candidate.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("TELEGRAM_BOT_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except Exception:
        return ""
    return ""


def orders_token() -> str:
    return _env("TG_ORDERS_TOKEN") or _env("TELEGRAM_BOT_TOKEN")


def token_for(chat: Any) -> str:
    """Токен, которым этот чат реально доступен: шлюзовый, иначе бота заказов."""
    return gateway_token() or orders_token()


def exec_chat() -> str:
    return _env("TG_EXEC_CHAT") or _env("EXEC_CHAT_ID") or "-1004489232913"


def _api(method: str, payload: dict, token: str | None = None,
         timeout: int = 20) -> dict:
    tok = token or gateway_token() or orders_token()
    if not tok:
        return {"ok": False, "error": "no gateway bot token"}
    req = urllib.request.Request(
        "https://api.telegram.org/bot%s/%s" % (tok, method),
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Telegram кладёт причину в body: "chat not found", "message can't be deleted".
        try:
            detail = json.loads(exc.read().decode("utf-8"))
            return {"ok": False, "error": str(detail.get("description") or detail)[:300],
                    "code": exc.code}
        except Exception:
            return {"ok": False, "error": "HTTP %s" % exc.code, "code": exc.code}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:200]}


def _chat_id(chat: Any) -> str:
    return str(chat or "").strip() or exec_chat()


def _connect():
    import pymysql
    from app import DB
    cfg = copy.copy(DB)
    cfg.setdefault("cursorclass", pymysql.cursors.DictCursor)
    return pymysql.connect(**cfg, autocommit=True)


def ensure_schema() -> None:
    """Таблица журнала сообщений чата + миграция старых установок."""
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "CREATE TABLE IF NOT EXISTS chat_messages ("
            " chat_id VARCHAR(32) NOT NULL, message_id BIGINT NOT NULL, "
            " from_id BIGINT NULL, is_ours TINYINT NOT NULL DEFAULT 1, "
            " sent_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
            " PRIMARY KEY (chat_id, message_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4")
        cur.execute("SHOW COLUMNS FROM chat_messages LIKE 'from_id'")
        if not cur.fetchall():
            cur.execute("ALTER TABLE chat_messages ADD COLUMN from_id BIGINT NULL")
        cur.execute("SHOW COLUMNS FROM chat_messages LIKE 'is_ours'")
        if not cur.fetchall():
            cur.execute("ALTER TABLE chat_messages ADD COLUMN is_ours TINYINT NOT NULL DEFAULT 1")
    finally:
        conn.close()


def remember_message(chat: Any, message_id: int, *, from_id: int | None = None,
                     is_ours: bool = True) -> None:
    """Запоминает сообщение: чьё оно и когда — чтобы потом удалить."""
    chat_id = _chat_id(chat)
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO chat_messages (chat_id,message_id,from_id,is_ours) "
            "VALUES (%s,%s,%s,%s) ON DUPLICATE KEY UPDATE "
            "from_id=VALUES(from_id), is_ours=VALUES(is_ours)",
            (chat_id, int(message_id), from_id, 1 if is_ours else 0))
    finally:
        conn.close()


def observe_message(chat: Any, message_id: int, from_id: int | None = None,
                    *, is_ours: bool = False) -> None:
    """Регистрирует ЧУЖОЕ сообщение, чтобы админ мог его удалить.

    Bot API не отдаёт историю, поэтому удалить чужое можно только зная его
    `message_id` — кто-то должен его увидеть и записать.
    """
    remember_message(chat, message_id, from_id=from_id, is_ours=is_ours)


def tracked_messages(chat: Any, *, ours_only: bool = False, limit: int = 500) -> list[int]:
    """Известные message_id, начиная с САМОГО СВЕЖЕГО."""
    chat_id = _chat_id(chat)
    conn = _connect()
    try:
        cur = conn.cursor()
        sql = ("SELECT message_id FROM chat_messages WHERE chat_id=%s"
               + (" AND is_ours=1" if ours_only else "")
               + " ORDER BY sent_at DESC, message_id DESC LIMIT %s")
        cur.execute(sql, (chat_id, int(limit)))
        rows = cur.fetchall()
    finally:
        conn.close()
    out: list[int] = []
    for row in rows:
        value = row.get("message_id") if isinstance(row, dict) else row[0]
        try:
            out.append(int(value))
        except Exception:
            continue
    return out


def newest_known(chat: Any) -> int | None:
    ids = tracked_messages(chat, limit=1)
    return ids[0] if ids else None


def forget_messages(chat: Any, message_ids: list[int]) -> None:
    if not message_ids:
        return
    chat_id = _chat_id(chat)
    conn = _connect()
    try:
        cur = conn.cursor()
        for message_id in message_ids:
            cur.execute("DELETE FROM chat_messages WHERE chat_id=%s AND message_id=%s",
                        (chat_id, int(message_id)))
    finally:
        conn.close()


def bot_can_delete_all(chat: Any) -> dict:
    """Права бота в чате: может ли он удалять ЛЮБЫЕ сообщения как админ."""
    chat_id = _chat_id(chat)
    token = gateway_token() or orders_token()
    me = _api("getMe", {}, token=token)
    bot_id = (me.get("result") or {}).get("id")
    if not bot_id:
        return {"ok": False, "chat_id": chat_id, "can_delete_all": False,
                "error": me.get("error") or "getMe failed"}
    member = _api("getChatMember", {"chat_id": chat_id, "user_id": bot_id}, token=token)
    info = member.get("result") or {}
    status = str(info.get("status") or "")
    can_delete = bool(info.get("can_delete_messages"))
    is_admin = status in ("administrator", "creator")
    return {"ok": bool(member.get("ok")), "chat_id": chat_id, "bot_id": bot_id,
            "status": status, "can_delete_messages": can_delete,
            "can_delete_all": is_admin and can_delete,
            "error": None if member.get("ok") else (member.get("error") or "getChatMember failed")}


def delete_message(chat: Any, message_id: int) -> dict:
    """Удаляет сообщение ЛЮБОГО автора — опирается на админ-право бота."""
    return _api("deleteMessage", {"chat_id": _chat_id(chat), "message_id": int(message_id)})


def _sweep(chat_id: str, top: int, known: set[int], limit: int) -> list[int]:
    """Проход вниз от самой свежей точки: вылавливает сообщения вне журнала.

    Удаляем сразу при нахождении — так чужое сообщение не нужно отдельно
    регистрировать. Стоп после `MISS_LIMIT` подряд неудач: значит ниже уже
    либо ничего нет, либо сообщения старше 48 ч.
    """
    found: list[int] = []
    misses = 0
    candidate = int(top)
    for _ in range(max(0, int(limit))):
        candidate -= 1
        if candidate <= 0:
            break
        if candidate in known:
            continue
        if delete_message(chat_id, candidate).get("ok"):
            found.append(candidate)
            misses = 0
        else:
            misses += 1
            if misses >= MISS_LIMIT:
                break
    return found


def clean_history(chat: Any, *, keep_last: int = 0, scope: str = "all",
                  sweep: int = 0) -> dict:
    """Чистит чат.

    scope="all"  — любые известные сообщения (нужно админ-право бота).
    scope="mine" — только наши.
    keep_last=N  — оставить самые свежие N сообщений.
    sweep=K      — дополнительно пройти K идентификаторов вниз от свежайшей
                   точки, удаляя попутно (поз. 0 = только журнал).
    """
    chat_id = _chat_id(chat)
    if scope not in ("all", "mine"):
        scope = "all"
    sweep = max(0, int(sweep))
    ids = tracked_messages(chat_id, ours_only=(scope == "mine"),
                           limit=max(500, sweep) if sweep else 500)
    if keep_last > 0:
        ids = ids[keep_last:]

    swept: list[int] = []
    if scope == "all" and sweep > 0:
        top = max(ids) if ids else newest_known(chat_id)
        if top:
            swept = _sweep(chat_id, top, set(ids), sweep)

    deleted, failed, deleted_ids = 0, 0, []
    for message_id in ids:
        if delete_message(chat_id, message_id).get("ok"):
            deleted += 1
            deleted_ids.append(int(message_id))
        else:
            failed += 1
    deleted += len(swept)
    if deleted_ids:
        forget_messages(chat_id, deleted_ids)
    return {"ok": True, "chat_id": chat_id, "scope": scope,
            "deleted": deleted, "failed": failed,
            "known": len(ids), "swept": len(swept)}


def send_message(chat: Any, text: str, *, keyboard: dict | None = None,
                 pin: bool = False) -> dict:
    """Отправляет сообщение и опционально закрепляет его."""
    chat_id = _chat_id(chat)
    payload: dict[str, Any] = {"chat_id": chat_id, "text": text,
                               "parse_mode": "HTML", "disable_web_page_preview": True}
    if keyboard:
        payload["reply_markup"] = keyboard
    result = _api("sendMessage", payload, token=token_for(chat_id))
    message_id = ((result.get("result") or {}).get("message_id")
                  if isinstance(result.get("result"), dict) else None)
    if message_id:
        remember_message(chat_id, message_id, is_ours=True)
        if pin:
            _api("pinChatMessage", {"chat_id": chat_id, "message_id": message_id,
                                    "disable_notification": True}, token=token_for(chat_id))
    result["message_id"] = message_id
    return result


def build_brief(order: dict, evaluation: dict | None = None) -> str:
    """Краткая выжимка по заказу: кто, что, сколько, что уже известно."""
    evaluation = evaluation or {}
    title = str(order.get("title") or "").strip()
    price = order.get("price")
    description = " ".join(str(order.get("description") or "").split())
    if len(description) > BRIEF_LIMIT:
        description = description[:BRIEF_LIMIT].rstrip() + "…"
    score = evaluation.get("score")
    risks = evaluation.get("risks") or []
    lines = [
        "📦 <b>%s</b>" % _esc(title or "Заказ"),
        "🆔 <code>%s</code> · биржа: %s" % (_esc(order.get("external_id") or ""),
                                           _esc(order.get("source") or "")),
    ]
    if order.get("order_number"):
        lines.append("🔖 Заказ № <code>%s</code>" % _esc(order.get("order_number")))
    if price:
        lines.append("💰 Бюджет: %s ₽" % _esc(price))
    if score is not None:
        lines.append("📊 Оценка: %s/100" % _esc(score))
    if risks:
        joined = "; ".join(str(item) for item in risks[:3])
        lines.append("⚠️ Риски: %s" % _esc(joined[:300]))
    if description:
        lines.append("\n<b>ТЗ:</b> %s" % _esc(description))
    lines.append("\n_Работаем здесь. Отвечаю по этому заказу._")
    return "\n".join(lines)


def _esc(value: Any) -> str:
    text = str(value if value is not None else "")
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def handoff(order: dict, *, evaluation: dict | None = None, chat: Any = None,
            clean: bool = True, keyboard: dict | None = None,
            clean_scope: str = "all") -> dict:
    """Хендофф: (опционально) чистка → выжимка → закреп, с фактическим итогом.

    Возвращает реальный результат: `message_id`, `pinned`, счётчики чистки.
    Если токена нет или Telegram отказал — `ok=False` и никакого «успеха».
    """
    chat_id = _chat_id(chat)
    ensure_schema()
    cleaned = (clean_history(chat_id, scope=clean_scope) if clean
               else {"ok": True, "deleted": 0, "failed": 0})
    sent = send_message(chat_id, build_brief(order, evaluation), keyboard=keyboard, pin=True)
    if not sent.get("ok"):
        return {"ok": False, "error": sent.get("error") or "send failed",
                "cleaned": cleaned, "chat_id": chat_id}
    pinned = False
    if sent.get("message_id"):
        token = token_for(chat_id)
        pin = _api("pinChatMessage", {"chat_id": chat_id, "message_id": sent["message_id"],
                                      "disable_notification": True}, token=token)
        pinned = bool(pin.get("ok"))
        if not pinned:
            retry = _api("pinChatMessage", {"chat_id": chat_id,
                                            "message_id": sent["message_id"]}, token=token)
            pinned = bool(retry.get("ok"))
    return {"ok": True, "chat_id": chat_id, "message_id": sent.get("message_id"),
            "pinned": pinned, "cleaned": cleaned,
            "brief_length": len(build_brief(order, evaluation))}