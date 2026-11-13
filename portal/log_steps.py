"""Manual, one-at-a-time read-only steps for the JobLock /log page.

The first enabled stage accepts one existing Workzilla review order per click.
It reads registry state and the visible chat; it never changes the order, sends
a message, submits an offer, publishes, or advances a phase.
"""
from __future__ import annotations

import datetime
import json
import re
import sqlite3
import threading
from pathlib import Path

REGISTRY = Path(r"C:\Users\Administrator\browser-automation\reviews\data\registry.db")
MODE = Path(r"C:\Users\Administrator\browser-automation\reviews\data\mode.json")
PAUSE = Path(r"C:\Users\Administrator\browser-automation\reviews\data\pause.json")
HISTORY = Path(__file__).resolve().parent / "log-stepwise.jsonl"
_HISTORY_LOCK = threading.Lock()


def _json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"Required control file unavailable: {path.name}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Invalid control file: {path.name}")
    return value


def _flow_row(target: str, registry_path: Path) -> dict:
    uri = f"file:{registry_path.resolve().as_posix()}?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    try:
        columns = {r["name"] for r in con.execute("PRAGMA table_info(flow)")}
        wanted = ("target", "number", "source", "service", "state", "verdict", "reason",
                  "exchange_status", "updated_at", "awaiting_kind", "next_check_at", "waiting_reason")
        selected = [name for name in wanted if name in columns]
        if "target" not in selected:
            raise ValueError("flow table has no target field")
        row = con.execute(f"SELECT {','.join(selected)} FROM flow WHERE target=? ORDER BY updated_at DESC LIMIT 1",
                          (target,)).fetchone()
        if row is None:
            raise ValueError("Focused order is absent from the review registry")
        return {key: (row[key] if row[key] is not None else "") for key in selected}
    finally:
        con.close()


def _live_chat(target: str) -> dict:
    """Read the shared visible Chrome with the read-only chat helper."""
    import sys
    automation = Path(r"C:\Users\Administrator\browser-automation")
    reviews = automation / "reviews"
    sys.path.insert(0, str(reviews.resolve()))
    import dialog
    text = dialog._прочитать_чат(target)
    if not text.strip():
        return {"status": "unavailable", "page_status": "", "messages": [],
                "error": "chat-read returned no text; no reply or submission was attempted"}
    header = re.search(r"^=== заказ\s+\d+\s+\| статус:\s*(.*)$", text, re.M)
    messages = []
    pattern = re.compile(r"^\s*\[(МЫ|ЗАКАЗЧИК|СИСТЕМА)\s+([^\]]*)\]\s*(.*)$")
    for line in text.splitlines():
        match = pattern.match(line)
        if match:
            messages.append({"speaker": match.group(1), "time": match.group(2).strip(),
                             "text": match.group(3).strip()[:1000]})
    return {"status": "ok" if header else "unavailable",
            "page_status": header.group(1).strip() if header else "",
            "messages": messages[-8:], "error": "" if header else "chat page status was not confirmed"}


def read_only_status_chat_step(target: str, *, registry_path: Path = REGISTRY,
                               mode_path: Path = MODE, pause_path: Path = PAUSE,
                               history_path: Path | None = HISTORY, chat_reader=None) -> dict:
    """Take one read-only snapshot for the approved current focus order."""
    if not isinstance(target, str) or not re.fullmatch(r"\d{6,10}", target):
        raise ValueError("target must be an exact numeric Workzilla order id")
    mode = _json(mode_path)
    if mode.get("режим") != "chat":
        raise ValueError("Select chat mode before a manual chat step")
    if not _json(pause_path).get("вкл"):
        raise ValueError("Pause the automatic review contour before a manual step")

    flow = _flow_row(target, Path(registry_path))
    if flow.get("source") != "workzilla":
        raise ValueError("This isolated chat step currently supports Workzilla review orders only")

    reader = chat_reader or _live_chat
    try:
        chat = reader(target)
        if not isinstance(chat, dict):
            chat = {"status": "unavailable", "page_status": "", "messages": [],
                    "error": "chat reader returned an invalid result"}
    except Exception as exc:
        chat = {"status": "error", "page_status": "", "messages": [],
                "error": f"{type(exc).__name__}: {str(exc)[:180]}"}

    # Fence the result if an operator/supervisor changed mode while the chat was read.
    current_mode = _json(mode_path)
    if current_mode.get("режим") != "chat":
        raise ValueError("Mode changed during the read; discard this step result")
    if not _json(pause_path).get("вкл"):
        raise ValueError("Automatic review contour resumed during the read; discard this result")

    now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    result = {"ok": True, "step": "read_status_chat", "target": target, "at": now,
              "flow": flow, "chat": chat,
              "effects": {"database_write": False, "message_sent": False,
                          "offer_sent": False, "review_published": False},
              "next": "operator review; no next action was started"}
    event = {"at": now, "step": result["step"], "target": target,
             "flow_state": flow.get("state", ""), "exchange_status": flow.get("exchange_status", ""),
             "chat_status": chat.get("status", "unavailable"),
             "chat_message_count": len(chat.get("messages") or []), "read_only": True}
    if history_path is not None:
        history_path = Path(history_path)
        history_path.parent.mkdir(parents=True, exist_ok=True)
        with _HISTORY_LOCK:
            with history_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(event, ensure_ascii=False) + "\n")
    return result


def read_step_history(history_path: Path = HISTORY, limit: int = 100) -> list[dict]:
    """Return the latest isolated-step audit events without message contents."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
        raise ValueError("limit must be 1..500")
    path = Path(history_path)
    if not path.is_file():
        return []
    events = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]:
        try:
            event = json.loads(line)
        except Exception:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events
