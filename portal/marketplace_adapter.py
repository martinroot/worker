# -*- coding: utf-8 -*-
"""Единый интерфейс заказов и оформления для всех активных бирж.

Одна точка правды: source → название, URL проекта, URL отклика, кнопки,
шаги потока. Карточка в ТГ и портал используют только этот слой, чтобы
4 биржи вели себя одинаково.

Активные биржи берутся из mll_settings.json → «биржи» (именно они включены
владельцем);legacy-имена из внешнего конфига тоже понимаются.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

FALLBACK_ACTIVE = ('workzilla', 'kwork', 'fl', 'freelance_ru')

# source → (хост/шаблон проекта, шаблон отклика)
_MARKETS = {
    'workzilla': (
        'https://client.work-zilla.com/freelancer/{id}',
        'https://client.work-zilla.com/freelancer/{id}?from=detail',
    ),
    'kwork': (
        'https://kwork.ru/projects/{id}',
        'https://kwork.ru/new_offer?project={id}',
    ),
    'fl': (
        'https://www.fl.ru/projects/{id}/',
        'https://www.fl.ru/projects/{id}/',
    ),
    'freelance_ru': (
        'https://freelance.ru/project/{id}/',
        'https://freelance.ru/project/{id}/',
    ),
    'insolvo': (
        'https://insolvo.com/freelancer-jobs/{id}',
        'https://insolvo.com/projects/{id}',
    ),
    'profi_ru': (
        'https://profi.ru/projects/{id}',
        'https://profi.ru/projects/{id}',
    ),
    'sandbox': ('', ''),
}

_FLOW = ['Взять', 'Каталог', 'Выполнение', 'Закрыть', 'Техника']


def marketplace_name(source) -> str:
    from marketplace_names import marketplace_name as _name
    return _name(source)


def active_markets() -> list[str]:
    """Биржи, реально включённые владельцем в настройках."""
    try:
        p = Path(__file__).parent / 'mll_settings.json'
        d = json.loads(p.read_text(encoding='utf-8'))
        raw = d.get('биржи') or {}
        active = [k for k, v in raw.items() if v]
        if active:
            return active
    except Exception:
        pass
    return list(FALLBACK_ACTIVE)


def _clean_id(external_id) -> str | None:
    m = re.fullmatch(r'(?:WZ-|KW-|FL-|IN-)?([0-9]+)', str(external_id or '').strip(), re.I)
    return m.group(1) if m else None


def unify(order: dict) -> dict:
    """Привести заказ любой биржи к одному виду."""
    source = str(order.get('source') or '').lower().strip()
    eid = str(order.get('external_id') or '').strip()
    pid = _clean_id(eid)
    project, apply = _MARKETS.get(source, ('', ''))
    fmt = lambda t: t.format(id=pid) if (t and pid) else ''
    return {
        'market': source,
        'market_name': marketplace_name(source),
        'external_id': eid,
        'project_id': pid,
        'id_for_button': pid or eid,
        'title': str(order.get('title') or ''),
        'description': str(order.get('description') or ''),
        'price': order.get('price'),
        'url': fmt(project),
        'apply_url': fmt(apply),
        'supported': source in _MARKETS,
    }


def flow_steps(source=None) -> list[str]:
    """Одинаковый пользовательский поток для всех бирж."""
    return list(_FLOW)


def notification_keyboard(order: dict) -> dict:
    """Единая клавиатура карточки заказа: 5 шагов, все callback'ы ≤64 байт."""
    card = unify(order)
    pk = str(order.get('id') or '')
    src = card['market']
    rows = [
        [{'text': '📂 Заказы', 'callback_data': 'menu:orders'}],
        [{'text': '🤖 Каталог агентов', 'callback_data': 'agents:catalog'}],
        [{'text': '▶️ Взять в работу', 'callback_data': 'take:' + pk}],
        [{'text': '⚙️ Выполнение', 'callback_data': f'handoff:{src}:{card["id_for_button"]}'}],
        [{'text': '✅ Закрыть заказ', 'callback_data': 'order:close:' + pk}],
        [{'text': '🔧 Техника заказа', 'callback_data': 'order:tech:' + pk}],
    ]
    return {'inline_keyboard': rows}


def card_text(order: dict) -> str:
    """Единый текст карточки с указанием биржи и цены."""
    c = unify(order)
    price = c['price']
    price_txt = f'💰 {price} ₽' if price not in (None, '') else ''
    return ('🎯 <b>%s</b>\n%s · %s %s\n\n%s'
            % (c['title'][:120], c['market_name'], c['external_id'],
               price_txt, c['description'][:300]))
