"""Актуализация статусов по всем живым заказам — с чтением биржи.

Владелец (23.10): «в таблице статусы не одинаковые», «делай актуализацию».
Фоновый сборщик опрашивает раз в 3 минуты и только активные; а после
действий бота (сдача/ответ) registry и кэш портала могли разойтись.

Скрипт для каждого живого заказа читает реальный этап на Workzilla
(task_status --json) и сразу пишет его в registry + wz_cache.

Запуск: python refresh_all.py [--только-живые]
"""
from __future__ import annotations

import datetime
import json
import subprocess
import sys
from pathlib import Path

WZ = Path(r"C:\Users\Administrator\browser-automation")
КЭШ = Path(r"C:\sites\joblock\portal\wz_cache.json")
sys.path.insert(0, str(Path(__file__).parent))
import refresh_status  # noqa: E402

ЖИВЫЕ = ("in_work", "queued", "submitted")


def активные() -> list[str]:
    import sqlite3  # noqa: F811
    кон = sqlite3.connect(
        f"file:{WZ / 'reviews' / 'data' / 'registry.db'}?mode=ro", uri=True)
    try:
        rows = кон.execute(
            "select number, exchange_status from flow where exchange_status in (?,?,?) "
            "order by id desc", ЖИВЫЕ).fetchall()
    finally:
        кон.close()
    out = []
    for number, статус in rows:
        if not number or not number.startswith("WO-"):
            continue
        хвост = number[3:]
        if хвост.isdigit():
            out.append(хвост)
        else:
            wid = target_of(number)
            if wid:
                out.append(wid)
    return out


def target_of(number: str) -> str:
    """Хеш-номера (WO-d7f30219): настоящий id биржи лежит в flow.target."""
    import sqlite3
    кон = sqlite3.connect(
        f"file:{WZ / 'reviews' / 'data' / 'registry.db'}?mode=ro", uri=True)
    try:
        р = кон.execute("select target from flow where number=?", (number,)).fetchone()
    finally:
        кон.close()
    return р[0] if р and str(р[0]).isdigit() else ""


def прочитать_биржу(target: str) -> dict | None:
    try:
        р = subprocess.run(["bun", "task_status.ts", target, "--json"],
                           cwd=str(WZ), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=180)
    except Exception:
        return None
    for стр in reversed((р.stdout or "").strip().splitlines()):
        стр = стр.strip()
        if стр.startswith("{") and стр.endswith("}"):
            try:
                д = json.loads(стр)
                if д.get("status") not in (None, "unknown", "error"):
                    return д
            except Exception:
                continue
    return None


def этап_из_данных(д: dict) -> str:
    этапы = д.get("этапы") or []
    if этапы:
        return этапы[-1]
    t = (д.get("тз") or "")
    for ключ, подпись in (("Ожидает проверки", "Ожидает проверки"),
                          ("В очереди", "В очереди"),
                          ("В работе", "В работе")):
        if ключ in t:
            return подпись
    return ""


def главная() -> dict:
    отчёт = []
    for target in активные():
        д = прочитать_биржу(target)
        if not д:
            отчёт.append({"target": target, "ok": False, "error": "биржа не ответила"})
            continue
        этап = этап_из_данных(д)
        if not этап:
            отчёт.append({"target": target, "ok": False, "error": "этап не прочитан"})
            continue
        # статус биржи (in_work/…) берём из данных страницы
        статус_стр = (д.get("status") or "").lower()
        р = refresh_status.главная(target, этап,
                                   f"актуализация {datetime.datetime.now():%H:%M}")
        # messages/title — сразу в кэш таблицы
        try:
            кэш = json.loads(КЭШ.read_text(encoding="utf-8"))
            старое = кэш.get(target) or {}
            старое.update({"title": д.get("title") or старое.get("title", ""),
                           "messages": д.get("messages"),
                           "этапы": д.get("этапы") or [этап],
                           "кнопки": д.get("кнопки") or [],
                           "status": статус_стр or "in_work",
                           "url": д.get("url") or старое.get("url", ""),
                           "fetched_at": datetime.datetime.now().astimezone()
                                            .isoformat(timespec="seconds")})
            кэш[target] = старое
            КЭШ.write_text(json.dumps(кэш, ensure_ascii=False, indent=1),
                           encoding="utf-8")
        except Exception as e:
            р = {"ok": False, "error": f"кэш: {e}"}
        отчёт.append({"target": target, "ok": bool(р.get("ok")),
                      "этап": этап, "статус": р.get("exchange_status"),
                      "чат": д.get("messages")})
    return {"обновлено": sum(1 for о in отчёт if о.get("ok")),
            "всего": len(отчёт), "детали": отчёт}


if __name__ == "__main__":
    print(json.dumps(главная(), ensure_ascii=False, indent=1))