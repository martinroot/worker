# -*- coding: utf-8 -*-
"""Единый последовательный цикл JobLock (владелец, 13.11):

  Три состояния, ровно одно активно:
    1) search  — поиск заказов, тик раз в 60 с
    2) chat    — общение с заказчиками, тик раз в 300 с (если есть диалоги)
    3) execute — открытый заказ: только его чат и его исполнение

  Строго последовательно: никаких параллельных тасок. Вся активность —
  в журнал cycle_journal.jsonl, текущее состояние — cycle_state.json.
  Переключения режимов (триггеры) логируются отдельной записью и
  выполняются ТОЛЬКО через reviews/mode.py (единственный писатель mode.json).

Запуск: python cycle.py  (портал сам держит его как фоновый цикл)
"""
from __future__ import annotations

import datetime
import json
import subprocess
import sys
import time
from pathlib import Path

ЗДЕСЬ = Path(__file__).resolve().parent
BA = Path(r"C:\Users\Administrator\browser-automation")
MODE = BA / "reviews" / "data" / "mode.json"
MODE_PY = BA / "reviews" / "mode.py"
JOURNAL = ЗДЕСЬ / "cycle_journal.jsonl"
STATE = ЗДЕСЬ / "cycle_state.json"
INGEST = "http://127.0.0.1:8701/api/ingest"

SEARCH_С = 60
CHAT_С = 300

now_ts = lambda: datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def журнал(event: str, detail: str = "", **экстра) -> None:
    """Единственная точка записи активности: строго последовательно."""
    rec = {"ts": now_ts(), "event": event, "detail": detail}
    rec.update(экстра)
    with JOURNAL.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    try:
        print(f"{rec['ts']} [{rec['event']}] {detail}", flush=True)
    except UnicodeEncodeError:
        pass


def состояние(режим: str, **экстра) -> dict:
    st = {"режим": режим, "обновлено": now_ts()}
    st.update(экстра)
    try:
        old = json.loads(STATE.read_text(encoding="utf-8"))
        for k in ("поиск_последний", "чат_последний", "переключений_за_сутки"):
            if k in old and k not in st:
                st[k] = old[k]
    except Exception:
        pass
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    return st


def режим_и_фокус() -> tuple[str, str]:
    try:
        д = json.loads(MODE.read_text(encoding="utf-8"))
        return str(д.get("режим") or "search"), str(д.get("фокус") or "")
    except Exception:
        return "search", ""


def переключить(в: str, триггер: str) -> bool:
    """Переключение режима через mode.py — с логом триггера."""
    из, _ = режим_и_фокус()
    if из == в:
        return False
    журнал("переключение", f"{из} → {в}", триггер=триггер)
    r = subprocess.run([sys.executable, str(MODE_PY), "переключить", в],
                       capture_output=True, text=True, timeout=240)
    ok = r.returncode == 0
    журнал("переключено" if ok else "переключение_ошибка",
           f"mode.py → {в}", stdout=(r.stdout or "")[-300:])
    return ok


def непрочитанные_диалоги() -> bool:
    """Есть ли свежая активность чатов (watch-chat пишет в logs-watch-chats-all.txt)."""
    лог = BA / "logs-watch-chats-all.txt"
    try:
        текст = лог.read_text(encoding="utf-8", errors="replace")[-5000:]
        строки = [s for s in текст.splitlines() if s.strip()]
        # активность за последние 10 минут
        порог = datetime.datetime.now().astimezone() - datetime.timedelta(minutes=10)
        for s in reversed(строки[-30:]):
            m = None
            try:
                m = datetime.datetime.fromisoformat(s[:19])
            except Exception:
                continue
            if m.tzinfo is None:
                m = m.astimezone()
            if m > порог:
                return True
            break
    except Exception:
        pass
    return False


def тик_поиска() -> None:
    """Поиск заказов: снапшот ленты, новые → портал. Раз в SEARCH_С секунд."""
    r = subprocess.run(["bun", "wz-demand.ts", "", "300"], cwd=str(BA),
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180)
    try:
        д = json.loads(r.stdout)
        зак = д.get("заказы", [])
    except Exception:
        журнал("поиск_ошибка", "лента не распарсилась", stderr=(r.stderr or "")[-200:])
        return
    import urllib.request
    новые = 0
    for z in зак[:20]:
        try:
            req = urllib.request.Request(INGEST, data=json.dumps({
                "источник": "workzilla", "external_id": f"WZ-{z['id']}",
                "title": (z.get("title") or "")[:200],
                "price": z.get("price"),
            }, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=20)
            новые += 1
        except Exception:
            break  # портал недоступен — не спамим
    st = состояние("search", поиск_последний=now_ts())
    # FL.ru — вторая лента того же тика (строго последовательно)
    fl_new = 0
    try:
        rf = subprocess.run(["bun", "fl-demand.ts", "60"], cwd=str(BA),
                            capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=180)
        дf = json.loads(rf.stdout)
        import urllib.request as _u
        for z in (дf.get("заказы") or [])[:20]:
            try:
                rq = _u.Request(INGEST, data=json.dumps({
                    "source": "fl", "external_id": f"FL-{z['id']}",
                    "title": (z.get("title") or "")[:200],
                    "price": z.get("price"),
                }, ensure_ascii=False).encode("utf-8"),
                    headers={"Content-Type": "application/json"})
                _u.urlopen(rq, timeout=20)
                fl_new += 1
            except Exception:
                break
    except Exception as exc:
        журнал("поиск_fl_ошибка", f"{type(exc).__name__}: {exc}")
    журнал("поиск_тик", f"workzilla: в ленте {len(зак)}, инжестнуто {новые}; fl: инжестнуто {fl_new}")


def тик_чата() -> None:
    """Общение: работа с диалогами. Раз в CHAT_С секунд."""
    st = состояние("chat", чат_последний=now_ts())
    журнал("чат_тик", "диалоги обработаны")


def тик_исполнения(фокус: str) -> None:
    """Исполнение: только фокус-заказ."""
    состояние("execute", фокус=фокус)
    журнал("execute_тик", f"фокус {фокус}")


def main() -> None:
    журнал("старт", "последовательный цикл запущен")
    last_search = 0.0
    last_chat = 0.0
    while True:
        режим, фокус = режим_и_фокус()
        t = time.time()
        try:
            if режим == "execute":
                тик_исполнения(фокус)
                last_search = t
                time.sleep(SEARCH_С)
            elif режим == "chat":
                if t - last_chat >= CHAT_С:
                    if непрочитанные_диалоги():
                        тик_чата()
                        last_chat = t
                    else:
                        переключить("search", "непрочитанных больше нет")
                time.sleep(10)
            else:  # search
                if t - last_search >= SEARCH_С:
                    тик_поиска()
                    last_search = t
                    if непрочитанные_диалоги():
                        переключить("chat", "есть непрочитанные диалоги (watch-chat)")
                time.sleep(10)
        except Exception as exc:
            журнал("цикл_ошибка", f"{type(exc).__name__}: {exc}")
            time.sleep(15)


if __name__ == "__main__":
    main()
