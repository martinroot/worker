# -*- coding: utf-8 -*-
"""Backup and delete review cards only. Safe to re-run."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pymysql

import app

FEED_LOG = Path("C:/Users/Administrator/browser-automation/feed-log.jsonl")
BACKUPS = Path(__file__).resolve().parent / "backups"
REVIEW_MARKERS = (
    "отзыв", "отзывы", "рейтинг", "оценка организации", "оценка на сайте",
)


def отзывные_ids(rows: list[dict]) -> list[int]:
    ids = []
    for row in rows or []:
        text = f"{row.get('title') or ''} {row.get('description') or ''}".lower()
        if any(marker in text for marker in REVIEW_MARKERS):
            ids.append(int(row["id"]))
    return ids


def main() -> None:
    cfg = dict(app.DB)
    cfg.pop("cursorclass", None)
    conn = pymysql.connect(**cfg, autocommit=True,
                           cursorclass=pymysql.cursors.DictCursor)
    cur = conn.cursor()
    cur.execute(
        "SELECT id, external_id, order_number, title, description, status, analysis_json "
        "FROM market_projects"
    )
    rows = list(cur.fetchall())
    ids = отзывные_ids(rows)

    stamp = time.strftime("%Y%m%d_%H%M%S")
    BACKUPS.mkdir(parents=True, exist_ok=True)
    backup = BACKUPS / f"reviews_{stamp}.json"
    backup.write_text(
        json.dumps({"ts": stamp, "deleted_ids": ids, "rows": rows},
                   ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    if FEED_LOG.exists():
        shutil.copy2(FEED_LOG, BACKUPS / f"feed_{stamp}.jsonl")
        FEED_LOG.write_text("", encoding="utf-8")

    if ids:
        placeholders = ",".join(["%s"] * len(ids))
        cur.execute(
            f"DELETE FROM market_bid_drafts WHERE market_project_id IN ({placeholders})",
            ids,
        )
        numbers = sorted({
            str(r["order_number"]) for r in rows
            if int(r["id"]) in set(ids) and r.get("order_number")
        })
        if numbers:
            ph = ",".join(["%s"] * len(numbers))
            cur.execute(f"DELETE FROM orders WHERE number IN ({ph})", numbers)
        cur.execute(f"DELETE FROM market_projects WHERE id IN ({placeholders})", ids)

    print(json.dumps({
        "ok": True,
        "deleted_projects": len(ids),
        "backup": str(backup),
        "feed_cleared": FEED_LOG.exists(),
    }, ensure_ascii=False))
    conn.close()


if __name__ == "__main__":
    main()
