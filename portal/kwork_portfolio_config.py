# -*- coding: utf-8 -*-
"""Справочник рубрик Kwork и валидация конфига загрузки портфолио."""
from __future__ import annotations

import json
from pathlib import Path

CATALOG = Path(__file__).with_name('kwork-portfolio-catalog.json')


def load_catalog() -> dict:
    return json.loads(CATALOG.read_text(encoding='utf-8'))['data']['additional']


def _categories() -> list[dict]:
    return load_catalog().get('categories') or []


def category_exists(cat_id: int) -> bool:
    return any(int(c['CATID']) == int(cat_id) for c in _categories())


def type_for(cat_id: int) -> str:
    for c in _categories():
        if int(c['CATID']) == int(cat_id):
            return str(c.get('portfolio_type') or 'none')
    return 'none'


def parent_for(cat_id: int) -> int | None:
    for c in _categories():
        if int(c['CATID']) == int(cat_id):
            return int(c['parent'])
    return None


def validate_job(job: dict) -> None:
    if not isinstance(job, dict):
        raise ValueError('job must be a dict')
    if not str(job.get('title') or '').strip():
        raise ValueError('title is required')
    cat = job.get('category_id')
    if cat is None or not category_exists(int(cat)):
        raise ValueError('unknown category_id: %s' % cat)
    files = job.get('files')
    if not isinstance(files, list) or not files:
        raise ValueError('at least one file is required')
