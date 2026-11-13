"""Реалтайм-лог: ЦЕНТРАЛИЗОВАННЫЙ вид работы контура для /log.

Ответ оператору «что происходит» читается как ТАБЛИЦА ПАЙПЛАЙНА:
  время | ID заказа | статус заказа | шаг (инструмент) | skill/hermes | событие

Плюс шапка-схема: режим → очередь заказов (с HOLD-датами) → шаги центра
(интервалы, ok/fail) → стабильность. Один взгляд — алгоритм понятен.

Источники (только чтение):
  flow (registry.db)        — заказы: state, exchange, HOLD
  runner_heartbeat.json     — пульс центра
  runner.log                — шаги «ШАГ имя: ok (N с)»
  cron output/runner-*.txt  — события шагов (выводы)
  telemetry.jsonl (runtime) — события skill-шага order_management
  mode.json                 — режим/фокус
"""
from __future__ import annotations

import datetime
import glob
import json
import os
import re
import sqlite3
from pathlib import Path

СКРИПТЫ = Path(os.path.expandvars(r"%LOCALAPPDATA%\hermes\scripts"))
CRON_OUT = Path(os.path.expandvars(r"%LOCALAPPDATA%\hermes\cron\output"))
HEARTBEAT = СКРИПТЫ / "runner_heartbeat.json"
_ПРЕДЫДУЩАЯ_ФАЗА = {"ключ": "", "подпись": ""}   # история смен фаз
RUNNER_LOG = СКРИПТЫ / "runner.log"
LIVE_JOURNAL = СКРИПТЫ / "runner-live.log"   # живой поток фаз шагов
REGISTRY = Path(r"C:\Users\Administrator\browser-automation\reviews\data\registry.db")
MODE = Path(r"C:\Users\Administrator\browser-automation\reviews\data\mode.json")
ТЕЛЕМЕТРИЯ = Path(
    r"C:\Users\Administrator\joblock-runtime-1.0.0\joblock-runtime-1.0"
    r"\order_management\state\telemetry.jsonl")

ШАГИ = [
    ("конвейер", "5f7668bb4951", 5, "заказы: очередь → статус → ТЗ → работа → сдача"),
    ("ответы", "455459c36220", 300, "переписка: реакция на заказчиков"),
    ("watchdog", "488d724c87ff", 600, "самодиагностика контура"),
    ("сроки", "c9aa8f9647b6", 900, "дедлайны заказов"),
    ("уборка", "49e840670510", 300, "вкладки Chrome"),
    ("алерт", "de92d2b5cfc4", 300, "непрочитанные ответы клиентов"),
    ("статус", "94b33041d7f5", 600, "статус-лог в личку владельца"),
]

РЕ_ШАГ = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})(?: \[[^\]]*\])* ШАГ (\S+): (.+)$")
РЕ_СТАРТ = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) старт контура \(pid (\d+)\)")
РЕ_RUN_TIME = re.compile(r"\*\*Run Time:\*\* ([\d\- :]+)")
РЕ_ЗАКАЗ = re.compile(r"\b(22\d{6})\b")

def _когда(стр: str) -> str:
    """Все события -> единый формат YYYY-MM-DD HH:MM:SS: лексикографический
    порядок равен хронологическому, новые всегда вверху."""
    стр = (стр or "").strip()
    if not стр:
        return ""
    стр = стр.replace("T", " ")
    стр = re.split(r"[+Z]", стр)[0].strip()
    if len(стр) >= 19 and стр[4] == "-" and стр[10] == " ":
        return стр[:19]
    if len(стр) == 16 and стр[4] == "-" and стр[10] == " ":
        return стр + ":00"
    if re.match(r"^\d{2}:\d{2}:\d{2}$", стр):
        return datetime.datetime.now().strftime("%Y-%m-%d ") + стр
    return стр


РЕ_СТАТУС_СТРОКИ = re.compile(
    r"удалён|удален|removed|снят|упал|код [1-9]|превышено|Traceback|stderr|"
    r"не прочитан|ошибк", re.I)


def _время(стр: str):
    try:
        return datetime.datetime.strptime(стр, "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def _прочитать(путь: Path, строк: int = 400) -> list[str]:
    try:
        return путь.read_text(encoding="utf-8", errors="replace").splitlines()[-строк:]
    except Exception:
        return []


def _heartbeat() -> dict:
    try:
        с = json.loads(HEARTBEAT.read_text(encoding="utf-8"))
    except Exception:
        return {}
    возраст = None
    if с.get("обновлён"):
        try:
            возраст = int((datetime.datetime.now()
                           - datetime.datetime.fromisoformat(с["обновлён"])).total_seconds())
        except Exception:
            pass
    с["heartbeat_сек"] = возраст
    # жив = пульс свежий (2-секундный поток); 450 с = поток/процесс мёртв
    с["жив"] = возраст is not None and возраст < 60
    return с


def _карта_заказов() -> dict:
    """target -> {state, exchange, note, hold, в_работе} — колонка «статус»."""
    карта = {}
    try:
        con = sqlite3.connect("file:" + str(REGISTRY) + "?mode=ro", uri=True, timeout=5)
        con.row_factory = sqlite3.Row
        for r in con.execute(
            "SELECT target, state, exchange_status, status_note, next_check_at "
            "FROM flow WHERE target GLOB '22*' ORDER BY updated_at DESC LIMIT 400"):
            t = str(r["target"])
            if t in карта:
                continue
            карта[t] = {
                "state": r["state"] or "",
                "exchange": r["exchange_status"] or "",
                "note": (r["status_note"] or "")[:160],
                "hold": (r["next_check_at"] or ""),
                "в_работе": (r["state"] in ("assigned", "working", "executing")),
            }
        con.close()
    except Exception:
        pass
    return карта


def _очередь(карта: dict) -> list[dict]:
    """Пайплайн очереди: что исполняется / что в HOLD."""
    out = []
    for t, д in карта.items():
        if д["в_работе"] or д["hold"]:
            if д["hold"] and д["в_работе"]:
                подпись = "в работе · HOLD→" + (д["hold"][11:16] or "—")
            elif д["hold"]:
                подпись = "HOLD до " + (д["hold"][11:16] or "—")
            else:
                подпись = "в работе"
            out.append({"заказ": t, "подпись": подпись,
                        "exchange": д["exchange"], "note": д["note"]})
    return out[:8]


def _шаги_журнала(lines: list[str]) -> dict:
    час_назад = datetime.datetime.now() - datetime.timedelta(hours=1)
    состояние, всего, ok_, fail, ошибка, старты = {}, 0, 0, 0, None, []
    for л in lines:
        мс = РЕ_ШАГ.match(л)
        if not мс:
            мс_с = РЕ_СТАРТ.match(л)
            if мс_с:
                старты.append((мс_с.group(1), мс_с.group(2)))
            continue
        t = _время(мс.group(1))
        имя, деталь = мс.group(2), мс.group(3)
        if "ПАУЗА" in деталь:
            # Пауза — НЕ сбой (25.10: 1400 строк «ШАГ -: ПАУЗА» читались как
            # 300 fail/час → ложная «СБОИ» в шапке /log). Не учитываем ни в
            # ok, ни в fail, «последняя ошибка» по ним не обновляется.
            состояние[имя] = {"время": мс.group(1), "деталь": деталь,
                              "ok": False, "пауза": True}
            continue
        if t and t >= час_назад:
            всего += 1
            if деталь.startswith("ok"):
                ok_ += 1
            else:
                fail += 1
                ошибка = {"время": мс.group(1), "шаг": имя, "деталь": деталь}
        состояние[имя] = {"время": мс.group(1), "деталь": деталь,
                          "ok": деталь.startswith("ok")}
    return {"состояние": состояние,
            "за_час": {"всего": всего, "ok": ok_, "fail": fail},
            "последняя_ошибка": ошибка, "старты": старты[-3:]}


def _статус_подпись(d: dict) -> str:
    if d.get("hold"):
        return "HOLD→" + (d["hold"][11:16] or "—")
    ст = d.get("state", "")
    подпись = {"assigned": "в работе", "working": "в работе",
               "executing": "исполняется", "submitted": "сдан",
               "closed": "закрыт", "bid": "отклик", "new": "новый",
               }.get(ст, ст or "—")
    ex = d.get("exchange", "")
    if ex == "removed":
        подпись += " · биржа: удалён"
    elif ex == "submitted":
        подпись += " · биржа: сдан"
    elif ex == "in_work":
        подпись += " · биржа: в работе"
    return подпись


def _кат_инструмента(источник: str, событие: str) -> str:
    """Колонка skill/hermes: чем именно сделан шаг."""
    if источник == "order_management":
        return "skill: order_management (hermes)"
    низ = событие.lower()
    if "approve" in низ or "ждёт твоего «ок»" in низ or "согласован" in низ:
        return "skill: согласование (approve)"
    if "агент" in низ or "hermes" in низ:
        return "hermes"
    if "тз" in низ or "публику" in низ or "отзыв" in низ:
        return "skill: публикация"
    if "статус" in низ or "задани" in низ or "бирж" in низ:
        return "skill: статус биржи"
    if "очеред" in низ or "hold" in низ:
        return "skill: очередь"
    return "—"




def _события_центра(карта: dict) -> list[dict]:
    try:
        режим = json.loads(MODE.read_text(encoding="utf-8"))
    except Exception:
        режим = {}
    """Каждая строка runner.log = событие активности центра (ходы идут
    нон-стоп — поток должен показывать их все, а не только последний)."""
    out = []
    в_hold = [t for t, д in карта.items() if д.get("hold")]
    в_работе = [t for t, д in карта.items() if д.get("в_работе") and not д.get("hold")]
    for л in _прочитать(RUNNER_LOG, 120)[::-1]:
        м = РЕ_ШАГ.match(л)
        if м:
            # ТИКИ НЕ СОБЫТИЯ: «ok (0 с)» каждые секунды — мусор по таймеру.
            # В ленту идут только ошибки шагов, смены статусов и работа.
            if м.group(3).startswith("ok"):
                continue
            if "ПАУЗА" in м.group(3):
                # Пауза — не сбой (25.10): минутная строка «ШАГ -: ПАУЗА»
                # краснела в ленте как «СБОЙ шага», пугая без реальной ошибки.
                out.append({"время": _когда(м.group(1)), "заказ": "",
                            "статус_заказа": "", "режим": режим.get("режим", ""),
                            "шаг": м.group(2), "инструмент": "центр: " + м.group(2),
                            "событие": "⏸ " + м.group(3),
                            "статус": "pause"})
                continue
            out.append({"время": _когда(м.group(1)), "заказ": "",
                        "статус_заказа": "", "режим": режим.get("режим", ""), "шаг": м.group(2),
                        "инструмент": "центр: " + м.group(2),
                        "событие": "СБОЙ шага: " + м.group(3),
                        "статус": "error"})
        elif л.startswith("2") and "старт контура" in л:
            out.append({"время": _когда(л[:19]), "заказ": "", "статус_заказа": "",
                        "шаг": "центр", "инструмент": "центр",
                        "событие": "старт процесса: " + л[20:],
                        "статус": "ok"})
    return out


def _события_реестра() -> list[dict]:
    """Шаги заказов (steps) и смены статусов (flow_log) из registry.db —
    главный поток ивентов по заказам: фарм, публикация, сдача, статусы."""
    out = []

    def _свежее(стр, окно=12 * 3600):
        """Лог = свежая последовательность: событие старше 12 ч не попадает
        (иначе mass-note от 20.10 идёт вперемешку с сегодняшними = каша)."""
        try:
            t = datetime.datetime.strptime(str(стр)[:19].replace("T", " "),
                                           "%Y-%m-%d %H:%M:%S")
            return (datetime.datetime.now() - t).total_seconds() <= окно
        except Exception:
            return True

    try:
        con = sqlite3.connect("file:" + str(REGISTRY) + "?mode=ro", uri=True, timeout=5)
        con.row_factory = sqlite3.Row
        шаги = [r for r in con.execute(
            "SELECT target, step, ts, ok, note FROM steps "
            "ORDER BY ts DESC LIMIT 60")]
        for r in шаги:
            заказ = re.sub(r"^WO-", "", str(r["target"] or ""))
            заказ = заказ if заказ.isdigit() else str(r["target"] or "")
            тс = str(r["ts"] or "")
            когда = (тс if len(тс) >= 19 else
                     datetime.datetime.fromtimestamp(
                         float(тс)).strftime("%Y-%m-%d %H:%M:%S")
                     if тс.replace(".", "").isdigit() else тс)
            if not _свежее(когда):
                continue   # старше 12 ч — в лог не идёт
            out.append({"время": _когда(когда), "заказ": заказ,
                        "статус_заказа": "", "шаг": str(r["step"] or "шаг"),
                        "инструмент": "skill: шаг заказа",
                        "событие": (str(r["note"] or "")[:200]
                                    or "шаг «%s» выполнен" % r["step"]),
                        "статус": "ok" if r["ok"] else "error"})
        логи = [r for r in con.execute(
            "SELECT number, state, message, created_at FROM flow_log "
            "ORDER BY id DESC LIMIT 40")]
        for r in логи:
            заказ = re.sub(r"^WO-", "", str(r["number"] or ""))
            if not _свежее(str(r["created_at"] or "")):
                continue
            out.append({"время": _когда(str(r["created_at"] or "")), "заказ": заказ,
                        "статус_заказа": str(r["state"] or ""), "шаг": "статус",
                        "инструмент": "skill: статус заказа",
                        "событие": str(r["message"] or "")[:220],
                        "статус": "ok"})
        con.close()
    except Exception:
        pass
    return out




def _живой_поток(текущий_режим: str) -> list[dict]:
    """Строки runner-live.log: фазы шагов В МОМЕНТ выполнения (конвейер
    шлёт отклики десятки минут — эти события приходят сразу, не дожидаясь
    конца хода). Формат строки: время | режим=X | шаг=Y | текст."""
    out = []
    for л in _прочитать(LIVE_JOURNAL, 200)[::-1]:
        if "|" not in л:
            continue
        части = [п.strip() for п in л.split("|")]
        if len(части) < 4 or not части[0][:4].isdigit():
            continue
        режим = (части[1].replace("режим=", "") if части[1].startswith("режим=")
                 else текущий_режим)
        шаг = части[2].replace("шаг=", "") if части[2].startswith("шаг=") else ""
        текст = "|".join(части[3:])[:300]
        статус = "error" if РЕ_СТАТУС_СТРОКИ.search(текст) else "ok"
        out.append({"время": _когда(части[0]), "заказ": "",
                    "статус_заказа": "", "режим": режим, "шаг": шаг,
                    "инструмент": "фаза: " + шаг,
                    "событие": текст, "статус": статус})
    return out



def собрать() -> dict:
    hb = _heartbeat()
    журнал = _прочитать(RUNNER_LOG, 300)
    стат = _шаги_журнала(журнал)
    карта = _карта_заказов()

    режим = {}
    try:
        режим = json.loads(MODE.read_text(encoding="utf-8"))
    except Exception:
        pass

    таблица_шагов = []
    for имя, _, интервал, назн in ШАГИ:
        с = стат["состояние"].get(имя, {})
        таблица_шагов.append({
            "имя": имя, "интервал": интервал, "назначение": назн,
            "последний": с.get("время", "—"),
            "код": ("ok" if с.get("ok") else с.get("деталь", "—")),
            "ok": bool(с.get("ok"))})

    лента = []
    for имя, job_id, _, _ in ШАГИ:
        файлы = sorted(glob.glob(str(CRON_OUT / job_id / "runner-*.txt")),
                       key=os.path.getmtime)
        if not файлы:
            continue
        путь = Path(файлы[-1])
        try:
            текст = путь.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        rt = РЕ_RUN_TIME.search(текст)
        время_файла = (rt.group(1).strip() if rt
                       else datetime.datetime.fromtimestamp(
                           os.path.getmtime(путь)).strftime("%Y-%m-%d %H:%M:%S"))
        # ЛОГ = свежая последовательность: вывод шага старше 12 ч (файлы
        # выключенных cron) в ленту не попадает — иначе события 20.10
        # вперемешку с сегодняшними и одинаковые note по 31 разу = каша
        try:
            _т = datetime.datetime.strptime(
                время_файла[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S")
            if (datetime.datetime.now() - _т).total_seconds() > 12 * 3600:
                continue
        except Exception:
            pass
        тело = текст.split("---", 2)[-1].strip()
        строки_событий = [л.strip() for л in тело.splitlines()
                          if л.strip() and not л.strip().startswith("[stderr]")]
        if "[stderr]" in текст:
            for л in текст.split("[stderr]", 1)[1].splitlines():
                if л.strip():
                    строки_событий.append("stderr: " + л.strip())
        for событ in строки_событий:
            if (событ.startswith("══") or событ.startswith("— очередь")
                    or событ.startswith("— заказы") or событ.startswith("— отклики")
                    or событ in ("очередь пуста", "— отклики —")):
                continue  # служебные заголовки хода — не события
            м = РЕ_ЗАКАЗ.search(событ)
            заказ = м.group(1) if м else ""
            if заказ and заказ not in карта:
                карта[заказ] = {"state": "?", "exchange": "?", "note": "",
                                "hold": "", "в_работе": False}
            статус_стр = "error" if РЕ_СТАТУС_СТРОКИ.search(событ) else "ok"
            лента.append({
                "время": _когда(время_файла), "заказ": заказ,
                "статус_заказа": (_статус_подпись(карта[заказ])
                                  if заказ and заказ in карта else ""),
                "режим": режим.get("режим", ""), "шаг": имя, "инструмент": _кат_инструмента(имя, событ),
                "событие": событ[:320], "статус": статус_стр})

    for стр in _прочитать(ТЕЛЕМЕТРИЯ, 40):
        try:
            d = json.loads(стр)
        except Exception:
            continue
        t = d.get("t")
        when = (datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")
                if isinstance(t, (int, float)) else str(t))
        ключ = str(d.get("к", ""))
        м = РЕ_ЗАКАЗ.search(ключ)
        лента.append({"время": _когда(when), "заказ": м.group(1) if м else "",
                      "статус_заказа": "", "режим": режим.get("режим", ""), "шаг": "order_management",
                      "инструмент": "skill: order_management (hermes)",
                      "событие": "событие шага: " + ключ, "статус": "ok"})

    # НЕПРЕРЫВНЫЙ ПОТОК: ходы центра (runner.log, конвейер каждые 5 с) +
    # шаги заказов и смены статусов из реестра + телеметрия skill-шага.
    лента += _события_центра(карта)
    лента += _события_реестра()
    # ИСТОРИЯ СМЕН ФАЗ (владелец: «каждая смена — новая строка в истории,
    # не обновлять верхнюю»): ловим переход старая → новая и пишем ОДНУ
    # строку-событие со временем смены. Повторная смена = новая строка.
    фаза_текст = hb.get("сейчас_фаза") or ""
    фаза_когда = hb.get("фаза_с") or ""
    if фаза_текст and фаза_когда:
        ключ_смены = (фаза_когда + "|" + фаза_текст[:90])
        if ключ_смены != _ПРЕДЫДУЩАЯ_ФАЗА["ключ"]:
            старая = _ПРЕДЫДУЩАЯ_ФАЗА["подпись"]
            _ПРЕДЫДУЩАЯ_ФАЗА["ключ"] = ключ_смены
            _ПРЕДЫДУЩАЯ_ФАЗА["подпись"] = фаза_текст[:200]
            время_события = _когда(
                datetime.datetime.now().strftime("%Y-%m-%d ") + фаза_когда
                if len(фаза_когда) == 8 else фаза_когда)
            base = {"заказ": "", "статус_заказа": "",
                    "режим": режим.get("режим", ""),
                    "шаг": hb.get("сейчас_делает", ""),
                    "статус": "error" if РЕ_СТАТУС_СТРОКИ.search(фаза_текст) else "ok"}
            if старая:
                лента.append(dict(base, время=время_события, инструмент="смена фазы",
                                  событие="🔄 СМЕНА ФАЗЫ: " + старая[:120]
                                          + " → " + фаза_текст[:140]))
            лента.append(dict(base, время=время_события, инструмент="фаза шага",
                              событие="⚙ В РАБОТЕ: " + фаза_текст[:280]))

    # дедуп идентичных строк: (режим, заказ, шаг, событие) — остаётся первая
    # фиксация (событие уже случалось), лента потом сортируется desc
    _видели = set()
    for e in sorted(лента, key=lambda x: x.get("время", "")):
        ключ = (e.get("режим", ""), e.get("заказ", ""), e.get("шаг", ""),
                (e.get("событие") or "")[:200])
        if ключ in _видели:
            e["__дубль"] = True
        else:
            _видели.add(ключ)
    лента = [e for e in лента if not e.get("__дубль")]

    _режим_сейчас = режим.get("режим", "")
    _РЕ_РЕЖИМ = re.compile(r"режим\s+(search|chat|execute|submit)")
    for e in лента:
        # режим из самой строки события, если там записан (историческая
        # точность: статус 15:14 писал «режим chat» — колонка не врёт),
        # иначе — текущий режим mode.json
        м = _РЕ_РЕЖИМ.search(e.get("событие") or "")
        if м:
            e["режим"] = м.group(1)
        elif not e.get("режим"):
            e["режим"] = ""   # режим неизвестен -> колонка «—», история не врёт
    лента.sort(key=lambda e: e.get("время", ""), reverse=True)

    fail = стат["за_час"]["fail"]
    стабильность = ("стабильно" if fail == 0
                    else "деградация" if fail <= 2 else "СБОИ")

    # ГЛОБАЛЬНАЯ ФАЗА (4 фазы владельца): 1 поиск → 2 общение →
    # 3 исполнение → 4 сдача. Текущая — из mode.json, время в фазе,
    # ожидания — из HOLD-заказов и причин ожидания.
    ИМЕНА_ФАЗ = [
        ("search", "1 · ПОИСК ЗАКАЗА"),
        ("chat", "2 · ОБЩЕНИЕ"),
        ("execute", "3 · ВЫПОЛНЕНИЕ"),
        ("submit", "4 · СДАЧА"),
    ]
    текущ_режим = режим.get("режим", "search")
    время_с_режима = режим.get("с", "")
    в_фазе_с = None
    if время_с_режима:
        try:
            t = datetime.datetime.fromisoformat(время_с_режима)
            в_фазе_с = int((datetime.datetime.now() - t).total_seconds())
        except Exception:
            в_фазе_с = None
    ожидания = []
    for t, д in карта.items():
        if д.get("hold"):
            ожидания.append("%s: %s до %s" % (
                t, (д.get("note") or "hold")[:70], (д.get("hold") or "")[11:16]))
    инструмент = ""
    if hb.get("сейчас_делает"):
        инструмент = "%s с %s" % (hb["сейчас_делает"], hb.get("сейчас_с", ""))
        if hb.get("сейчас_фаза"):
            инструмент += " · " + hb["сейчас_фаза"][:160]
    фаза_объект = {
        "текущий_режим": текущ_режим,
        "все": [{"режим": r, "подпись": n} for r, n in ИМЕНА_ФАЗ],
        "номер": ( [r for r, _ in ИМЕНА_ФАЗ].index(текущ_режим) + 1
                  if текущ_режим in [r for r, _ in ИМЕНА_ФАЗ] else 0),
        "в_фазе_с": в_фазе_с,
        "с_режима": время_с_режима,
        "ожидания": ожидания[:4],
        "инструмент": инструмент,
    }

    return {
        "обновлено": datetime.datetime.now().strftime("%H:%M:%S"),
        "глобальный": {
            "центр_жив": hb.get("жив", False),
            "heartbeat_сек": hb.get("heartbeat_сек"),
            "сейчас_делает": hb.get("сейчас_делает", ""),
            "сейчас_с": hb.get("сейчас_с", ""),
            "сейчас_фаза": hb.get("сейчас_фаза", ""),
            "фаза_с": hb.get("фаза_с", ""),
            "pid": hb.get("процесс"),
            "стабильность": стабильность,
            "за_час": стат["за_час"],
            "последняя_ошибка": стат["последняя_ошибка"],
            "режим": режим.get("режим", "?"),
            "фокус": режим.get("фокус", ""),
            "описание_режима": режим.get("описание", ""),
            "очередь": _очередь(карта),
            "шаги": таблица_шагов,
            "фаза": фаза_объект,
        },
        "лента": лента[:300],
    }


# ── страница ───────────────────────────────────────────────────────────
СТИЛЬ = """
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#0d1117;color:#c9d1d9;font:13px/1.45 'Segoe UI',system-ui,monospace}
header{position:sticky;top:0;background:#161b22;border-bottom:1px solid #30363d;padding:10px 16px;z-index:5}
.row{display:flex;gap:14px;align-items:center;flex-wrap:wrap}
.dot{width:10px;height:10px;border-radius:50%;display:inline-block;margin-right:6px}
.ok{background:#3fb950}.bad{background:#f85149}
h1{font-size:15px;margin:0;font-weight:600}
.k{color:#8b949e}
.badge{border:1px solid #30363d;border-radius:6px;padding:2px 8px;background:#0d1117}
#phases{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}
.phase{border:1px solid #30363d;border-radius:8px;padding:6px 12px;background:#0d1117;color:#8b949e;min-width:170px;font-weight:600}
.phase .sub{font-weight:400;font-size:11px;color:#8b949e}
.phase.on{border-color:#3fb950;color:#3fb950;background:#23863622;box-shadow:0 0 0 1px #3fb95055}
.phase.on .sub{color:#3fb950cc}
.waitline{margin-top:6px;color:#d29922;font-size:12px}
.waitline .tool{color:#58a6ff}
#steps{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}
.mllbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:8px}
.btn{background:#21262d;border:1px solid #30363d;color:#c9d1d9;border-radius:6px;
  padding:5px 12px;cursor:pointer;font-size:13px;text-decoration:none;display:inline-block}
.btn:hover{border-color:#58a6ff;color:#58a6ff}
.btn:disabled{opacity:.4;cursor:default}
.mllbar select{background:#0d1117;border:1px solid #30363d;color:#c9d1d9;border-radius:6px;
  padding:5px 8px;font-size:13px}
.mllres{margin-top:8px;border:1px solid #30363d;border-radius:8px;padding:10px;
  background:#0d1117;font-size:13px}
.mllres.err{border-color:#f85149}
.mllhead{font-weight:600;margin-bottom:6px}
.mllblock{color:#f85149;margin:4px 0}
.mlltask{color:#d29922;background:#d2992214;border:1px dashed #d2992255;
  padding:6px 8px;border-radius:6px;margin:6px 0}
.mllrec{color:#8b949e;margin-top:6px}
.mllrec ul{margin:4px 0 0 18px;padding:0}
.mllraw{color:#484f58;font-size:11px;margin-top:6px;white-space:pre-wrap}
#mllmsg{font-size:12px;color:#3fb950}
.mllcost{color:#3fb950;font-weight:600}
.pausebtn.on{border-color:#f85149;color:#f85149;background:#f8514922;font-weight:700}
.modeset{display:inline-flex;gap:8px;align-items:center;font-size:12px;color:#8b949e;
  border:1px dashed #30363d;border-radius:6px;padding:4px 8px}
.modeset label{cursor:pointer}
.mllpr{color:#8b949e;font-weight:400;font-size:11px}
.step{border:1px solid #30363d;border-radius:6px;padding:4px 8px;background:#0d1117;min-width:190px}
.step .n{font-weight:600}
.step .t{color:#8b949e;font-size:11px}
.step.bad{border-color:#f8514955}
#queue{display:flex;gap:8px;flex-wrap:wrap;margin-top:6px}
.q{border:1px solid #1f6feb55;border-radius:6px;padding:3px 8px;background:#0d1117;font-size:12px}
.q b{color:#79c0ff}
.hold b{color:#d29922}
.flow{color:#8b949e;font-size:12px;margin-top:6px}
table{width:100%;border-collapse:collapse}
th,td{padding:5px 10px;border-bottom:1px solid #21262d;text-align:left;vertical-align:top}
th{color:#8b949e;font-weight:600;background:#161b22;position:sticky;top:0}
td.time{white-space:nowrap;color:#8b949e;width:1%}
td.ord{white-space:nowrap;color:#79c0ff;width:1%;font-weight:600}
td.st{white-space:nowrap;width:1%;color:#8b949e;font-size:12px}
td.stepc{white-space:nowrap;width:1%}
.tag{border-radius:4px;padding:1px 6px;font-size:11px;white-space:nowrap}
.tag.info{background:#1f6feb33;color:#58a6ff}
.tag.ok{background:#23863633;color:#3fb950}
.tag.error{background:#da363333;color:#ff7b72}
.tag.skill{background:#8957e533;color:#d2a8ff}
.err{color:#ff7b72}
#age{color:#8b949e;font-size:12px}
"""

СКРИПТ = """
const poll = async () => {
  try {
    const r = await fetch('api/log/live');
    render(await r.json());
  } catch (e) { document.getElementById('age').textContent = 'нет связи: ' + e; }
};
function esc(s){return String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));}
function render(d) {
  const g = d['глобальный'];
  ISO_FOCUS = String(g['фокус'] || '');
  ISO_SAFE = g['режим']==='chat' && d['пауза']===true;
  const isolatedMode=document.getElementById('isolatedMode');
  if(isolatedMode) isolatedMode.textContent='DEBUG isolated · режим '+(g['режим']||'—')+' · пауза '+(d['пауза']?'вкл':'выкл');
  const createIso=document.getElementById('isolatedCreate');
  if(createIso) createIso.disabled=!ISO_SAFE;
  document.getElementById('age').textContent = 'обновлено ' + d['обновлено'];
  document.getElementById('dot').className = 'dot ' + (g['центр_жив'] ? 'ok' : 'bad');
  document.getElementById('title').textContent =
    (g['центр_жив'] ? 'АЛГОРИТМ: центр жив' : '⚠ ЦЕНТР НЕ ПУЛЬСИРУЕТ') +
    ' · pid ' + (g['pid'] ?? '—') + ' · пульс ' + (g['heartbeat_сек'] ?? '—') + ' с';
  document.getElementById('stab').textContent = g['стабильность'];
  const сч = document.getElementById('сейчас');
  if (g['сейчас_делает']) {
    const старт = g['сейчас_с'] ? new Date('2000-01-01T' + g['сейчас_с']) : null;
    const сек = старт ? Math.max(0, Math.round((Date.now() - старт.getTime() + new Date().setHours(0,0,0,0)) / 1000)) : null;
    let текст = '⚙ ' + g['сейчас_делает'] + ' с ' + (g['сейчас_с'] || '');
    if (g['сейчас_фаза'] && g['сейчас_фаза']) {
      текст += ' · длится ' + (сек !== null ? сек : '?') + ' с · фаза: ' + g['сейчас_фаза'];
    }
    сч.style.display = 'inline-block';
    сч.textContent = текст;
  } else { сч.style.display = 'none'; }
  const z = g['за_час'];
  document.getElementById('hour').textContent =
    'за час: ' + z['всего'] + ' · ok ' + z['ok'] + ' · fail ' + z['fail'];
  document.getElementById('mode').textContent =
    'режим: ' + g['режим'] + (g['фокус'] ? ' · фокус-заказ ' + g['фокус'] : '') +
    (g['описание_режима'] ? ' · ' + g['описание_режима'] : '');
  const посл = g['последняя_ошибка'];
  const э = document.getElementById('err');
  if (посл) { э.textContent = 'последняя ошибка: ' + посл['время'] + ' · ' + посл['шаг'] + ' — ' + посл['деталь']; э.className = 'err'; }
  else { э.textContent = 'ошибок за час нет'; э.className = ''; }
  if(g['авто']) показать_авто(g['авто']['последний'], g['авто']['вкл']);
  const pb = document.getElementById('pausebtn');
  if(pb && g['пауза'] !== undefined){
    pb.classList.toggle('on', !!g['пауза']);
    pb.textContent = g['пауза'] ? '▶ Продолжить' : '⏸ Пауза';
    const wl = document.getElementById('waitline');
    if(wl) wl.innerHTML = (g['пауза']
      ? '<span class="mllblock">⏸ ПАУЗА — контур не трогает браузеры, шаги пропускаются</span> ' : '') + wl.innerHTML.replace(/^.*?⏸ ПАУЗА[^<]*<\/span>\s*·?\s*/, '');
  }
  if(g['режимы']){
    document.querySelectorAll('input.mod').forEach(cb => { cb.checked = g['режимы'][cb.value] !== false; });
  }
  const ф = g['фаза'] || {};
  const ph = document.getElementById('phases'); ph.innerHTML = '';
  for (const f of (ф['все'] || [])) {
    const d2 = document.createElement('div');
    const on = f['режим'] === ф['текущий_режим'];
    d2.className = 'phase' + (on ? ' on' : '');
    let суб = on ? (('в фазе ' + (ф['в_фазе_с'] ?? '?') + ' с')) : '';
    d2.innerHTML = esc(f['подпись']) + (суб ? '<div class="sub">' + esc(суб) + '</div>' : '');
    ph.appendChild(d2);
  }
  const wl = document.getElementById('waitline');
  let куски = [];
  if (ф['инструмент']) куски.push('⚙ инструмент: <span class="tool">' + esc(ф['инструмент']) + '</span>');
  if ((ф['ожидания'] || []).length) куски.push('⏸ ожидание: ' + ф['ожидания'].map(esc).join(' | '));
  wl.innerHTML = куски.join(' &nbsp;·&nbsp; ');
  const st = document.getElementById('steps'); st.innerHTML = '';
  for (const s of g['шаги']) {
    const d2 = document.createElement('div');
    d2.className = 'step' + (s['ok'] ? '' : ' bad');
    d2.innerHTML = '<div class="n">' + (s['ok'] ? '✓' : '✗') + ' ' + s['имя'] + '</div>' +
      '<div class="t">' + s['назначение'] + '</div>' +
      '<div class="t">' + s['последний'] + ' · ' + s['код'] + ' · каждые ' + (s['интервал'] / 60) + ' мин</div>';
    st.appendChild(d2);
  }
  const qq = document.getElementById('queue'); qq.innerHTML = '';
  if (!g['очередь'].length) qq.innerHTML = '<span class="k">очередь пуста</span>';
  for (const o of g['очередь']) {
    const d3 = document.createElement('div');
    const вHold = o['подпись'].indexOf('HOLD') >= 0;
    d3.className = 'q' + (вHold ? ' hold' : '');
    d3.innerHTML = '<b>' + esc(o['заказ']) + '</b> · ' + esc(o['подпись']) +
      (o['note'] ? ' · <span class="k">' + esc(o['note']) + '</span>' : '');
    qq.appendChild(d3);
  }
  const tb = document.getElementById('tbody');
  const y = window.scrollY;          // не дёргать читателя внизу
  tb.innerHTML = '';                  // новые события всегда вверху (сервер сортирует по времени)
  for (const e of d['лента']) {
    const tr = document.createElement('tr');
    const кл = e['статус'] === 'error' ? 'error' : (e['событие'].indexOf('✓') >= 0 ? 'ok' : 'info');
    const инст = e['инструмент'] && e['инструмент'] !== '—' ? 'skill' : кл;
    const РЕЖИМЫ = {search:'ПОИСК', chat:'ОБЩЕНИЕ', execute:'ВЫПОЛНЕНИЕ', submit:'СДАЧА'};
    tr.innerHTML =
      '<td class="time">' + e['время'] + '</td>' +
      '<td class="stepc"><span class="tag ' + (e['режим'] === ф['текущий_режим'] ? 'ok' : 'info') + '">' +
        esc(РЕЖИМЫ[e['режим']] || e['режим'] || '—') + '</span></td>' +
      '<td class="ord">' + esc(e['заказ'] || '—') + '</td>' +
      '<td class="st">' + esc(e['статус_заказа'] || '') + '</td>' +
      '<td class="stepc"><span class="tag ' + кл + '">' + esc(e['шаг']) + '</span></td>' +
      '<td class="stepc"><span class="tag ' + инст + '">' + esc(e['инструмент'] || '—') + '</span></td>' +
      '<td>' + esc(e['событие']) + '</td>';
    tb.appendChild(tr);
  }
  if (y > 40) window.scrollTo(0, y);  // восстановить позицию чтения
}
poll(); setInterval(poll, 2000);

/* ── MLL: список моделей, анализ лога, постановка задачи ── */
async function mjson(u, m, b){
  try{
    const r = await fetch(u, {method: m||'GET',
      headers: b ? {'Content-Type':'application/json'} : {},
      body: b ? JSON.stringify(b) : undefined});
    return await r.json();
  }catch(e){ return {ok:false, ошибка: String(e)}; }
}
function mmsg(t){ const e=document.getElementById('mllmsg'); if(e) e.textContent=t||''; }
function показать_авто(посл, вкл){
  const e = document.getElementById('mllautostat'); if(!e) return;
  if(!вкл){ e.textContent = 'авто: выкл'; return; }
  if(!посл){ e.textContent = 'авто: вкл · ожидание первого прогона'; return; }
  const u = (посл['usage']||{})['usd'];
  e.textContent = 'авто: вкл · последний ' + String(посл['время']||'').slice(11,16) +
    ' → ' + (посл['статус']||'') + (u!=null ? ' · $'+Number(u).toFixed(4) : '');
}
async function togglePause(btn){
  const вкл = !btn.classList.contains('on');
  const r = await mjson('api/log/pause','POST',{вкл: вкл});
  btn.classList.toggle('on', !!r['пауза']);
  btn.textContent = r['пауза'] ? '▶ Продолжить' : '⏸ Пауза';
  mmsg(r['пауза'] ? 'ПАУЗА: контур не трогает браузеры (шаги пропускаются)'
                  : 'конвейер возобновлён');
}
async function modesChange(){
  const тело = {};
  document.querySelectorAll('input.mod').forEach(cb => { тело[cb.value] = cb.checked; });
  const r = await mjson('api/log/режимы','POST',тело);
  if(r && r['режимы']) mmsg('режимы отладки: ' + Object.entries(r['режимы']).map(([k,v])=>k+(v?'+':'-')).join(' '));
  else mmsg('режимы не сохранились');
}
async function mllAuto(el){
  const r = await mjson('api/log/settings','POST',{авто: el.checked});
  mmsg(el.checked ? '⏱ авто-анализ включён: каждые 15 минут анализ + задачи по API'
                  : 'авто-анализ выключен');
  показать_авто(null, el.checked);
}
let MLL = {task:null};
(async ()=>{
  const s = await mjson('api/log/settings');
  const sel = document.getElementById('mllmodel');
  if(!sel) return;
  const цены = s['цены']||{};
  (s['модели']||[]).forEach(m=>{
    const c = цены[m];
    const o=document.createElement('option'); o.value=m;
    o.textContent = c ? (m + '  ·  in $' + c['in'] + ' / out $' + c['out'] + ' за 1M') : m;
    sel.appendChild(o);
  });
  if(s['модель']) sel.value = s['модель'];
  sel.onchange = async ()=>{ const r=await mjson('api/log/settings','POST',{модель:sel.value}); mmsg(r.ok?('модель сохранена: '+sel.value):'не сохранилась'); };
  const chk = document.getElementById('mllauto');
  if(chk){ chk.checked = !!s['авто']; показать_авто(s['авто_последний'], chk.checked); }
  const mset = s['режимы'] || {};
  document.querySelectorAll('input.mod').forEach(cb => { cb.checked = mset[cb.value] !== false; });
})();
async function mllAnalyze(){
  const box=document.getElementById('mllres');
  mmsg('MLL анализирует лог (300 записей)…'); MLL.task=null;
  const btn=document.getElementById('mlltaskbtn'); if(btn) btn.disabled=true;
  const r = await mjson('api/log/analyze','POST',{});
  if(!r.ok){
    box.style.display='block'; box.className='mllres err';
    box.innerHTML='<b>ошибка MLL:</b> '+esc(r['ошибка']||'нет ответа');
    mmsg(''); return;
  }
  MLL.task = (typeof r.task==='string' && r.task) ? r.task : null;
  if(btn) btn.disabled = !MLL.task;
  const u = r['usage']||{};
  let usageStr = '';
  if(u['in'] !== undefined && u['in'] !== null){
    usageStr = ' · <span class="mllcost">IN '+Number(u['in']).toLocaleString('ru-RU')+
      ' ток · OUT '+Number(u['out']).toLocaleString('ru-RU')+' ток'+
      (u['usd']!==null && u['usd']!==undefined ? ' · $'+(Number(u['usd'])<0.01 ? Number(u['usd']).toFixed(5) : Number(u['usd']).toFixed(4)) : '')+
      ' <span class="mllpr">('+(u['in_usd_за_1m']!=null?'in $'+u['in_usd_за_1m']:'')+
      (u['out_usd_за_1m']!=null?' / out $'+u['out_usd_за_1m']:'')+' за 1M)</span></span>';
  }
  let h = '<div class="mllhead">MLL '+esc(r['модель'])+' · '+esc(r['время_анализа'])+usageStr+
          ' → <b>'+(MLL.task ? 'ЕСТЬ ЗАДАЧА' : 'task: FALSE — процесс непрерывен')+'</b></div>';
  if(r['блокер']) h += '<div class="mllblock">⛔ блокер: '+esc(r['блокер'])+'</div>';
  if(MLL.task) h += '<div class="mlltask">📌 задача агенту: '+esc(MLL.task)+'</div>';
  const rec = r['рекомендации']||[];
  if(rec.length) h += '<div class="mllrec">💡 рекомендации системы:<ul>'+rec.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul></div>';
  if(r['сырой']) h += '<div class="mllraw">'+esc(r['сырой'])+'</div>';
  box.innerHTML=h; box.style.display='block'; box.className='mllres';
  mmsg('анализ готов');
}
async function mllTask(){
  if(!MLL.task){ mmsg('нет задачи от MLL — сначала анализ'); return; }
  mmsg('ставлю задачу агенту…');
  const r = await mjson('api/log/task','POST',{текст: MLL.task});
  if(r.ok) mmsg('✓ задача поставлена: канал '+r['канал']+', id '+r['task_id']+(r['dup']?' (дубль — не создана)':''));
  else mmsg('✗ '+(r['ошибка']||'ошибка'));
}

/* Изолированный runner: один выбранный заказ, один DEBUG-этап за нажатие. */
let ISO = {orders:[], stages:[], runs:[], selectedRun:'', lastMeta:0, busy:false};
let ISO_FOCUS = '', ISO_ORDER_MANUAL = false, ISO_SAFE = false;
const isoMessage = text => { const e=document.getElementById('isolatedMessage'); if(e) e.textContent=text||''; };
async function isoRequest(url, method='GET', body, key){
  const headers={}; if(body!==undefined) headers['Content-Type']='application/json';
  if(key) headers['Idempotency-Key']=key;
  const r=await fetch(url,{method,headers,body:body===undefined?undefined:JSON.stringify(body)});
  const j=await r.json().catch(()=>({ok:false,error:'Некорректный JSON ответа'}));
  if(!r.ok || j.ok===false) throw Error(j.error||('HTTP '+r.status));
  return j;
}
function isoRenderTrace(trace){
  const box=document.getElementById('isolatedChain'); if(!box) return;
  box.replaceChildren();
  if(!trace || !trace.events || !trace.events.length){ box.textContent='Цепочка пока пуста'; return; }
  for(const event of trace.events){
    const row=document.createElement('details'); row.className='iso-event';
    const summary=document.createElement('summary');
    summary.textContent='#'+event.seq+' · '+event.kind+(event.step?' · '+event.step:'')+(event.attempt?' · попытка '+event.attempt:'');
    const info=document.createElement('pre'); info.textContent=JSON.stringify(event.data||{},null,2);
    row.append(summary,info); box.appendChild(row);
  }
}
async function isoLoadTrace(){
  const id=document.getElementById('isolatedRun')?.value||ISO.selectedRun;
  if(!id){ isoRenderTrace(null); return; }
  try{const r=await isoRequest('api/log/isolated/runs/'+encodeURIComponent(id)); isoRenderTrace(r.trace);}
  catch(e){isoMessage('Не удалось прочитать цепочку: '+e.message);}
}
async function isoRefresh(force=false){
  if(ISO.busy || (!force && Date.now()-ISO.lastMeta<7000)) return;
  ISO.lastMeta=Date.now();
  try{
    const [orders,stages,runs]=await Promise.all([
      isoRequest('api/log/isolated/orders'),isoRequest('api/log/isolated/stages'),isoRequest('api/log/isolated/runs')]);
    ISO.orders=orders.orders||[]; ISO.stages=stages.stages||[]; ISO.runs=runs.runs||[];
    const orderSel=document.getElementById('isolatedOrder'), stageSel=document.getElementById('isolatedStage'), runSel=document.getElementById('isolatedRun');
    const oldTarget=orderSel.value; orderSel.replaceChildren();
    for(const o of ISO.orders){const opt=document.createElement('option'); opt.value=o.target; opt.textContent=(o.number||o.target)+' · '+(o.service||'')+' · '+(o.state||''); orderSel.appendChild(opt);}
    if(!ISO_ORDER_MANUAL && ISO_FOCUS && ISO.orders.some(o=>o.target===ISO_FOCUS)) orderSel.value=ISO_FOCUS;
    else if(oldTarget && ISO.orders.some(o=>o.target===oldTarget)) orderSel.value=oldTarget;
    const oldStage=stageSel.value; stageSel.replaceChildren();
    for(const s of ISO.stages){const opt=document.createElement('option'); opt.value=s.id; opt.textContent=s.label+' · '+s.mode; stageSel.appendChild(opt);}
    if(oldStage && ISO.stages.some(s=>s.id===oldStage)) stageSel.value=oldStage;
    const previous=runSel.value||ISO.selectedRun; runSel.replaceChildren();
    for(const r of ISO.runs){const opt=document.createElement('option'); opt.value=r.id; opt.textContent=r.order_id+' · '+r.status+' · '+r.cursor+'/'+r.steps; runSel.appendChild(opt);}
    if(previous && ISO.runs.some(r=>r.id===previous)) runSel.value=previous;
    else if(ISO.runs.length) runSel.value=ISO.runs[0].id;
    ISO.selectedRun=runSel.value||'';
    const run=ISO.runs.find(r=>r.id===ISO.selectedRun);
    const canStep=!!run && run.mode==='debug' && run.status==='queued' && run.cursor<run.steps && !ISO.busy && ISO_SAFE;
    const stepBtn=document.getElementById('isolatedStep'); if(stepBtn) stepBtn.disabled=!canStep;
    const createBtn=document.getElementById('isolatedCreate'); if(createBtn) createBtn.disabled=!ISO_SAFE || !ISO.orders.length || !ISO.stages.length || ISO.busy;
    if(ISO.selectedRun) await isoLoadTrace(); else isoRenderTrace(null);
  }catch(e){isoMessage('Isolated runner: '+e.message);}
}
async function isoStart(){
  if(!ISO_SAFE){ isoMessage('Сначала выберите режим chat и включите паузу автоматики.'); return; }
  const button=document.getElementById('isolatedCreate'); button.disabled=true; ISO.busy=true;
  try{
    const target=document.getElementById('isolatedOrder').value;
    const stage=document.getElementById('isolatedStage').value;
    const r=await isoRequest('api/log/isolated/runs','POST',{target,stage},
      (crypto.randomUUID?crypto.randomUUID():String(Date.now())+'-'+Math.random()));
    ISO.selectedRun=r.run.id; isoMessage('Создан '+r.run.order_id+' · DEBUG. Следующий этап не запущен.');
    await isoRefresh(true);
  }catch(e){isoMessage('Запуск не создан: '+e.message);}
  finally{ISO.busy=false;button.disabled=false;await isoRefresh(true);}
}
async function isoStep(){
  const runId=document.getElementById('isolatedRun').value||ISO.selectedRun;
  if(!runId) return;
  const button=document.getElementById('isolatedStep'); button.disabled=true; ISO.busy=true;
  isoMessage('Выполняется ровно один изолированный этап…');
  try{
    const r=await isoRequest('api/log/isolated/runs/'+encodeURIComponent(runId)+'/step','POST',{},
      (crypto.randomUUID?crypto.randomUUID():String(Date.now())+'-'+Math.random()));
    ISO.selectedRun=runId; isoRenderTrace(r.trace);
    isoMessage('Этап завершён. Автоматического перехода/следующего действия нет.');
  }catch(e){isoMessage('Этап остановлен: '+e.message);}
  finally{ISO.busy=false;await isoRefresh(true);}
}
document.getElementById('isolatedCreate')?.addEventListener('click',isoStart);
document.getElementById('isolatedStep')?.addEventListener('click',isoStep);
document.getElementById('isolatedOrder')?.addEventListener('change',()=>{ISO_ORDER_MANUAL=true;});
document.getElementById('isolatedRun')?.addEventListener('change',()=>{ISO.selectedRun=document.getElementById('isolatedRun').value;isoLoadTrace();});
setInterval(()=>isoRefresh(false),5000); isoRefresh(true);
"""


def страница() -> str:
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<title>JobLock · алгоритм работы</title><style>{СТИЛЬ}</style></head><body>
<header>
  <div class="row">
    <h1><span id="dot" class="dot ok"></span><span id="title">загрузка…</span></h1>
    <span class="badge"><span id="stab">…</span></span>
    <span id="hour" class="k"></span>
    <span id="age"></span>
  </div>
  <div class="row" style="margin-top:6px"><span id="mode" class="k"></span>
    <span class="badge" id="сейчас" style="display:none"></span></div>
  <div class="row" style="margin-top:4px"><span id="err" class="k"></span></div>
  <div class="phases" id="phases"></div>
  <div class="waitline" id="waitline"></div>
  <div class="flow">Алгоритм: очередь → статус биржи → ТЗ → фарм/публикация → сдача;
  параллельно: переписка, сроки, watchdog, статус-лог. Ниже — одна строка на каждый вызов.</div>
  <div id="steps"></div>
  <div id="queue"></div>
  <section class="mllres" id="isolatedPanel" style="display:block;margin-top:8px">
    <div class="mllhead">Изолированный запуск · DEBUG · один выбранный заказ/этап</div>
    <div class="mllbar">
      <select id="isolatedOrder" title="заказ"></select>
      <select id="isolatedStage" title="этап"></select>
      <span id="isolatedMode" class="k">DEBUG · автоматического продолжения нет</span>
      <button class="btn" id="isolatedCreate">Создать изолированный запуск</button>
      <select id="isolatedRun" title="запуск"></select>
      <button class="btn" id="isolatedStep" disabled>Один этап</button>
    </div>
    <div id="isolatedMessage" class="k"></div>
    <details open><summary>Цепочка событий выбранного запуска</summary><div id="isolatedChain"></div></details>
  </section>
  <div class="mllbar">
    <a class="btn" href="api/log/download">⬇ Скачать лог (300)</a>
    <select id="mllmodel" title="модель MLL"></select>
    <button class="btn" onclick="mllAnalyze()">🔍 MLL — анализ лога</button>
    <button class="btn" id="mlltaskbtn" onclick="mllTask()" disabled>MLL → TASK</button>
    <button class="btn pausebtn" id="pausebtn" onclick="togglePause(this)">⏸ Пауза</button>
    <span class="modeset" title="Отладка: доступные режимы (галочками)">
      режимы: <label><input type="checkbox" class="mod" value="search" onchange="modesChange()"> поиск</label>
      <label><input type="checkbox" class="mod" value="chat" onchange="modesChange()"> общение</label>
      <label><input type="checkbox" class="mod" value="execute" onchange="modesChange()"> исполнение</label>
      <label><input type="checkbox" class="mod" value="submit" onchange="modesChange()"> сдача</label>
    </span>
    <label class="btn" title="Агент сам анализирует лог каждые 15 минут и ставит задачи по API"><input
        type="checkbox" id="mllauto" onchange="mllAuto(this)"> ⏱ авто-анализ каждые 15 мин</label>
    <span id="mllautostat" class="k"></span>
    <span id="mllmsg"></span>
  </div>
  <div class="mllres" id="mllres" style="display:none"></div>
</header>
<table><thead><tr><th>время</th><th>РЕЖИМ</th><th>ID заказа</th><th>статус заказа</th>
<th>шаг (инструмент)</th><th>skill / hermes</th><th>событие</th></tr></thead>
<tbody id="tbody"></tbody></table>
<script>{СКРИПТ}</script></body></html>"""