"""Read-only aggregation for the global system log tab.

The log deliberately shows metadata only for dispatcher traces: request/response
payloads can contain customer text or credentials and must not be copied into a
system-wide table.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
from pathlib import Path

CONTROL_DB = Path(r"C:\sites\joblock\control-v3\data\control.sqlite3")
PHASES = {
    "search": "Поиск", "chat": "Общение", "execute": "Выполнение",
    "submit": "Сдача", "debug": "DEBUG", "manual_live": "Ручной LIVE",
    "live": "LIVE", "replay": "Replay",
    "order_management": "Выполнение", "read_status_chat": "Общение",
    "ответы": "Общение", "отклики": "Поиск", "публикация": "Сдача",
    "сдача": "Сдача", "pipeline": "Выполнение", "runner": "Система",
    "watchdog": "Система", "уборка": "Система", "алерт": "Система",
    "сроки": "Система", "статус": "Система", "центр": "Система",
}
SCENARIO_PHASES = {
    "review-status-chat": "Общение",
    "isolated-record-snapshot": "DEBUG",
}
ADAPTER_INFO = {
    "review_status_chat": ("joblock-reviews-pipeline", "chat-read.ts"),
    "legacy_record_snapshot": ("joblock-agent-portal", "legacy snapshot reader"),
}
_SECRET = re.compile(
    r"(?i)(authorization\s*[:=]\s*bearer\s+|bearer\s+|"
    r"(?:api[_-]?key|token|password|secret|cvc)\s*[:=]\s*)[^\s,;]+"
)
_ORDER = re.compile(r"(?<!\d)(\d{6,10})(?!\d)")


def _text(value, limit=1200):
    text = str(value or "").replace("\x00", " ").strip()
    text = _SECRET.sub(r"\1[REDACTED]", text)
    return text[:limit]


def _time(value):
    if isinstance(value, (int, float)):
        try:
            return dt.datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M:%S")
        except (OverflowError, OSError, ValueError):
            return ""
    text = str(value or "").strip().replace("T", " ")
    text = re.split(r"[+Z]", text)[0].strip()
    if len(text) == 16 and text[4:5] == "-":
        return text + ":00"
    return text[:19]


def _phase(value, scenario=""):
    phase = str(value or "").strip()
    return SCENARIO_PHASES.get(scenario) or PHASES.get(phase, phase or "—")


def map_legacy_event(event):
    """Convert one read-only legacy event to the six public table columns."""
    instrument = _text(event.get("инструмент") or event.get("tool"), 120)
    skill = _text(event.get("skill") or event.get("навык"), 120)
    tool = _text(event.get("tool"), 160)
    if instrument.startswith("skill:"):
        skill = skill or instrument.split(":", 1)[1].strip()
        tool = tool or _text(event.get("шаг") or event.get("step"), 160)
    elif not tool:
        tool = instrument or _text(event.get("шаг") or event.get("step"), 160)
    raw_phase = event.get("режим") or event.get("phase") or event.get("шаг") or event.get("step")
    return {
        "time": _time(event.get("время") or event.get("time")),
        "phase": _phase(raw_phase),
        "order": _text(event.get("заказ") or event.get("order"), 40),
        "skill": skill or "—",
        "tool": tool or "—",
        "description": _text(event.get("событие") or event.get("description")),
    }


def _dispatcher_event(row):
    try:
        run = json.loads(row["document"] or "{}")
    except (TypeError, json.JSONDecodeError):
        run = {}
    try:
        data = json.loads(row["data"] or "{}")
    except (TypeError, json.JSONDecodeError):
        data = {}
    if str(row["kind"] or "") == "pipeline_phase":
        # Control v3 writes an explicit metadata-only event. Never reconstruct
        # this row from the raw adapter request/response payload.
        return {
            "time": _time(data.get("time") or row["ts"]),
            "phase": _phase(data.get("phase")),
            "order": _text(data.get("order") or "—", 40),
            "skill": _text(data.get("skill") or "JobLock Control v3", 120),
            "tool": _text(data.get("tool") or "pipeline coordinator", 160),
            "description": _text(data.get("description") or "Реальный фазовый цикл", 500),
        }
    scenario = run.get("scenario") or {}
    scenario_name = str(scenario.get("name") or "")
    step_id = str(row["step"] or "")
    step = next((s for s in scenario.get("steps", []) if s.get("id") == step_id), {})
    adapter = str(step.get("adapter") or "")
    skill, default_tool = ADAPTER_INFO.get(adapter, ("JobLock Control v3", "dispatcher"))
    skill = _text(step.get("skill") or skill, 120)
    tool = _text(step.get("tool") or default_tool, 160)
    mode = str(run.get("mode") or "")
    kind = str(row["kind"] or "event")
    if kind == "marketplace_project_received":
        phase = "Поиск"
    elif row["run_id"] == "_system" or kind == "infrastructure_error":
        phase = "Система"
    elif step_id in {"read_status_chat", "review_status_chat"}:
        phase = "Общение"
    elif step_id in {"review_order_status"}:
        phase = "Статус"
    elif step_id in {"review_material_gate"}:
        phase = "Выполнение"
    else:
        phase = _phase((run.get("initial_input") or {}).get("phase") or mode, scenario_name)
    target = str((run.get("initial_input") or {}).get("target") or "")
    if not target:
        match = _ORDER.search(str(run.get("order_id") or ""))
        target = match.group(1) if match else ""
    duration = data.get("duration_ms")
    status = data.get("next_status") or ""
    response = data.get("response") if isinstance(data.get("response"), dict) else {}
    error_kinds = {"infrastructure_error", "command_failed", "step_failed", "run_failed",
                   "lease_expired", "revision_blocked", "stale_result_rejected"}
    if kind == "global_pause_changed":
        description = "Новый контур запущен" if data.get("paused") is False else "Новый контур остановлен"
    elif kind in error_kinds:
        reason = data.get("error") or data.get("reason") or data.get("status") or kind
        description = "ОШИБКА · " + _text(str(reason).splitlines()[0], 500)
    elif kind == "step_finished" and (response.get("status") in {"retry", "review"} or status in {"retry", "needs_review"}):
        reason = response.get("reason") or response.get("status") or status or "неизвестная ошибка"
        description = "ОШИБКА · " + _text(str(reason).splitlines()[0], 500)
    elif kind == "step_finished" and response.get("status") == "wait":
        reason = response.get("reason") or "ожидание входных данных"
        description = "ОЖИДАНИЕ · " + _text(str(reason).splitlines()[0], 500)
    else:
        descriptions = {
            "run_started": f"Ручной прогон запущен: {scenario_name or 'сценарий'}",
            "command_received": f"Команда диспетчера принята: {_text(data.get('command'), 60) or '—'}",
            "step_started": f"Начат этап: {step_id or '—'}",
            "step_finished": f"Этап завершён{': ' + _text(status, 60) if status else ''}"
                              + (f" · {int(duration)} мс" if isinstance(duration, (int, float)) else ""),
            "run_completed": f"Прогон завершён · шагов: {int(data.get('steps', 0) or 0)}",
            "command_completed": f"Команда диспетчера завершена: {_text(data.get('command'), 60) or '—'}",
            "run_waiting": "Прогон ожидает входных данных",
            "run_cancelled": "Прогон отменён",
            "marketplace_project_received": "В новый контур получена карточка проекта",
            "legacy_sync_completed": "Синхронизация данных нового контура завершена",
        }
        description = descriptions.get(kind, f"Событие нового контура: {kind}" + (f" · этап {step_id}" if step_id else ""))
    return {
        "time": _time(row["ts"]), "phase": phase,
        "order": _text(target, 40) if target.isdigit() else "—",
        "skill": skill or "—", "tool": tool or "—",
        "description": _text(description),
    }


def _read_dispatcher(db_path, limit):
    path = Path(db_path)
    if not path.exists():
        return []
    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT e.run_id,e.ts,e.kind,e.step,e.data,r.document "
            "FROM events e LEFT JOIN runs r ON r.id=e.run_id "
            "WHERE ((r.mode='live' AND e.kind IN ('step_started','step_finished','lease_expired',"
            "'revision_blocked','stale_result_rejected')) OR (e.run_id='_system' AND e.kind IN "
            "('infrastructure_error','marketplace_project_received','pipeline_phase'))) "
            "AND e.kind!='scheduler_heartbeat' "
            "ORDER BY e.ts DESC,e.seq DESC LIMIT ?", (limit,)
        ).fetchall()
        return [_dispatcher_event(row) for row in rows]
    finally:
        con.close()


def collect_system_events(legacy_events, *, dispatcher_db=CONTROL_DB, limit=500):
    """Merge global live-log events and Control v3 events, newest first."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 2000:
        raise ValueError("limit must be 1..2000")
    legacy = [map_legacy_event(item) for item in (legacy_events or [])]
    dispatcher = _read_dispatcher(dispatcher_db, limit)
    merged = legacy + dispatcher
    merged.sort(key=lambda item: item.get("time", ""), reverse=True)
    return {
        "ok": True,
        "events": merged[:limit],
        "total": min(len(merged), limit),
        "sources": {"legacy": len(legacy), "dispatcher": len(dispatcher)},
    }
