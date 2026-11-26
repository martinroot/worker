# -*- coding: utf-8 -*-
"""Выборки для меню бота: открытые заказы, в работе, история.

Владелец: «Открытые заказы с пагинацией. И в работе заказы… просмотр истории
заказов».

Всё в одном месте, чтобы SQL можно было проверить тестом и не разносить
условия_status по трём функциям.
"""
from __future__ import annotations

import copy

#: Открытые = прошли фильтр, ещё не взяты в работу. Никакого black/dublicate.
OPEN_SQL = """
SELECT id, external_id, source, title, price, analysis_json
FROM market_projects
WHERE status IN ('white','ready')
ORDER BY id DESC
LIMIT %s OFFSET %s
"""

#: В работе = уже взята в работу / запущена / ожидает сдачи.
WORK_SQL = """
SELECT id, external_id, source, title, price, analysis_json, updated_at
FROM market_projects
WHERE status IN ('active','running','dispatched','needinfo','queued','waiting')
ORDER BY updated_at DESC
LIMIT 50
"""

#: История = всё, что доведено до сдачи/закрытия.
HISTORY_SQL = """
SELECT id, external_id, source, title, price, analysis_json, updated_at
FROM market_projects
WHERE status IN ('done','closed','paid','failed','blocked')
ORDER BY updated_at DESC
LIMIT 30
"""


def _rows(sql: str, args=()) -> list:
    import pymysql
    from app import DB
    cfg = copy.copy(DB)
    cfg.setdefault("cursorclass", pymysql.cursors.DictCursor)
    conn = pymysql.connect(**cfg)
    try:
        cur = conn.cursor()
        cur.execute(sql, args)
        return [dict(r) for r in cur.fetchall()]
    except Exception:
        return []
    finally:
        conn.close()


def open_orders(offset: int = 0, limit: int = 5) -> list:
    return _rows(OPEN_SQL, (int(limit), int(offset)))


def work_orders() -> list:
    return _rows(WORK_SQL)


def history_orders() -> list:
    return _rows(HISTORY_SQL)


def count_open() -> int:
    import pymysql
    from app import DB
    cfg = copy.copy(DB)
    cfg.setdefault("cursorclass", pymysql.cursors.DictCursor)
    conn = pymysql.connect(**cfg)
    try:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) c FROM market_projects "
                    "WHERE status IN ('white','ready')")
        return int((cur.fetchone() or {}).get("c") or 0)
    except Exception:
        return 0
    finally:
        conn.close()


def mark_in_work(order_id) -> bool:
    """Помечает заказ «в работе» при взятии в работу."""
    import pymysql
    from app import DB
    cfg = copy.copy(DB)
    cfg.setdefault("cursorclass", pymysql.cursors.DictCursor)
    conn = pymysql.connect(**cfg)
    try:
        cur = conn.cursor()
        cur.execute("UPDATE market_projects SET status='active' WHERE id=%s",
                    (int(order_id),))
        conn.commit()
        return cur.rowcount > 0
    except Exception:
        return False
    finally:
        conn.close()


def mark_done(order_id) -> bool:
    """Сдача заказа: уходит в историю."""
    import pymysql
    from app import DB
    cfg = copy.copy(DB)
    cfg.setdefault("cursorclass", pymysql.cursors.DictCursor)
    conn = pymysql.connect(**cfg)
    try:
        cur = conn.cursor()
        cur.execute("UPDATE market_projects SET status='done' WHERE id=%s",
                    (int(order_id),))
        conn.commit()
        return cur.rowcount > 0
    except Exception:
        return False
    finally:
        conn.close()
