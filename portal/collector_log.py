"""Лог работы сборщиков данных.

Источники:
  * wz_cache.json — результат опроса статусов Workzilla (wz_pull.py), ключ — id задания.
  * marketplace-health.json — здоровье лент парсера (workzilla/kwork/insolvo/...).
  * feed-log.jsonl, kwork-log.jsonl, insolvo-log.jsonl — сырые карточки проектов,
    которые парсер собрал и попытался передать в JobLock (ingest).
  * живые процессы: wz_pull.py и bun parser.ts (через tasklist).

Все чтение только read-only. Ничего не пишет, ничего не отправляет.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

WZ_DIR = Path(r"C:/Users/Administrator/browser-automation")
CACHE = Path(__file__).with_name("wz_cache.json")
HEALTH = WZ_DIR / "marketplace-health.json"
FEED_LOGS = {
    "workzilla": WZ_DIR / "feed-log.jsonl",
    "kwork": WZ_DIR / "kwork-log.jsonl",
    "insolvo": WZ_DIR / "insolvo-log.jsonl",
    "sandbox": WZ_DIR / "sandbox-log.jsonl",
}


def _жив(command_line_fragment: str) -> bool:
    """Жив ли процесс, в командной строке которого есть fragment (WMI CommandLine)."""
    try:
        ps = (
            "Get-CimInstance Win32_Process "
            "| Where-Object { $_.CommandLine -like '*%s*' } "
            "| Select-Object -First 1 ProcessId"
        ) % command_line_fragment
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, timeout=20,
        ).stdout or b""
        return out.strip() != b""
    except Exception:
        return False


def _процесс_жив_по_имени(fragment: str) -> bool:
    """Жив ли процесс, в командной строке которого есть fragment."""
    return _жив(fragment)


def _процесс_жив_по_аргументу(argument: str) -> bool:
    """Жив ли процесс, в командной строке которого есть argument."""
    return _жив(argument)


def _читать_json(путь: Path, по_умолчанию=None):
    try:
        return json.loads(путь.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return по_умолчанию


def _хвост_файла(путь: Path, n: int = 40) -> list[str]:
    """Последние n строк файла (read-only)."""
    try:
        строки = путь.read_text(encoding="utf-8", errors="replace").splitlines()
        return строки[-n:]
    except Exception:
        return []


def цикл() -> dict:
    """Последовательный цикл (cycle.py): текущий режим + последние события."""
    ст = _читать_json(Path(__file__).with_name("cycle_state.json"), {}) or {}
    хвост = []
    try:
        строки = (Path(__file__).with_name("cycle_journal.jsonl")).read_text(encoding="utf-8").splitlines()
        for с in строки[-50:]:
            try:
                хвост.append(json.loads(с))
            except Exception:
                continue
    except Exception:
        pass
    переключения = [r for r in хвост if r.get("event") in ("переключение", "переключено", "переключение_ошибка")]
    return {"состояние": ст, "журнал": хвост, "переключения": переключения[-10:]}


def собирать() -> dict:
    """Сводная карта работы сборщиков — только для чтения."""
    кэш = _читать_json(CACHE, {}) or {}
    здоровье = _читать_json(HEALTH, {}) or {}
    ленты_источники = здоровье.get("feeds", {}) if isinstance(здоровье, dict) else {}

    # ── wz_cache: что успел собрать wz_pull (статусы заданий Workzilla) ──
    записи = []
    for wid, д in (кэш.items() if isinstance(кэш, dict) else []):
        if not isinstance(д, dict):
            continue
        записи.append({
            "wid": str(wid),
            "title": д.get("title") or "",
            "status": д.get("status") or "",
            "fetched_at": д.get("fetched_at") or "",
            "error": д.get("error") or "",
            "messages": д.get("messages"),
        })
    записи.sort(key=lambda x: x.get("fetched_at") or "", reverse=True)

    # ── здоровье лент парсера ──
    ленты = []
    for имя, д in (ленты_источники.items() if isinstance(ленты_источники, dict) else []):
        if not isinstance(д, dict):
            continue
        ленты.append({
            "источник": имя,
            "статус": д.get("status") or "",
            "last_seen": д.get("last_seen") or "",
            "last_ok": д.get("last_ok") or "",
            "cards": д.get("cards"),
            "error": д.get("error") or "",
        })
    ленты.sort(key=lambda x: x.get("источник") or "")

    # ── хвосты логов парсера (карточки проектов) ──
    логи = {}
    для_каждого = list(FEED_LOGS.items())
    for источник, путь in для_каждого:
        строки = _хвост_файла(путь, 25)
        распаршено = []
        for с in строки:
            с = с.strip()
            if not с:
                continue
            try:
                д = json.loads(с)
                распаршено.append({
                    "ts": д.get("ts") or "",
                    "источник": д.get("source") or источник,
                    "id": д.get("id") or "",
                    "title": (д.get("title") or "")[:120],
                    "price": д.get("price"),
                    "вердикт": д.get("вердикт") or "",
                    "ingest_ok": д.get("ingest_ok"),
                    "ingest_number": д.get("ingest_number") or "",
                    "ingest_agent": д.get("ingest_agent") or "",
                    "ingest_error": д.get("ingest_error") or "",
                })
            except Exception:
                распаршено.append({"сырое": с[:200]})
        логи[источник] = {
            "файл": str(путь),
            "размер_байт": путь.stat().st_size if путь.exists() else 0,
            "последние": распаршено[-20:],
        }

    return {
        "wz_entries": len(записи),
        "wz_pull_alive": _процесс_жив_по_аргументу("wz_pull.py"),
        "parser_alive": _процесс_жив_по_аргументу("parser.ts"),
        "records": записи[:60],
        "feeds": ленты,
        "logs": логи,
        "собран_в": time.strftime("%Y-%m-%d %H:%M:%S"),
        "цикл": цикл(),
    }


def api_collector_log(req: Request) -> JSONResponse:
    return JSONResponse({"ok": True, **собирать()})


def install(application) -> None:
    application.get("/api/collector-log")(api_collector_log)
    print("collector_log: /api/collector-log")
