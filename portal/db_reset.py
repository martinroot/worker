# -*- coding: utf-8 -*-
"""Полная очистка воронки заказов с JSON-бэкапом перед удалением.

Сохраняем фундамент: базу скиллов, профили/шаблоны, настройки.
Очищаем только данные воронки — чтобы перезапустить оценку с нуля.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pymysql

from app import DB

BACKUP_DIR = Path(__file__).with_name('backups')

# Воронка: заказы, черновики откликов, чаты/топики, следы попыток.
RESET_TABLES = (
    'market_projects', 'orders', 'market_bid_drafts', 'fabra_bids',
    'market_project_customers', 'marketplace_customers',
    'chat_messages', 'chat_topics',
    'order_profiles', 'profile_iterations',
    'profile_sessions', 'profile_session_messages',
    'profile_template_orders', 'profile_portfolio',
    'smoke_orders', 'smoke_results',
    'tasks', 'runs',
)


def _connect():
    return pymysql.connect(**DB, autocommit=True)


def backup() -> str:
    """Слить все очищаемые таблицы в JSON до удаления."""
    BACKUP_DIR.mkdir(exist_ok=True)
    conn = _connect()
    cur = conn.cursor(pymysql.cursors.DictCursor)
    data = {}
    for table in RESET_TABLES:
        try:
            cur.execute('SELECT * FROM `%s`' % table)
            data[table] = cur.fetchall()
        except Exception:
            data[table] = []
    conn.close()
    path = BACKUP_DIR / ('funnel_before_reset_%s.json' %
                         datetime.now().strftime('%Y%m%d_%H%M%S'))
    path.write_text(json.dumps(data, ensure_ascii=False, default=str, indent=1),
                    encoding='utf-8')
    return str(path)


def reset_funnel() -> dict:
    backup_path = backup()
    conn = _connect()
    # app.DB задаёт DictCursor глобально — берём обычный tuple-курсор явно.
    cur = conn.cursor(pymysql.cursors.Cursor)
    counts = {}
    cur.execute('SET FOREIGN_KEY_CHECKS=0')
    for table in RESET_TABLES:
        try:
            cur.execute('SELECT COUNT(*) FROM `%s`' % table)
            counts[table] = int(cur.fetchone()[0])
            cur.execute('DELETE FROM `%s`' % table)
        except Exception as exc:
            counts[table] = 'error: %s: %s' % (type(exc).__name__, str(exc)[:80])
    cur.execute('SET FOREIGN_KEY_CHECKS=1')
    conn.close()
    return {'ok': True, 'backup': backup_path, 'cleared': counts}
