# -*- coding: utf-8 -*-
"""Единые тайминги конвейера:выпуск → оценка ≤60 секунд.

Все задержки собраны в одном месте, чтобы ускорение не требовало правок
в четырёх файлах. Парсер читает PARSER_STEP_MS из env (fallback — наш лимит).
"""
from __future__ import annotations

import os

TIMING = {
    'parser_ms': 10_000,   # как часто снимаем Workzilla (было 30_000)
    'details_s': 10,       # этап 2: ТЗ + файлы (было 60)
    'mll1_s': 10,          # чёрный/белый список (было 60)
    'mll2_s': 10,          # оценка 0-100 (было 60, теперь триггер по новой записи)
}


def parser_step_ms(env: dict | None = None) -> int:
    """Шаг парсера: env может ускорить, но не медленнее лимита."""
    src = env if env is not None else os.environ
    try:
        val = int(src.get('PARSER_STEP_MS') or TIMING['parser_ms'])
    except (TypeError, ValueError):
        val = TIMING['parser_ms']
    return max(1000, min(TIMING['parser_ms'], val))


def worst_case_seconds() -> int:
    """Худший случай: последовательно все четыре задержки."""
    return (TIMING['parser_ms'] / 1000 + TIMING['details_s']
            + TIMING['mll1_s'] + TIMING['mll2_s'])
