# -*- coding: utf-8 -*-
"""Контракт AJAX-ленты Workzilla: эндпоинт, группы, нормализация карточки."""
from __future__ import annotations

from pathlib import Path

FEED_ENDPOINT = '/api/order/v6/list/open?hideInsolvoOrders=false'
PARSER_TS = Path(r'C:\Users\Administrator\browser-automation\parser.ts')


def parser_has_reload() -> bool:
    """True, если в parser.ts остался вызов wz.reload (лента дёргается целиком)."""
    try:
        s = PARSER_TS.read_text(encoding='utf-8')
    except OSError:
        return False
    # Нас интересует ТОЛЬКО лента Workzilla; sandbox/kwork легитимно релоадятся.
    return 'await wz.reload(' in s


def flatten(data: dict) -> list:
    """Схлопываем группы ответа (interesting/other/...) в плоский список."""
    if not isinstance(data, dict):
        return []
    out = []
    for value in data.values():
        if isinstance(value, list):
            out.extend(x for x in value if isinstance(x, dict))
    return out


def normalize(item: dict) -> dict:
    """Приводим AJAX-заказ к виду снять_wz (id/title/price/time/description)."""
    return {
        'id': str(item.get('id') or ''),
        'title': str(item.get('subject') or '')[:500],
        'price': item.get('price') or 0,
        'time': str(item.get('modified') or ''),
        'description': str(item.get('description') or '')[:6000],
        'files': item.get('files') or [],
    }
