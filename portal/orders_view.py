"""Таблица текущих заказов для витрины портала (вместо канбана).

Данные:
  * registry.db (SQLite, строго read-only) — flow + последнее событие flow_log.
  * wz_cache.json — кэш живых статусов Workzilla, его наполняет фоновый
    сборщик wz_pull.py через `bun task_status.ts <id> --json`.

Страница сама обновляет JSON раз в 30 секунд, без перезагрузки.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

REGISTRY = Path(r"C:\Users\Administrator\browser-automation\reviews\data\registry.db")
CACHE = Path(__file__).with_name("wz_cache.json")

# exchange_status → (подпись, цвет)
ВНЕШНИЕ = {
    "in_work": ("В работе", "blue"),
    "queued": ("В очереди", "grey"),
    "submitted": ("Сдан", "green"),
    "removed": ("Отменён", "red"),
    "unknown": ("Не сверено", "grey"),
    "": ("Без статуса", "grey"),
}
# внутренний этап flow.state → подпись
ЭТАПЫ = {
    "discovered": "найден", "bid": "отклик", "assigned": "назначен",
    "executing": "исполняется", "published": "опубликован",
    "submitted": "сдан", "closed": "закрыт", "preparing": "готовится",
    "working": "в работе", "need-info": "нужны данные",
}


def _кэш() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def контекст_заказа(wid: str) -> dict:
    """Return the full cached Workzilla brief only when the assignment dialog opens."""
    key = str(wid or "").strip()
    if not key.isdigit():
        raise KeyError("invalid Workzilla order id")
    live = _кэш().get(key) or {}
    return {
        "wid": key,
        "title": str(live.get("title") or ""),
        "description": str(live.get("тз") or ""),
        "url": str(live.get("url") or f"https://client.work-zilla.com/freelancer/{key}"),
    }


def собрать() -> dict:
    """Читает базу и кэш, возвращает словарь со счётчиками и строками."""
    кэш = _кэш()
    строки = []
    with sqlite3.connect(f"file:{REGISTRY}?mode=ro", uri=True) as con:
        con.row_factory = sqlite3.Row
        последние = {r["number"]: r for r in con.execute(
            "SELECT number, message, created_at FROM flow_log "
            "WHERE id IN (SELECT MAX(id) FROM flow_log GROUP BY number)")}
        for r in con.execute("SELECT * FROM flow"):
            d = dict(r)
            if d["exchange_status"] in ("unknown",) and not d["status_note"] \
                    and not d["published_url"] and d["state"] in ("discovered", "closed"):
                # мусор старого харвеста — не показываем в "текущих"
                держать = False
            else:
                держать = True
            if not держать:
                continue
            wid = d["number"].replace("WO-", "") if d["number"].startswith("WO-") else ""
            if not wid.isdigit():
                # хеш-номера: настоящий id биржи лежит в target
                t = str(d["target"] or "")
                wid = t if t.isdigit() else ""
            жив = кэш.get(wid) or {}
            событие = последние.get(d["number"])
            строки.append({
                "number": d["number"],
                "wid": wid,
                "state": d["state"],
                "state_ru": ЭТАПЫ.get(d["state"], d["state"] or "—"),
                "exchange": d["exchange_status"],
                "exchange_ru": ВНЕШНИЕ.get((d["exchange_status"] or ""), ("?", "grey"))[0],
                "цвет": ВНЕШНИЕ.get((d["exchange_status"] or ""), ("?", "grey"))[1],
                "note": d["status_note"] or "",
                "title": жив.get("title") or "",
                "stages": жив.get("этапы") or [],
                "buttons": жив.get("кнопки") or [],
                "messages": жив.get("messages"),
                "tz": (жив.get("тз") or "")[:400],
                "tz_full": жив.get("тз") or "",
                "wz_status": жив.get("status") or "",
                "wz_at": жив.get("fetched_at") or "",
                "wz_error": жив.get("error") or "",
                "target": d["target"] or "",
                "url": жив.get("url") or f"https://client.work-zilla.com/freelancer/{wid}" if wid else "",
                "published_url": d["published_url"] or "",
                "published_count": d["published_count"] or 0,
                "asked": d["asked"], "replied": d["replied"],
                "attempts": d["attempts"], "count": d["count"],
                "event": (событие["message"] if событие else ""),
                "event_at": (событие["created_at"] if событие else ""),
                "due_at": d["due_at"] or "",
                "updated_at": d["updated_at"] or "",
            })

    # порядок: сначала живые (in_work/queued), потом сданные, потом остальное
    порядок = {"in_work": 0, "queued": 1, "submitted": 2}
    строки.sort(key=lambda x: (порядок.get(x["exchange"], 3), x["number"]))

    счёт = {}
    for s in строки:
        счёт[s["exchange"] or ""] = счёт.get(s["exchange"] or "", 0) + 1
    return {"count": len(строки), "counters": счёт, "orders": строки,
            "cache_size": len(кэш)}


def страница() -> str:
    """Render the orders-only page from its dedicated UI module."""
    import orders_page_ui
    return orders_page_ui.page()


# ───────────────────────── реал-тайм состояние бота ─────────────────────────

def _возраст(метка: str) -> str:
    """«3 мин назад» для ISO/«YYYY-MM-DD HH:MM:SS»."""
    import datetime
    if not метка:
        return "—"
    try:
        с = метка.replace("T", " ")
        д = datetime.datetime.fromisoformat(с)
        if д.tzinfo is None:
            д = д.replace(tzinfo=datetime.datetime.now().astimezone().tzinfo)
        мин = int((datetime.datetime.now().astimezone() - д).total_seconds() // 60)
        if мин < 1:
            return "только что"
        if мин < 60:
            return f"{мин} мин назад"
        ч = мин // 60
        return f"{ч} ч назад" if ч < 24 else f"{ч // 24} д назад"
    except Exception:
        return "—"


def состояние_бота() -> dict:
    """Режим, текущее действие и заказ — для шапки портала.

    Источники: mode.json (режим/фокус), последние steps (что делает прямо
    сейчас), CDP 9222 (сколько вкладок Workzilla открыто).
    """
    import datetime
    out = {"режим": "?", "фокус": "", "описание": "", "с": "",
           "действие": "", "заказ": "", "шаг_в": "", "вкладок_wz": 0,
           "обновлено": datetime.datetime.now().strftime("%H:%M:%S")}
    try:
        mode = json.loads(Path(r"C:\Users\Administrator\browser-automation"
                               r"\reviews\data\mode.json").read_text(encoding="utf-8"))
        out.update({"режим": mode.get("режим", "?"),
                    "фокус": mode.get("фокус", "") or "",
                    "описание": mode.get("описание", "") or "",
                    "с": mode.get("с", "") or ""})
    except Exception:
        out["режим"] = "?"
    try:
        with sqlite3.connect(f"file:{REGISTRY}?mode=ro", uri=True) as con:
            con.row_factory = sqlite3.Row
            # «Что делает» — последний РЕАЛЬНЫЙ шаг (не step='status'):
            # refresh_all пишет step='status' по всем заказам подряд, и раньше
            # это перетирало действие и «прыгало» на чужой заказ (жалоба 23.10).
            r = con.execute("select target, step, ts, ok, note from steps "
                            "where step <> 'status' order by ts desc limit 1").fetchone()
            if r:
                out["действие"] = r["note"] or r["step"]
                out["действие_по"] = r["target"]
                out["шаг_в"] = _возраст(r["ts"])
                if str(r["ok"]) != "1":
                    out["действие"] = f"⚠ {r['step']}: {r['note'] or 'проблема'}"
            s = con.execute("select target, ts from steps where step='status' "
                            "order by ts desc limit 1").fetchone()
            if s:
                out["синхронизация"] = f"{s['target']} · {_возраст(s['ts'])}"
    except Exception:
        pass
    # заказ в шапке = ФОКУС режима (исполнение строго по одному заказу);
    # без фокуса — заказ последнего реального действия
    if not out.get("заказ"):
        out["заказ"] = out.get("фокус") or out.get("действие_по") or ""
    try:
        import urllib.request
        with urllib.request.urlopen("http://127.0.0.1:9222/json/list", timeout=3) as r:
            стр = json.loads(r.read().decode())
        out["вкладок_wz"] = sum(
            1 for t in стр
            if t.get("type") == "page" and "work-zilla.com" in (t.get("url") or ""))
    except Exception:
        pass
    return out


def лог_заказа(target: str) -> dict:
    """Лог степ-бай-степ: шаги конвейера + события биржи + отправки/файлы."""
    out = {"target": target, "шаги": [], "события": [], "отправки": [], "файлы": []}
    with sqlite3.connect(f"file:{REGISTRY}?mode=ro", uri=True) as con:
        con.row_factory = sqlite3.Row
        out["шаги"] = [dict(r) for r in con.execute(
            "select ts, step, ok, note from steps where target=? order by ts", (target,))]
        number = f"WO-{target}"
        out["события"] = [dict(r) for r in con.execute(
            "select created_at, state, message from flow_log where number=? "
            "order by created_at", (number,))]
        out["отправки"] = [dict(r) for r in con.execute(
            "select ts, kind, substr(payload,1,400) payload from sent_log "
            "where target=? order by ts", (target,))]
        out["файлы"] = [dict(r) for r in con.execute(
            "select ts, file, where_ from file_log where target=? order by ts",
            (target,))]
        fl = con.execute("select exchange_status, state, status_note, updated_at "
                         "from flow where number=?", (number,)).fetchone()
        out["состояние"] = dict(fl) if fl else {}
    return out


def лог_в_текст(d: dict) -> str:
    """Человекочитаемый .md — для скачивания и передачи в LLM."""
    стр = [f"# Лог заказа {d.get('target')}", ""]
    с = d.get("состояние") or {}
    if с:
        стр += [f"- биржа: {с.get('exchange_status')} | этап: {с.get('state')} "
                f"| примечание: {с.get('status_note') or '—'} "
                f"| обновлён: {с.get('updated_at')}", ""]
    стр.append("## Шаги конвейера")
    for s in d.get("шаги", []):
        метка = "✓" if str(s.get("ok")) == "1" else "✗"
        стр.append(f"- {s.get('ts')} {метка} **{s.get('step')}** "
                   f"— {s.get('note') or ''}")
    if d.get("события"):
        стр += ["", "## События биржи"]
        for s in d["события"]:
            стр.append(f"- {s.get('created_at')} [{s.get('state')}] {s.get('message')}")
    if d.get("файлы"):
        стр += ["", "## Приложенные файлы"]
        for s in d["файлы"]:
            стр.append(f"- {s.get('ts')} {s.get('file')} ({s.get('where_')})")
    if d.get("отправки"):
        стр += ["", "## Отправки"]
        for s in d["отправки"]:
            стр.append(f"- {s.get('ts')} [{s.get('kind')}] {s.get('payload')}")
    return "\n".join(стр)