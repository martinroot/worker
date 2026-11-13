"""Read-only, source-neutral module health for the Worker.Skin portal.

Only local service reachability and a template count are exposed. No marketplace
sources, customer records, briefs, order IDs, titles, messages or raw errors are read.
"""
from __future__ import annotations

import json
import socket
import time
from urllib.request import urlopen

MODULE_LABELS = {
    "antidetect": "Рабочие профили",
    "sandbox": "Песочница проектов",
    "intake": "Приём проекта",
    "communication": "Общение",
    "dagi": "Библиотека Dagi",
    "orchestration": "Оркестрация",
    "delivery": "Сдача и доработки",
}


def _state(conditions: list[bool]) -> str:
    if conditions and all(conditions):
        return "online"
    if any(conditions):
        return "partial"
    return "offline"


def build_public_status(*, ports: dict[int, bool], template_count: int | None = None,
                        generated_at: str | None = None) -> dict:
    """Pure mapper: maps service probes to source-neutral modules and activity."""
    checked_at = generated_at or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    ports = ports or {}
    jobsy = bool(ports.get(8000))
    portal = bool(ports.get(8701))
    sandbox = bool(ports.get(8789))
    cdp = bool(ports.get(9222))
    dagi = bool(ports.get(8791))
    states = {
        "antidetect": "online" if ports.get(3001) else "offline",
        "sandbox": "online" if sandbox else "offline",
        "intake": _state([jobsy, portal]),
        "communication": _state([jobsy, cdp]),
        "dagi": "online" if dagi else "offline",
        "orchestration": _state([jobsy, portal, dagi]),
        "delivery": _state([sandbox, jobsy]),
    }
    modules = {
        key: {
            "label": MODULE_LABELS[key],
            "state": state,
            **({"template_count": template_count} if key == "dagi" else {}),
        }
        for key, state in states.items()
    }
    # A point-in-time health snapshot, not a fabricated job history.
    activity = [
        {"at": checked_at, "module": key, "label": MODULE_LABELS[key], "state": states[key]}
        for key in MODULE_LABELS
    ]
    return {"checked_at": checked_at, "modules": modules, "activity": activity}


def _tcp_open(port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def _template_count() -> int | None:
    try:
        with urlopen("http://127.0.0.1:8000/api/templates", timeout=0.5) as response:
            data = json.loads(response.read().decode("utf-8"))
        return len(data.get("templates") or []) if isinstance(data, dict) else None
    except Exception:
        return None


def public_status() -> dict:
    """Collect service health without querying or exposing customer/order data."""
    ports = {port: _tcp_open(port) for port in (3001, 8000, 8701, 8789, 8791, 9222)}
    return build_public_status(ports=ports, template_count=_template_count())
