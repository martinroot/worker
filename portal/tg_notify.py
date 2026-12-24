# -*- coding: utf-8 -*-
"""Уведомления в Telegram-группу о новых ready-заказах.
Токен и чат — в .env портала: TG_ORDERS_TOKEN / TG_ORDERS_CHAT."""
import json
import os
import re
import urllib.request
from pathlib import Path

from marketplace_names import marketplace_name
try:
    from marketplace_adapter import unify as _unify_order
except ImportError:  # pragma: no cover
    _unify_order = None
import mll2

_ДЕНЬ = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
def _ЭСК(t):
    """Экранирование HTML; принимает и числа (topic_id и т.п.)."""
    return (str(t if t is not None else "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _utf16_length(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


def _escape_with_limit(value, max_units: int, marker: str = " …[сокращено]") -> str:
    raw = str(value or "")
    parts = []
    used = 0
    consumed = 0
    for char in raw:
        escaped = _ЭСК(char)
        size = _utf16_length(escaped)
        if used + size > max_units:
            break
        parts.append(escaped)
        used += size
        consumed += 1
    if consumed < len(raw) and marker:
        suffix = _ЭСК(marker)
        suffix_size = _utf16_length(suffix)
        while parts and used + suffix_size > max_units:
            removed = parts.pop()
            used -= _utf16_length(removed)
        if used + suffix_size <= max_units:
            parts.append(suffix)
    return "".join(parts)


def url_отклика(order):
    """Canonical application URL — единая точка через marketplace_adapter.

    Никогда не берём URL из описания заказа или локальной песочницы.
    """
    if _unify_order:
        return _unify_order(order).get("apply_url") or None
    source = str(order.get("source") or "").lower()
    external = str(order.get("external_id") or "").strip()
    match = re.fullmatch(r"(?:WZ-|KW-|FL-|IN-)?([0-9]+)", external, re.I)
    if not match:
        return None
    project_id = match.group(1)
    if source == "workzilla":
        return f"https://client.work-zilla.com/freelancer/{project_id}?from=detail"
    if source == "kwork":
        return f"https://kwork.ru/new_offer?project={project_id}"
    if source == "fl":
        return f"https://www.fl.ru/projects/{project_id}/"
    if source == "insolvo":
        return f"https://insolvo.com/projects/{project_id}"
    return None


def клавиатура_согласия(card: dict) -> dict:
    """Одна кнопка под сообщением ленты: владелец подтверждает заказ."""
    source = str(card.get("source") or "биржа").strip()[:32]
    external = str(card.get("external_id") or card.get("id") or "").strip()[:48]
    data = "agree:%s:%s" % (source, external)
    if len(data.encode("utf-8")) > 64:
        return {}
    return {"inline_keyboard": [
        [
            {"text": "Откликнуться", "callback_data": data},
            {"text": "Good", "callback_data": "fb:good:" + data[len("agree:"):]},
            {"text": "Bad", "callback_data": "fb:bad:" + data[len("agree:"):]},
        ],
        [
            {"text": "🚫 Блек", "callback_data": "black:" + data[len("agree:"):]},
        ],
    ]}


def клавиатура_отклика(order, draft_id=None):
    """Same-message controls; Workzilla responses use a persisted draft ID.

    Под заказом — «Взять в работу»: одна кнопка делает всё (профиль из шаблона
    → топик → оркестрация и план). Раньше здесь была «Обучить профиль», но
    она только передавала ТЗ выбранному профилю, а владельцу приходилось
    доводить процесс руками.
    """
    if not url_отклика(order):
        return None
    row_id = str(order.get("id") or "")
    if not re.fullmatch(r"\d+", row_id):
        return None
    source = str(order.get("source") or "").lower()
    take_callback = "take:" + row_id
    if source == "workzilla" and re.fullmatch(r"[0-9a-f]{32}", str(draft_id or ""), re.I):
        rows = [
            [
                {"text": "✏️ Редактировать", "callback_data": "reply_edit:" + draft_id},
                {"text": "🚀 Откликнуться", "callback_data": "respond:" + draft_id},
            ],
            [{"text": "▶️ Взять в работу", "callback_data": take_callback}],
        ]
    else:
        apply_callback = "apply:" + row_id
        rows = [[
            {"text": "Подготовить черновик", "callback_data": apply_callback},
            {"text": "▶️ Взять в работу", "callback_data": take_callback},
        ]]
    if max(len(button["callback_data"].encode("utf-8")) for row in rows for button in row) > 64:
        return None
    return {"inline_keyboard": rows}


def взять_в_работу(order, *, profile: str = "", topic_id=None) -> str:
    """Отчёт владельцу после запуска: что создано и куда писать."""
    parts = ["✅ <b>Взял в работу</b>"]
    parts.append("Заказ: %s" % _ЭСК(str(order.get("title") or "")[:70]))
    if profile:
        parts.append("🤖 Профиль: <code>%s</code>" % _ЭСК(profile))
    if topic_id:
        parts.append("🗂 Топик: <code>%s</code>" % _ЭСК(topic_id))
    parts.append("Дальше агент работает сам: материалы, план и результат — в топике.")
    return "\n".join(parts)


def _конфиг():
    env = {}
    p = Path(__file__).parent / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, _, v = line.partition("=")
                env[k.strip()] = v.strip()
    return env.get("TG_ORDERS_TOKEN", ""), env.get("TG_ORDERS_CHAT", "")


def _api(метод, данные):
    токен, _ = _конфиг()
    if not токен:
        return False
    req = urllib.request.Request(
        "https://api.telegram.org/bot%s/%s" % (токен, метод),
        data=json.dumps(данные).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8")).get("ok")
    except Exception as e:
        print("tg_notify error:", str(e)[:120])
        return False


def текст_сырой_карточки(card: dict) -> str:
    """Короткая карточка для raw-потока: без оценок и фильтров."""
    source = str(card.get("source") or "биржа").strip()
    external = str(card.get("external_id") or card.get("id") or "").strip()
    title = str(card.get("title") or "").strip()[:300]
    description = str(card.get("description") or "").strip()[:400]
    price = card.get("price") or 0
    try:
        price_text = f"{float(price):,.0f} ₽"
    except (TypeError, ValueError):
        price_text = str(price)
    url = str(card.get("url") or card.get("project_url") or "").strip()
    lines = [f"🆕 <b>{_ЭСК(source)}</b> · {_ЭСК(external)}"]
    if title:
        lines.append(_ЭСК(title))
    if float(price or 0) > 0:
        lines.append(f"💰 {price_text}")
    if description:
        lines.append(_ЭСК(description))
    if url:
        lines.append(_ЭСК(url))
    return "\n".join(lines)


def послать_сырую_карточку(card: dict) -> bool:
    """Publish every new exchange card immediately, bypassing MLL."""
    token, chat = _конфиг()
    if not token or not chat:
        return False
    return bool(_api("sendMessage", {
        "chat_id": chat,
        "text": текст_сырой_карточки(card),
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
        "reply_markup": клавиатура_согласия(card),
    }))


def _вердикт_подпись(вердикт, score, риск) -> str:
    """Честная подпись к оценке: отклонённый заказ не «готов взять»."""
    if вердикт == "reject" or (риск is not None and риск >= 70):
        return "не подходит"
    if score is not None and _is_int(score) and int(score) < 40:
        return "не подходит"
    if вердикт == "ready" or (score is not None and _is_int(score) and int(score) >= 40):
        return "готов взять агентом"
    return "оценка"


def _is_int(value) -> bool:
    """True для настоящего int (не bool)."""
    return isinstance(value, int) and not isinstance(value, bool)


def текст_заказа(стр, pass2):
    """Operator card: project score, buyer risk and the generated reply draft."""
    pass2 = pass2 if isinstance(pass2, dict) else {}
    заг = _escape_with_limit(стр.get("title") or "без названия", 260, "…")
    source = str(стр.get("source") or "?").lower()
    card = _unify_order(стр) if _unify_order else {}
    src = card.get("market_name") or marketplace_name(source)
    цена = стр.get("price")
    price_label = ("₽%s" % _ЭСК(str(цена))) if цена is not None else "бюджет не указан"
    строка = "💰 %s | 🏷 %s" % (price_label, _ЭСК(src))
    if стр.get("external_id"):
        строка += " · <code>%s</code>" % _escape_with_limit(стр["external_id"], 191, "")
    header = ["🎯 <b>%s</b>" % заг, "", строка]

    analysis = []
    score = pass2.get("score")
    вердикт = str(pass2.get("verdict") or "").strip().lower()
    риск = pass2.get("customer_risk_score")
    try:
        риск_число = int(риск) if риск is not None else None
    except (TypeError, ValueError):
        риск_число = None

    # Три числа 0–100, как просил владелец: Оценка / Скамность / Агент.
    analysis.append("📊 <b>Оценка: %s</b> — %s" % (
        _ЭСК(str(score)) if score is not None else "—",
        _вердикт_подпись(вердикт, score, риск_число)))
    if pass2.get("time"):
        analysis.append("⏱ %s" % _escape_with_limit(pass2["time"], 100, ""))
    if pass2.get("cost") is not None:
        analysis.append("💵 Оценка стоимости: ₽%s" % _ЭСК(str(pass2["cost"])))

    risk = pass2.get("customer_risk_score")
    метка = mll2.риск_метка(risk)
    # 0 — это «чисто», а не «нет данных». Пусто только если поля реально нет.
    if risk is None or метка == "н/д":
        analysis.append("🕵️ <b>Скамность: —</b> (нет данных)")
    else:
        analysis.append("🕵️ <b>Скамность: %s</b> · %s" % (_ЭСК(str(risk)), _ЭСК(метка)))
        reasons = pass2.get("customer_risk_reasons") or []
        shown = 0
        for reason in reasons:
            # Технические коды вроде insufficient_public_data владельцу не нужны.
            text = str(reason)
            if text.strip().lower() in {"insufficient_public_data", "none", "n/a", ""}:
                continue
            analysis.append("   • %s" % _escape_with_limit(text, 130, "…"))
            shown += 1
            if shown >= 2:
                break

    agentic = pass2.get("agentic")
    агент = mll2.агент_метка(agentic)
    if агент == "н/д":
        analysis.append("🤖 <b>Агент: —</b>")
    else:
        analysis.append("🤖 <b>Агент: %s</b> · %s" % (_ЭСК(str(agentic)), _ЭСК(агент)))

    reply = str(pass2.get("reply_draft") or "").strip()
    analysis.extend(["", "💬 <b>Ответ заказчику:</b>"])
    words = len(reply.split()) if reply else 0
    if reply:
        analysis.append(
            _escape_with_limit(reply, 1200, " …[черновик сокращён]"))
        analysis.append("   <i>%s слов</i>" % words)
    else:
        analysis.append("Черновик пока не сгенерирован")

    # Материалы заказа: файлы идут вложениями под карточкой, но владельцу
    # полезно видеть их и в тексте — особенно если файл не скачался.
    try:
        файлы = _вложения(стр)
    except Exception:
        файлы = []
    if файлы:
        analysis.append("")
        analysis.append("📎 <b>Файлы заказа: %s</b>" % len(файлы))
        for item in файлы[:6]:
            имя = _escape_with_limit(item.get("name") or "вложение", 90, "…")
            if item.get("path"):
                размер = item.get("size")
                analysis.append("• %s%s" % (имя, " · %.1f МБ" % (float(размер) / 1048576)
                                           if isinstance(размер, (int, float)) and размер else ""))
            else:
                analysis.append("• %s · не скачан" % имя)

    url = str(стр.get("project_url") or "")
    if not url:
        external = str(стр.get("external_id") or "")
        prefix = external.split("-")[0].lower()
        number = external.split("-", 1)[-1]
        base = {"kw": "https://kwork.ru/projects/", "fl": "https://www.fl.ru/projects/"}.get(prefix)
        if base:
            url = base + number
    if url.startswith("https://"):
        analysis.extend(["", '<a href="%s">Открыть заказ ↗</a>' % _escape_with_limit(url, 700, "")])

    header_text = "\n".join(header)
    analysis_text = "\n".join(analysis)
    description = str(стр.get("description") or "").strip()
    if not description:
        text = header_text + "\n\n" + analysis_text
    else:
        description_prefix = "\n\n📄 <b>ТЗ проекта:</b>\n"
        joiner = "\n\n"
        available = 4096 - _utf16_length(header_text + joiner + analysis_text) - _utf16_length(description_prefix) - _utf16_length(joiner)
        if available > 0:
            excerpt = _escape_with_limit(description, available)
            text = header_text + description_prefix + excerpt + joiner + analysis_text
        else:
            text = header_text + "\n\n" + analysis_text
    if _utf16_length(text) > 4096:
        # Keep the answer and risk summary intact; trim only the least-priority brief section.
        reserve = _utf16_length(header_text + "\n\n" + analysis_text)
        if reserve <= 4096:
            available = max(0, 4096 - reserve - _utf16_length(description_prefix) - _utf16_length(joiner))
            text = header_text + description_prefix + _escape_with_limit(description, available) + joiner + analysis_text
        else:
            text = _escape_with_limit(header_text + "\n\n" + analysis_text, 4096, " …[сообщение сокращено]")
    return text


def _вложения(стр):
    """Вложения заказа: [{name,path,url,mime_type}].

    Источников два, и оба обязательны:
      * `raw_json.attachments` — этап 1 (парсер, если файлы уже там);
      * `analysis_json.details.attachments` — этап 2 (детали после блэклиста).

    17.11: после переноса деталей на этап 2 файлы оказались только в
    `analysis_json`, а Telegram-отправка читала лишь `raw_json` — и в чат
    ничего не подгружалось.
    """
    items: list = []
    for field in ("raw_json", "analysis_json"):
        try:
            raw = стр.get(field) or {}
            if isinstance(raw, str):
                raw = json.loads(raw) if raw.strip() else {}
        except Exception:
            continue
        if not isinstance(raw, dict):
            continue
        found = raw.get("attachments")
        if not found and isinstance(raw.get("details"), dict):
            found = raw["details"].get("attachments")
        if isinstance(found, list):
            items.extend(item for item in found if isinstance(item, dict))

    # Один и тот же файл может прийти из обоих источников.
    out: list[dict] = []
    seen: set[str] = set()
    for item in items:
        key = str(item.get("path") or item.get("url") or item.get("name") or "")
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def послать_вложения(стр, чат=None, токен=None, items_override=None):
    """Send downloaded files as Telegram media; retain URL-only references as links.

    `items_override` — готовый список с подписями (см. `доставить_файлы`).
    """
    if чат is None or токен is None:
        токен_из_конфига, чат_из_конфига = _конфиг()
        токен = токен or токен_из_конфига
        чат = чат or чат_из_конфига
    import attach_send
    items = items_override if items_override is not None else _вложения(стр)
    local=[]
    url_only=[]
    seen=set()
    for item in items[:12]:
        if not isinstance(item,dict):
            continue
        key=str(item.get("path") or item.get("url") or item.get("name") or "")
        if not key or key in seen:
            continue
        seen.add(key)
        path=str(item.get("path") or "")
        if path and os.path.isfile(path):
            local.append(item)
        elif item.get("url"):
            url_only.append(item)
    result=attach_send.послать_вложения(токен,чат,local) if local else {"sent":0,"failed":0,"total":0}
    for item in url_only:
        _api("sendMessage",{"chat_id":чат,
             "text":"📎 Файл не удалось скачать на сервер: %s\n%s" % (_ЭСК(item.get("name") or "вложение"),_ЭСК(item["url"])),
             "disable_web_page_preview":True})
    _послать_предупреждение_об_вложении(чат,
        str({k: v for k, v in (стр or {}).items()
             if k in ("external_id", "order_number", "id")}), result)
    return {**result,"url_only":len(url_only)}


#: Чтобы не заспамить чат одним и тем же «не удалось» каждый тик.
_ПРЕДУПРЕЖДЕНИЯ: set = set()


def _уже_предупреждали(key: str) -> bool:
    """Одно предупреждение на заказ+файл, а не каждую минуту."""
    if key in _ПРЕДУПРЕЖДЕНИЯ:
        return True
    _ПРЕДУПРЕЖДЕНИЯ.add(key)
    # Не даём множеству расти бесконечно в долгоживущем процессе.
    if len(_ПРЕДУПРЕЖДЕНИЯ) > 500:
        _ПРЕДУПРЕЖДЕНИЯ.clear()
        _ПРЕДУПРЕЖДЕНИЯ.add(key)
    return False


def _послать_предупреждение_об_вложении(чат, order_ref, result):
    """Честный отчёт: что не ушло и где файл лежит локально.

    Владелец: «качаем на локальный ПК, и для агента просто описываем путь,
    нужно обрабатывать исключения». Без путей агент не может продолжить,
    а повторное сообщение каждый тик только замусоривает чат.
    """
    if not result.get("failed"):
        return
    key = "%s:%s" % (чат, order_ref)
    if _уже_предупреждали(key):
        return
    lines = ["⚠️ Не удалось подтвердить отправку %s из %s локальных вложений "
             "в Telegram. Автоповтор не выполнялся во избежание дублей."
             % (result["failed"], result["total"])]
    for item in (result.get("local_paths") or []):
        lines.append("📁 <code>%s</code> — %s (%s байт)"
                     % (_ЭСК(item.get("path") or ""),
                        _ЭСК(item.get("name") or "файл"),
                        item.get("size") or 0))
    lines.append("Файлы остались на диске — агент работает по этим путям.")
    _api("sendMessage", {"chat_id": чат,
                         "text": "\n".join(lines),
                         "parse_mode": "HTML"})


def _connect():
    """Соединение с БД портала (для отметки «файлы отправлены»)."""
    import pymysql
    import copy
    from app import DB
    cfg = copy.copy(DB)
    cfg.setdefault("cursorclass", pymysql.cursors.DictCursor)
    return pymysql.connect(**cfg, autocommit=True)


def ensure_files_column() -> None:
    """Колонки отметки доставки и счётчика файлов (миграция старых установок)."""
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute("SHOW COLUMNS FROM market_projects LIKE 'files_sent_at'")
        if not cur.fetchall():
            cur.execute("ALTER TABLE market_projects "
                        "ADD COLUMN files_sent_at DATETIME NULL")
        cur.execute("SHOW COLUMNS FROM market_projects LIKE 'files_count'")
        if not cur.fetchall():
            cur.execute("ALTER TABLE market_projects "
                        "ADD COLUMN files_count INT NOT NULL DEFAULT 0")
    except Exception as exc:
        print("tg_notify: files columns migration failed:", str(exc)[:120])
    finally:
        conn.close()


# Совместимость с прежним именем вызова.
ensure_files_columns = ensure_files_column


def _записать_файлы(order_id, *, sent: int, total: int) -> None:
    """Фиксирует, сколько файлов реально ушло, и когда.

    18.11: отметка ставилась даже когда файлов не было (заказ 22540683 —
    `files_sent_at` заполнен при нуле файлов). Теперь пишем ТОЛЬКО при
    фактической отправке, а счётчик храним в `files_count` — по нему в
    таблице видно, сколько материалов у заказа.
    """
    if sent <= 0:
        return
    try:
        conn = _connect()
        try:
            cur = conn.cursor()
            cur.execute(
                "UPDATE market_projects SET files_count=%s, files_sent_at=NOW() "
                "WHERE id=%s", (int(sent), int(order_id)))
        finally:
            conn.close()
    except Exception as exc:
        print("tg_notify: could not record files:", str(exc)[:120])


def _файлы_отправлены(order_id) -> bool:
    """Файлы этого заказа уже отправлены? (защита от дублей в чате)"""
    try:
        conn = _connect()
        try:
            cur = conn.cursor()
            cur.execute("SELECT files_sent_at FROM market_projects WHERE id=%s",
                        (int(order_id),))
            row = cur.fetchone()
        finally:
            conn.close()
    except Exception:
        return False
    if not row:
        return False
    value = row.get("files_sent_at") if isinstance(row, dict) else None
    return value is not None


def _пометить_файлы_отправленными(order_id) -> None:
    try:
        conn = _connect()
        try:
            cur = conn.cursor()
            cur.execute("UPDATE market_projects SET files_sent_at=NOW() WHERE id=%s",
                        (int(order_id),))
        finally:
            conn.close()
    except Exception as exc:
        print("tg_notify: could not mark files sent:", str(exc)[:120])


def _pass2_из_строки(стр) -> dict:
    """Достать pass2 из analysis_json — для повторной публикации при поздних файлах."""
    try:
        data = json.loads(str((стр or {}).get("analysis_json") or "{}"))
        p = data.get("pass2")
        return dict(p) if isinstance(p, dict) else {}
    except Exception:
        return {}


def _отправить_файлы_под_карточкой(стр, чат, токен) -> dict:
    """Только медиа, но уже после отправленной карточки. Вызывать не напрямую."""
    items = _вложения(стр)
    if not items:
        return {"ok": True, "sent": 0, "failed": 0, "total": 0, "skipped": False}
    captioned = []
    for item in items:
        prepared = dict(item)
        prepared["caption"] = _подпись_файла(стр, item)
        captioned.append(prepared)
    if not any((i.get("path") or "") for i in captioned):
        return {"ok": True, "sent": 0, "failed": 0, "total": 0,
                "skipped": False, "url_only": len(captioned)}
    sent_result = послать_вложения(стр, чат, токен, items_override=captioned)
    ok = int(sent_result.get("sent") or 0)
    total = int(sent_result.get("total") or 0)
    order_id = (стр or {}).get("id")
    if ok and order_id is not None:
        try:
            _записать_файлы(order_id, sent=ok, total=total)
        except Exception:
            pass
    return {"ok": True, "sent": ok, "failed": int(sent_result.get("failed") or 0),
            "total": total, "skipped": False,
            "url_only": sent_result.get("url_only", 0)}


def опубликовать_с_файлами(стр, pass2=None, *, чат=None, токен=None, keyboard=None) -> bool:
    """Сначала карточка заказа, СРАЗУ после неё — файлы с подписью заказа.

    Это единственный разрешённый путь публикации материалов в чат.
    """
    if чат is None or токен is None:
        токен_из_конфига, чат_из_конфига = _конфиг()
        токен = токен or токен_из_конфига
        чат = чат or чат_из_конфига
    if not чат:
        return False
    payload = {"chat_id": чат, "text": текст_заказа(стр, pass2 or {}),
               "parse_mode": "HTML", "disable_web_page_preview": True}
    if keyboard is None:
        keyboard = клавиатура_отклика(стр)
    rows = list((keyboard or {}).get("inline_keyboard") or [])
    agree = клавиатура_согласия(стр).get("inline_keyboard") or []
    if agree:
        rows.append(agree[0])
    if rows:
        payload["reply_markup"] = {"inline_keyboard": rows}
    if not _api("sendMessage", payload):
        return False
    _отправить_файлы_под_карточкой(стр, чат, токен)
    return True


def доставить_файлы(стр, чат=None, токен=None) -> dict:
    """Поздние файлы: НЕ отдельная отправка, а перепубликация заказа + файлы.

    Если карточка ещё не публиковалась (pass2.notified отсутствует), файлы
    не уходят — их возьмёт с собой `послать_ready()`. Если файлы уже ушли,
    ничего не повторяем.
    """
    if чат is None or токен is None:
        токен_из_конфига, чат_из_конфига = _конфиг()
        токен = токен or токен_из_конфига
        чат = чат or чат_из_конфига

    items = _вложения(стр)
    if not items:
        return {"ok": True, "sent": 0, "failed": 0, "total": 0, "skipped": False}
    order_id = стр.get("id")
    try:
        if order_id is not None and _файлы_отправлены(order_id):
            return {"ok": True, "sent": 0, "failed": 0, "total": 0, "skipped": True}
    except Exception:
        pass

    pass2 = _pass2_из_строки(стр)
    if not pass2.get("notified"):
        # Карточка ещё не вышла — файлы подождут её в послать_ready().
        return {"ok": True, "sent": 0, "failed": 0, "total": 0, "skipped": True,
                "reason": "card_not_published"}

    ok = опубликовать_с_файлами(стр, pass2, чат=чат, токен=токен)
    if not ok:
        return {"ok": False, "sent": 0, "failed": len(items), "total": len(items),
                "skipped": False, "reason": "card_resend_failed"}

    # Файлы уже отправлены внутри опубликовать_с_файлами().
    local = [i for i in items if (i.get("path") or "") and os.path.isfile(str(i["path"]))]
    return {"ok": True, "sent": len(local), "failed": 0, "total": len(local),
            "skipped": False, "republished": True}


def _подпись_файла(стр, item) -> str:
    """Подпись под файлом: какой это заказ, чтобы файл не висел в воздухе."""
    title = " ".join(str(стр.get("title") or "").split())[:80]
    external = str(стр.get("external_id") or "")
    name = str(item.get("name") or "файл")
    return "📎 <b>%s</b> · %s\n%s" % (_ЭСК(title or "Заказ"), _ЭСК(external), _ЭСК(name))


def послать_ready(стр, pass2):
    """Отправить ready-карточку; Workzilla controls always point at a persisted draft."""
    import fast_feed
    if not fast_feed.legacy_enabled():
        return False
    токен, чат = _конфиг()
    if not чат:
        return False
    source = str(стр.get("source") or "").lower()
    shown_pass2 = dict(pass2) if isinstance(pass2, dict) else {}
    keyboard = клавиатура_отклика(стр)
    if (source == "workzilla" and shown_pass2.get("reply_draft")
            and not shown_pass2.get("reply_from_separate_call")):
        try:
            import offer_drafts
            draft = offer_drafts.ensure_from_pass2(стр, shown_pass2)
            if draft and draft.get("draft_text"):
                shown_pass2["reply_draft"] = draft["draft_text"]
                status = str(draft.get("status") or "")
                if status in {"draft", "test_prepared"}:
                    keyboard = клавиатура_отклика(стр, draft_id=str(draft["id"]))
                elif status in {"sent", "uncertain", "sending", "approved"}:
                    keyboard = None
        except Exception as exc:
            print("tg_notify: response draft prepare failed:", type(exc).__name__)
    return опубликовать_с_файлами(стр, shown_pass2,
                                keyboard=keyboard if keyboard is not None else {})
