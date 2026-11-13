"""Мгновенная фиксация статуса заказа после действия бота.

Владелец (23.10): «в базе статусы почему-то не обновляются сразу» —
причина: биржу опрашивает фоновый сборщик раз в 3 минуты, а портальные
шаги пишутся только конвейером. Этот хелпер пишет факт СРАЗУ:
и в registry (flow), и в wz_cache.json (шаги биржи для таблицы портала).

Вызов:  python refresh_status.py <target> <этап> [примечание]
  пример: python refresh_status.py 22404400 "Ожидает проверки" "сдано"
Статус биржи (in_work/submitted/...) выводится из этапа автоматически.
"""
from __future__ import annotations

import datetime
import json
import sqlite3
import sys
from pathlib import Path

REG = Path(r"C:\Users\Administrator\browser-automation\reviews\data\registry.db")
КЭШ = Path(r"C:\sites\joblock\portal\wz_cache.json")

# этап биржи → (exchange_status, внутренний state)
ЭТАПЫ = {
    "в очереди": ("queued", "assigned"),
    "в работе": ("in_work", "executing"),
    "на проверке": ("submitted", "submitted"),
    "ожидает проверки": ("submitted", "submitted"),
    "отклонено": ("in_work", "failed"),
    "арбитраж": ("in_work", "failed"),
    "завершено": ("submitted", "closed"),
    "принято": ("submitted", "closed"),
    "отменено": ("removed", "closed"),
}


def главная(target: str, этап: str, примечание: str = "") -> dict:
    ключ = этап.strip().lower()
    exch, state = ЭТАПЫ.get(ключ, ("in_work", "submitted"))
    сейчас = datetime.datetime.now().astimezone().isoformat(timespec="seconds")

    con = sqlite3.connect(str(REG), timeout=20)
    con.execute("pragma busy_timeout=15000")
    try:
        # number может быть хешем (WO-d7f30219) — ищем и по колонке target
        строка = con.execute(
            "select number from flow where number=? or target=?",
            (f"WO-{target}", str(target))).fetchone()
        if not строка:
            return {"ok": False, "error": f"нет записи WO-{target} в registry"}
        число = строка[0]
        con.execute(
            "update flow set exchange_status=?, state=?, status_note=?, "
            "exchange_checked_at=?, updated_at=? where number=?",
            (exch, state, примечание or этап, сейчас, сейчас, число))
        con.execute(
            "insert or replace into steps(target,step,ts,ok,note) values(?,?,?,?,?)",
            (target, "status", сейчас, "1",
             f"статус сразу: биржа={exch}, этап={этап}"
             + (f" — {примечание}" if примечание else "")))
        con.commit()
    finally:
        con.close()

    # кэш портала (таблица читает его каждые 30 с)
    кэш = {}
    try:
        кэш = json.loads(КЭШ.read_text(encoding="utf-8"))
    except Exception:
        кэш = {}
    старое = кэш.get(target) or {}
    кэш[target] = {
        "id": target,
        "title": старое.get("title", ""),
        "messages": старое.get("messages"),
        "этапы": [этап],
        "кнопки": старое.get("кнопки", []),
        "status": "in_work",
        "url": старое.get("url", ""),
        "fetched_at": сейчас,
    }
    try:
        КЭШ.write_text(json.dumps(кэш, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:
        return {"ok": False, "error": f"кэш не обновлён: {e}"}
    return {"ok": True, "target": target, "exchange_status": exch,
            "state": state, "этап": этап, "ts": сейчас}


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    т = главная(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "")
    print(json.dumps(т, ensure_ascii=False))