# -*- coding: utf-8 -*-
"""One-shot read-only health check for reviews pipeline."""
from __future__ import annotations

import json
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pymysql

import app

FEED_LOG = Path("C:/Users/Administrator/browser-automation/feed-log.jsonl")
HEALTH_FILE = Path("C:/Users/Administrator/browser-automation/marketplace-health.json")


def feed_status(age_seconds: int) -> str:
    return "OK" if int(age_seconds) < 180 else "STALE"


def heartbeat_status(age_seconds: int) -> str:
    return "OK" if int(age_seconds) < 120 else "STALE"


def heartbeat_age() -> int:
    try:
        data = json.loads(HEALTH_FILE.read_text(encoding="utf-8"))
        ts = data["feeds"]["workzilla"]["last_ok"]
        seen = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return max(0, int((datetime.now(timezone.utc) - seen).total_seconds()))
    except Exception:
        return 10**9


def _get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))


def main() -> None:
    age = int(time.time() - FEED_LOG.stat().st_mtime) if FEED_LOG.exists() else 10**9
    hb_age = heartbeat_age()
    settings = _get_json("http://127.0.0.1:8701/api/mll2/settings")["настройки"]
    api = _get_json("http://127.0.0.1:8701/api/unified-orders?state=active")

    cfg = dict(app.DB)
    cfg.pop("cursorclass", None)
    conn = pymysql.connect(**cfg, cursorclass=pymysql.cursors.Cursor)
    cur = conn.cursor()
    cur.execute("SELECT status, COUNT(*) FROM market_projects GROUP BY status")
    statuses = dict(cur.fetchall())
    cur.execute(
        "SELECT COUNT(*) FROM market_projects "
        "WHERE status='ready' AND (title LIKE '%отзыв%' OR description LIKE '%отзыв%')"
    )
    review_ready = cur.fetchone()[0]
    conn.close()

    procs = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "(Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'bun.exe' -and $_.CommandLine -match 'parser.ts' } | Measure-Object).Count"],
        capture_output=True, text=True, timeout=20,
    ).stdout.strip()

    print("NOW", time.strftime("%Y-%m-%d %H:%M:%S"))
    print("HEARTBEAT_AGE_S", hb_age, heartbeat_status(hb_age))
    print("FEED_AGE_S", age, "(new cards only)")
    print("PARSER_PROCS", procs)
    print("MODEL", settings["model"], "MIN_SCORE", settings["min_score"])
    print("DB_STATUSES", json.dumps(statuses, ensure_ascii=False, sort_keys=True))
    print("REVIEW_READY", review_ready)
    print("API_COUNT", api.get("count"))


if __name__ == "__main__":
    main()
