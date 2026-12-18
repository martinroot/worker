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
import os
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
        return str(д.get("режим") or "unknown"), str(д.get("фокус") or "")
    except Exception:
        return "unknown", ""


def exchange_enabled(name: str) -> bool:
    """Use the portal exchange toggles; a missing new key defaults to enabled."""
    try:
        from settings_page import _прочитать
        return bool(_прочитать().get(name, True))
    except Exception:
        return True


def поиск_разрешён() -> bool:
    """Read the single-writer mode file before starting another collector."""
    режим, _ = режим_и_фокус()
    return режим == "search"


def переключить(в: str, триггер: str, focus: str = "") -> bool:
    """Переключение режима через mode.py — с логом триггера и фокусом заказа."""
    из, старый_фокус = режим_и_фокус()
    if из == в:
        return False
    прежде = MODE.read_text(encoding='utf-8') if MODE.exists() else None
    журнал("переключение", f"{из} → {в}", триггер=триггер, фокус=focus)
    command = [sys.executable, str(MODE_PY), "переключить", в]
    if focus:
        command.append(str(focus))
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    r = subprocess.run(command, capture_output=True, text=True, timeout=240, env=env)
    # Источник истины — ФАКТИЧЕСКИЙ режим в mode.json, а не returncode:
    # mode.py пишет режим до остановки процессов и может упасть/быть убит
    # на последующих шагах. Раньше такой transitional-сбой откатывал отклик.
    фактический, фикс_фокус = режим_и_фокус()
    if фактический != в or (focus and str(фикс_фокус) != str(focus)):
        # Гонка: mode.py мог ещё не записать файл к моменту возврата.
        for _ in range(10):
            time.sleep(0.2)
            фактический, фикс_фокус = режим_и_фокус()
            if фактический == в and (not focus or str(фикс_фокус) == str(focus)):
                break
    ok = фактический == в and (not str(focus) or str(фикс_фокус) == str(focus))
    if not ok and r.returncode != 0 and прежде is not None:
        # mode.py публикует responder ДО остановки воркеров и проверки вкладки.
        # Если он упал после этой записи, режим «respond» остаётся без вкладки
        # и без keep-tabs — для вызывающего это выглядело как успех (18:49).
        try:
            MODE.write_text(прежде, encoding='utf-8')
        except Exception:
            pass
    журнал("переключено" if ok else "переключение_ошибка",
           f"mode.py → {в}", stdout=(r.stdout or "")[-300:],
           stderr=(r.stderr or "")[-300:],
           rc=r.returncode, фактический=фактический)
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


def ingest_freelance_cards(cards, urlopen_fn=None, continue_fn=None) -> int:
    """POST normalized Freelance.ru cards to the local two-table intake."""
    import urllib.request
    if urlopen_fn is None:
        urlopen_fn=urllib.request.urlopen
    sent=0
    for card in cards or []:
        if continue_fn is not None and not continue_fn():
            break
        req=urllib.request.Request(INGEST,data=json.dumps(card,ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type":"application/json"})
        with urlopen_fn(req,timeout=20) as response:
            body=json.loads(response.read().decode("utf-8"))
            if not body.get("ok"):
                raise RuntimeError("Freelance.ru card intake returned ok=false")
        sent+=1
    return sent


def poll_freelance_ru() -> int:
    """Poll the current newest Freelance.ru page and send normalized cards."""
    if not поиск_разрешён():
        return 0
    if not exchange_enabled("freelance_ru"):
        журнал("поиск_freelance_ru", "биржа отключена настройкой")
        return 0
    try:
        import freelance_ru
        result=freelance_ru.collect_current_open(limit=25)
        if not поиск_разрешён():
            return 0
        sent=ingest_freelance_cards(result.get("orders") or [], continue_fn=поиск_разрешён)
        журнал("поиск_freelance_ru", f"лента {result.get('count', 0)}, детали {result.get('detail_fetched', 0)}, "
               f"ошибки деталей {result.get('detail_failures', 0)}, инжестнуто {sent}")
        return sent
    except Exception as exc:
        журнал("поиск_freelance_ru_ошибка", f"{type(exc).__name__}: {exc}"[:180])
        return 0


def ingest_profi_cards(cards, urlopen_fn=None, continue_fn=None) -> int:
    """POST normalized Profi.ru cards to the local two-table intake."""
    import urllib.request
    if urlopen_fn is None:
        urlopen_fn=urllib.request.urlopen
    sent=0
    for card in cards or []:
        if continue_fn is not None and not continue_fn():
            break
        req=urllib.request.Request(INGEST,data=json.dumps(card,ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type":"application/json"})
        with urlopen_fn(req,timeout=20) as response:
            body=json.loads(response.read().decode("utf-8"))
            if not body.get("ok"):
                raise RuntimeError("Profi.ru card intake returned ok=false")
        sent+=1
    return sent


def ingest_kwork_cards(cards, urlopen_fn=None, continue_fn=None) -> int:
    """POST source-qualified Kwork cards, including normalized public customer data."""
    import urllib.request
    if urlopen_fn is None:
        urlopen_fn = urllib.request.urlopen
    sent = 0
    for card in cards or []:
        if continue_fn is not None and not continue_fn():
            break
        raw_id = str(card.get("id") or card.get("external_id") or "").strip()
        numeric_id = raw_id[3:] if raw_id.upper().startswith("KW-") else raw_id
        if not numeric_id.isdigit():
            continue
        payload = {
            "source": "kwork",
            "external_id": "KW-" + numeric_id,
            "url": "https://kwork.ru/projects/" + numeric_id,
            "title": str(card.get("title") or "")[:200],
            "price": card.get("price"),
            "description": str(card.get("description") or "")[:6000],
            "attachments": card.get("attachments") or card.get("attach") or [],
        }
        profile = card.get("customer_profile")
        if isinstance(profile, dict):
            payload["customer_profile"] = profile
        req = urllib.request.Request(INGEST, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        with urlopen_fn(req, timeout=20) as response:
            body = json.loads(response.read().decode("utf-8"))
            if not body.get("ok"):
                raise RuntimeError("Kwork card intake returned ok=false")
        sent += 1
    return sent


def ingest_kwork_payload(payload, urlopen_fn=None, continue_fn=None) -> dict:
    """Normalize the parser's English output envelope before Kwork intake."""
    cards = (payload or {}).get("orders") or (payload or {}).get("заказы") or []
    cards = cards if isinstance(cards, list) else []
    profile_count = sum(1 for card in cards if isinstance(card, dict) and isinstance(card.get("customer_profile"), dict))
    sent = ingest_kwork_cards(cards[:20], urlopen_fn=urlopen_fn, continue_fn=continue_fn)
    return {"feed_count": len(cards), "profile_count": profile_count, "ingested": sent}


def ingest_insolvo_cards(cards, urlopen_fn=None, continue_fn=None) -> int:
    """POST source-qualified Insolvo cards; normalize USD quotes to RUB."""
    import urllib.request
    if urlopen_fn is None:
        urlopen_fn = urllib.request.urlopen
    sent = 0
    for card in cards or []:
        if continue_fn is not None and not continue_fn():
            break
        raw_id = str(card.get("id") or card.get("external_id") or "").strip()
        numeric_id = raw_id[3:] if raw_id.upper().startswith("IN-") else raw_id
        if not numeric_id.isdigit():
            continue
        raw_price = card.get("price")
        try:
            price_rub = round(float(raw_price) * 90, 2) if raw_price is not None else None
        except (TypeError, ValueError):
            price_rub = None
        payload = {
            "source": "insolvo", "external_id": "IN-" + numeric_id,
            "url": "https://client.insolvo.com/freelancer/" + numeric_id,
            "title": str(card.get("title") or "")[:200],
            "description": str(card.get("description") or "")[:6000],
            "price": price_rub,
            "attachments": card.get("attachments") or card.get("attach") or [],
        }
        req = urllib.request.Request(INGEST, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        with urlopen_fn(req, timeout=20) as response:
            body = json.loads(response.read().decode("utf-8"))
            if not body.get("ok"):
                raise RuntimeError("Insolvo card intake returned ok=false")
        sent += 1
    return sent


def poll_insolvo() -> int:
    """Poll the visible one-shot Insolvo connector and ingest open project cards."""
    if not поиск_разрешён():
        return 0
    if not exchange_enabled("insolvo"):
        журнал("поиск_insolvo", "биржа отключена настройкой")
        return 0
    try:
        result = subprocess.run(["bun", "insolvo-demand.ts", "60"], cwd=str(BA),
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
        if not поиск_разрешён():
            return 0
        payload = json.loads(result.stdout or "{}")
        cards = payload.get("заказы") or payload.get("orders") or []
        sent = ingest_insolvo_cards(cards[:20], continue_fn=поиск_разрешён)
        журнал("поиск_insolvo", f"видимых {payload.get('собрано', payload.get('count', len(cards)))}, инжестнуто {sent}")
        return sent
    except Exception as exc:
        журнал("поиск_insolvo_ошибка", f"{type(exc).__name__}: {exc}"[:180])
        return 0


def poll_profi_ru() -> int:
    """Read the authenticated Profi.ru tab without clicking or mutating orders."""
    if not поиск_разрешён() or not exchange_enabled("profi_ru"):
        журнал("поиск_profi_ru", "биржа отключена настройкой")
        return 0
    try:
        result=subprocess.run(["bun", "profi-demand.ts"], cwd=str(BA),
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45)
        payload=json.loads(result.stdout or "{}")
        if not поиск_разрешён():
            return 0
        if not payload.get("ok"):
            raise RuntimeError(str(payload.get("error") or "Profi parser did not return cards"))
        orders=payload.get("orders") or []
        sent=ingest_profi_cards(orders, continue_fn=поиск_разрешён)
        журнал("поиск_profi_ru", f"видимых {payload.get('count', len(orders))}, инжестнуто {sent}")
        return sent
    except Exception as exc:
        журнал("поиск_profi_ru_ошибка", f"{type(exc).__name__}: {exc}"[:180])
        return 0


def тик_поиска() -> None:
    """Поиск заказов: снапшот лент, новые → портал. Раз в SEARCH_С секунд."""
    if not поиск_разрешён():
        журнал("поиск_прерван", "режим уже не search")
        return
    fr_new = poll_freelance_ru()
    if not поиск_разрешён():
        журнал("поиск_прерван", "режим изменился после Freelance.ru")
        return
    pr_new = poll_profi_ru()
    if not поиск_разрешён():
        журнал("поиск_прерван", "режим изменился после Profi.ru")
        return
    зак = []
    новые = 0
    if exchange_enabled("workzilla"):
        try:
            r = subprocess.run(["bun", "wz-demand.ts", "", "300"], cwd=str(BA),
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=180)
            if not поиск_разрешён():
                журнал("поиск_прерван", "режим изменился во время Workzilla parser")
                return
            д = json.loads(r.stdout)
            зак = д.get("заказы", [])
        except Exception as exc:
            журнал("поиск_ошибка", f"Workzilla parser: {type(exc).__name__}: {exc}"[:180])
    else:
        журнал("поиск_workzilla_пропущен", "биржа отключена настройкой")
    import urllib.request
    if exchange_enabled("workzilla"):
        if not поиск_разрешён():
            return
        for z in зак[:20]:
            if not поиск_разрешён():
                return
            try:
                req = urllib.request.Request(INGEST, data=json.dumps({
                    "source": "workzilla", "external_id": f"WZ-{z['id']}",
                    "title": (z.get("title") or "")[:200],
                    "price": z.get("price"),
                    "description": (z.get("description") or "")[:6000],
                    "url": z.get("url") or "https://client.work-zilla.com/freelancer/%s" % z["id"],
                    "attachments": z.get("attachments") or z.get("attach") or [],
                    "customer_profile": z.get("customer_profile"),
                }, ensure_ascii=False).encode("utf-8"),
                    headers={"Content-Type": "application/json"})
                urllib.request.urlopen(req, timeout=20)
                новые += 1
            except Exception:
                break  # портал недоступен — не спамим
    if not поиск_разрешён():
        return
    st = состояние("search", поиск_последний=now_ts())
    # FL.ru — вторая лента того же тика (строго последовательно)
    fl_new = 0
    if exchange_enabled("fl") and поиск_разрешён():
        try:
            rf = subprocess.run(["bun", "fl-demand.ts", "60"], cwd=str(BA),
                                capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=180)
            if not поиск_разрешён():
                журнал("поиск_прерван", "режим изменился во время FL.ru parser")
                return
            дf = json.loads(rf.stdout)
            import urllib.request as _u
            for z in (дf.get("заказы") or [])[:20]:
                if not поиск_разрешён():
                    return
                try:
                    rq = _u.Request(INGEST, data=json.dumps({
                        "source": "fl", "external_id": f"FL-{z['id']}",
                        "title": (z.get("title") or "")[:200],
                        "price": z.get("price"),
                        "description": (z.get("description") or "")[:6000],
                        "url": z.get("url") or "https://www.fl.ru/projects/%s/" % z.get("id", ""),
                        "attachments": z.get("attachments") or z.get("attach") or [],
                        "customer_profile": z.get("customer_profile"),
                    }, ensure_ascii=False).encode("utf-8"),
                        headers={"Content-Type": "application/json"})
                    _u.urlopen(rq, timeout=20)
                    fl_new += 1
                except Exception:
                    break
        except Exception as exc:
            журнал("поиск_fl_ошибка", f"{type(exc).__name__}: {exc}")
    else:
        журнал("поиск_fl_пропущен", "биржа отключена настройкой")
    # Kwork — третья лента того же тика (строго последовательно)
    kw_new = 0
    if поиск_разрешён() and exchange_enabled("kwork"):
        try:
            rk = subprocess.run(["bun", "kwork-demand.ts", "60"], cwd=str(BA),
                                capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=180)
            if not поиск_разрешён():
                журнал("поиск_прерван", "режим изменился во время Kwork parser")
                return
            дk = json.loads(rk.stdout)
            kw_result = ingest_kwork_payload(дk, continue_fn=поиск_разрешён)
            kw_new = kw_result["ingested"]
            журнал("поиск_kwork", f"лента {kw_result['feed_count']}, профили {kw_result['profile_count']}, инжестнуто {kw_new}")
        except Exception as exc:
            журнал("поиск_kwork_ошибка", f"{type(exc).__name__}: {exc}")
    else:
        журнал("поиск_kwork_пропущен", "биржа отключена настройкой")
    ins_new = poll_insolvo()

    журнал("поиск_тик", f"freelance.ru: инжестнуто {fr_new}; profi.ru: инжестнуто {pr_new}; "
           f"workzilla: в ленте {len(зак)}, инжестнуто {новые}; fl: инжестнуто {fl_new}; "
           f"kwork: инжестнуто {kw_new if 'kw_new' in locals() else 0}; insolvo: инжестнуто {ins_new}")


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
    подряд_cdp_ошибок = 0
    тик_n = 0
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
            elif режим == "respond":
                состояние("respond", фокус=фокус)
                журнал("response_mode_idle", "поиск и парсинг остановлены", фокус=фокус)
                time.sleep(10)
            elif режим == "search":
                if t - last_search >= SEARCH_С:
                    тик_поиска()
                    last_search = t
                    if режим_и_фокус()[0] == "search" and непрочитанные_диалоги():
                        переключить("chat", "есть непрочитанные диалоги (watch-chat)")
                time.sleep(10)
            else:
                состояние("unknown", фокус=фокус)
                журнал("неизвестный_режим_пауза", "режим не распознан; поиск не запускается", mode=режим)
                time.sleep(10)
        except Exception as exc:
            подряд_cdp_ошибок += 1
            if подряд_cdp_ошибок >= 3:
                журнал("cdp_вниз_пауза",
                       f"{подряд_cdp_ошибок} ошибок подряд — пауза 2 мин (не спамим вкладками)",
                       detail=f"{type(exc).__name__}: {exc}"[:120])
                time.sleep(120)
            else:
                журнал("цикл_ошибка", f"{type(exc).__name__}: {exc}")
                time.sleep(15)
        else:
            подряд_cdp_ошибок = 0
            тик_n += 1
            if тик_n % 5 == 0:
                try:
                    import tabs_http
                    лишние = tabs_http.убрать_лишние()
                    if лишние:
                        журнал("учёт_вкладок", f"закрыто лишних: {len(лишние)}",
                               вкладки=лишние[:5])
                except Exception as exc:
                    журнал("учёт_вкладок_ошибка", f"{type(exc).__name__}: {exc}"[:120])


if __name__ == "__main__":
    main()
