"""Фоновый сборщик живых статусов Workzilla для таблицы заказов.

Обходит активные заказы из registry.db (in_work / queued) и пишет в
wz_cache.json результат `bun task_status.ts <id> --json`.

Запуск:  python wz_pull.py [интервал_сек, по умолчанию 180]
Только чтение биржи: ничего не отправляет, откликов и сообщений не делает.
"""
from __future__ import annotations

import datetime
import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ЗДЕСЬ = Path(__file__).parent
REGISTRY = Path(r"C:\Users\Administrator\browser-automation\reviews\data\registry.db")
WZ = Path(r"C:\Users\Administrator\browser-automation")
CACHE = ЗДЕСЬ / "wz_cache.json"
ЖИВЫЕ = ("in_work", "queued")
MODE = Path(r"C:\Users\Administrator\browser-automation\reviews\data\mode.json")


def режим_и_фокус() -> tuple[str, str]:
    """(режим, фокус) из mode.json — единая линия управления режимами.

    Владелец (23.10): «в середине исполнения скрипты открывают в Chrome другие
    заказы, хотя в шапке "исполнение"» — в режиме execute опрашиваем ТОЛЬКО
    фокус-заказ, чужие вкладки не открываем.
    """
    try:
        д = json.loads(MODE.read_text(encoding="utf-8"))
        return str(д.get("режим") or ""), str(д.get("фокус") or "")
    except Exception:
        return "", ""


def режим_разрешает_опрос(режим: str, фокус: str, wid: str) -> bool:
    """Do not let the background status poller compete with the response tab."""
    if режим == "respond":
        return False
    if режим == "execute":
        return bool(фокус) and str(wid) == str(фокус)
    return режим in {"search", "chat", "submit"}


def активные() -> list[tuple[str, str]]:
    """[(number, workzilla_id)]: id берём из number, а для хеш-номеров — из target."""
    with sqlite3.connect(f"file:{REGISTRY}?mode=ro", uri=True) as con:
        rows = con.execute(
            "SELECT number, target FROM flow WHERE exchange_status IN (?,?) ORDER BY id DESC",
            ЖИВЫЕ).fetchall()
    пары = []
    for number, target in rows:
        if not number:
            continue
        хвост = number[3:] if number.startswith("WO-") else ""
        wid = хвост if хвост.isdigit() else (str(target) if target and str(target).isdigit() else "")
        if wid:
            пары.append((number, wid))
    return пары


def прочитать_кэш() -> dict:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def опросить(oid: str) -> dict:
    try:
        р = subprocess.run(["bun", "task_status.ts", oid, "--json"],
                           cwd=str(WZ), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=180)
    except subprocess.TimeoutExpired:
        return {"status": "error", "error": "timeout чтения задания"}
    текст = (р.stdout or "").strip()
    # bun может добавлять мусор — берём последнюю валидную JSON-строку
    for стр in reversed(текст.splitlines()):
        стр = стр.strip()
        if стр.startswith("{") and стр.endswith("}"):
            try:
                д = json.loads(стр)
                д["fetched_at"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
                return д
            except Exception:
                continue
    ошибка = (р.stderr or текст or "нет ответа").strip().splitlines()
    return {"status": "error", "error": (ошибка[-1] if ошибка else "пустой ответ")[:160],
            "fetched_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}



def _вернуть_фокус_порталу() -> None:
    """После опроса вернуть фокус на вкладку портала — чтобы Chrome не мигал.

    Владелец (23.10): «бот непрерывно открывает вкладки и тут же закрывает» —
    чтение заданий выносило вкладку на передний план.
    """
    import urllib.request
    try:
        with urllib.request.urlopen("http://127.0.0.1:9222/json/list", timeout=5) as r:
            стр = json.loads(r.read().decode())
        для = [t for t in стр if t.get("type") == "page"
               and "127.0.0.1:8701" in (t.get("url") or "")]
        if для:
            urllib.request.urlopen(
                f"http://127.0.0.1:9222/json/activate/{для[0]['id']}", timeout=5).read()
    except Exception:
        pass


def цикл(интервал: int) -> None:
    while True:
        режим, фокус = режим_и_фокус()
        if режим == "respond":
            печать("режим отклика Workzilla — статусные опросы на паузе")
            time.sleep(min(max(int(интервал), 1), 10))
            continue
        пары = активные()
        режим_печать = "все активные"
        if режим == "execute" and фокус:
            только = [(n, w) for n, w in пары if режим_разрешает_опрос(режим, фокус, w)]
            пары = только
            режим_печать = f"execute — только фокус {фокус}"
        elif режим == "execute":
            пары = []
            режим_печать = "execute — фокус не задан, опрос пропущен"
        кэш = прочитать_кэш()
        for number, wid in пары:
            текущий_режим, текущий_фокус = режим_и_фокус()
            if not режим_разрешает_опрос(текущий_режим, текущий_фокус, wid):
                break
            результат = опросить(wid)
            текущий_режим, текущий_фокус = режим_и_фокус()
            if not режим_разрешает_опрос(текущий_режим, текущий_фокус, wid):
                break
            кэш[wid] = результат
            CACHE.write_text(json.dumps(кэш, ensure_ascii=False, indent=1),
                             encoding="utf-8")
            _вернуть_фокус_порталу()
            time.sleep(2)
        печать(f"{datetime.datetime.now():%H:%M:%S} {режим_печать} | опрошено "
               f"{len(пары)}, в кэше {len(кэш)}")
        time.sleep(интервал)


def печать(текст: str) -> None:
    print(текст, flush=True)


if __name__ == "__main__":
    интервал = int(sys.argv[1]) if len(sys.argv) > 1 else 600
    печать(f"сборщик статусов Workzilla запущен, интервал {интервал} с")
    # первый проход сразу
    цикл(интервал)