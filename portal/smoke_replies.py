# -*- coding: utf-8 -*-
"""Smoke-прогон откликов на тестовых заказах из таблицы smoke_orders."""
from __future__ import annotations

import re

BANNED_MODELS = ('gpt-6.1-sol',)
RETELL_MARKERS = (
    'понял задачу:', 'задача понятна:', 'понял задачу как',
    'нужен ', 'нужна ', 'требуется ', 'заполню ', 'сделаю реферат',
)
GREETINGS = ('здравствуйте', 'добрый день', 'доброе утро', 'добрый вечер')
GENERATIVE = (
    'видео', 'рилс', 'ролик', 'клип', 'шортс', 'изображ', 'логотип',
    'дизайн', 'иллюстрац', 'музык', 'озвучк', 'голос', 'презентац',
    'картинк', 'постер', 'анимац', 'диктор',
)
# Фразы, выдающие модель/агента: рассуждения о себе, о наличии данных,
# о «приписывании» портфолио. Заказчику их показывать нельзя.
META_LEAK = (
    'в предоставленной информации', 'в предоставленных материалах',
    'в предоставленном', 'похожих работ нет', 'нет похожих',
    'не буду приписывать', 'приписывать себе', 'не приписываю',
    'в базе нет', 'нет в базе', 'у меня нет', 'не имею',
    'я — модель', 'я модель', 'как ии', 'как ai', 'искусственный интеллект',
    'проанализировал', 'проанализировала', 'вывод', 'сделал вывод',
)


def check_reply(text: str, description: str) -> list[str]:
    """Вернуть список проблем качества; пустой список — отклик годен."""
    t = str(text or '').strip()
    low = t.lower()
    desc = str(description or '').lower()
    issues: list[str] = []

    if len(t) < 20:
        issues.append('слишком короткий')
    if len(t) > 1200:
        issues.append('слишком длинный')
    if any(g in low[:40] for g in GREETINGS):
        issues.append('приветствие')
    if not low.startswith('понял задачу'):
        issues.append('нет стартовой фразы')
    if 'сделаю' not in low:
        issues.append('нет «Сделаю.»')
    if any(m in low for m in RETELL_MARKERS[:3]):
        issues.append('пересказ ТЗ')
    if re.search(r'понял задачу[:\s]+(нужен|нужна|сделаю|заполню|подготовлю)', low):
        issues.append('пересказ ТЗ')
    for phrase in META_LEAK:
        if phrase in low:
            issues.append('мета-рассуждение')
            break
    for model in BANNED_MODELS:
        if model in low:
            issues.append('запрещённая модель')
    if any(w in desc for w in GENERATIVE) and 'apimedia.live/portfolio/' not in low:
        issues.append('нет ссылки на портфолио')
    return issues
