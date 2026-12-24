# -*- coding: utf-8 -*-
"""Good/Bad labels from the Telegram feed, used by quality gate and scoring prompt."""
from __future__ import annotations

import datetime

TABLE = "feed_feedback"


def _db():
    import pymysql
    import app
    cfg = dict(app.DB)
    cfg.pop("cursorclass", None)
    c = pymysql.connect(**cfg, cursorclass=pymysql.cursors.DictCursor, autocommit=True)
    return c


def ensure_table():
    c = _db()
    try:
        with c.cursor() as cur:
            cur.execute(
                "CREATE TABLE IF NOT EXISTS %s ("
                "id BIGINT AUTO_INCREMENT PRIMARY KEY, "
                "source VARCHAR(64) NOT NULL, "
                "external_id VARCHAR(128) NOT NULL, "
                "label VARCHAR(8) NOT NULL, "
                "user_id BIGINT NULL, "
                "created_at DATETIME NOT NULL, "
                "INDEX idx_feed_feedback_card (source, external_id), "
                "INDEX idx_feed_feedback_label (label, created_at)"
                ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4" % TABLE
            )
    finally:
        c.close()


def сохранить(source: str, external_id: str, label: str, user_id=None) -> bool:
    label = str(label or "").strip().lower()
    if label not in ("good", "bad"):
        return False
    ensure_table()
    c = _db()
    try:
        with c.cursor() as cur:
            cur.execute(
                "INSERT INTO %s (source,external_id,label,user_id,created_at) "
                "VALUES (%%s,%%s,%%s,%%s,%%s)" % TABLE,
                (str(source)[:64], str(external_id)[:128], label,
                 user_id, datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
        return True
    finally:
        c.close()


def примеры(limit: int = 8) -> tuple[list, list]:
    """Recent labelled cards with title/description for prompt + similarity."""
    try:
        ensure_table()
        c = _db()
        out = {"good": [], "bad": []}
        try:
            with c.cursor() as cur:
                cur.execute(
                    "SELECT label,source,external_id FROM %s "
                    "WHERE label IN ('good','bad') ORDER BY id DESC LIMIT %%s" % TABLE,
                    (int(limit) * 3,),
                )
                feedback_rows = cur.fetchall()
                for row in feedback_rows:
                    key = row.get("label")
                    if key not in out or len(out[key]) >= limit:
                        continue
                    cur.execute(
                        "SELECT title,description FROM market_projects "
                        "WHERE external_id=%s ORDER BY id DESC LIMIT 1",
                        (row.get("external_id") or "",),
                    )
                    card = cur.fetchone() or {}
                    if card.get("title"):
                        out[key].append({"title": card.get("title") or "",
                                         "description": card.get("description") or ""})
        finally:
            c.close()
        return out["good"], out["bad"]
    except Exception:
        return [], []
