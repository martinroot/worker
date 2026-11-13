"""Уборка вкладок Workzilla в общем Chrome.

Владелец (23.10): «бот хаотично перебирает вкладки, режим исполнения с
открытой 1-й вкладкой по заказу не срабатывает». Причина: читатели
(task_status/chat-read/wz-msg) открывают вкладку задания и она остаётся.

Правило: в режиме execute остаётся ТОЛЬКО вкладка фокус-заказа (mode.json),
в остальных режимах — вкладки Workzilla закрываются все, кроме portal.
Вкладки чужих доменов и about:blank не трогаем.

Запуск:  python tabs_cleanup.py [--dry-run]
"""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

CDP = "http://127.0.0.1:9222"
MODE = Path(r"C:\Users\Administrator\browser-automation\reviews\data\mode.json")
WZ = "work-zilla.com"


def фокус() -> str:
    try:
        return (json.loads(MODE.read_text(encoding="utf-8")) or {}).get("фокус", "") or ""
    except Exception:
        return ""


def режим() -> str:
    try:
        return (json.loads(MODE.read_text(encoding="utf-8")) or {}).get("режим", "") or ""
    except Exception:
        return ""


def вкладки() -> list[dict]:
    with urllib.request.urlopen(f"{CDP}/json/list", timeout=8) as r:
        return json.loads(r.read().decode())


def закрыть(вкладка_id: str) -> bool:
    try:
        with urllib.request.urlopen(f"{CDP}/json/close/{вкладка_id}", timeout=8) as r:
            return r.status == 200 and (r.read() or b"true") != b"false"
    except Exception:
        return False


def главная() -> dict:
    режим_ = режим()
    цель = фокус()
    все = вкладки()
    страницы = [t for t in все if t.get("type") == "page"]
    wz = [t for t in страницы if WZ in (t.get("url") or "")]
    # что оставить: в execute — только вкладку фокус-заказа; иначе ни одной
    оставить = []
    for t in wz:
        url = t.get("url") or ""
        if режим_ == "execute" and цель and f"/{цель}" in url:
            оставить.append(t)
    закрыть_их = [t for t in wz if t not in оставить]
    dry = "--dry-run" in sys.argv
    закрыто = 0
    if not dry:
        for t in закрыть_их:
            if закрыть(t.get("id", "")):
                закрыто += 1
    return {
        "режим": режим_ or "?",
        "фокус": цель or "—",
        "всего_страниц": len(страницы),
        "workzilla": len(wz),
        "оставлено": len(оставить),
        "к_закрытию": len(закрыть_их),
        "закрыто": закрыто,
        "dry_run": dry,
        "оставленные": [ (t.get("url") or "")[:90] for t in оставить ],
        "закрытые": [ (t.get("url") or "")[:70] for t in закрыть_их[:12] ],
    }


if __name__ == "__main__":
    print(json.dumps(главная(), ensure_ascii=False, indent=1))