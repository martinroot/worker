# -*- coding: utf-8 -*-
"""Реестр стека экспертизы — передаётся оценщику откликов.

Не выдумываем опыт: модель может называть ТОЛЬКО то, что есть в этом списке.
Стек подбирается по задаче, чтобы отклик звучал как факт («Работаю с…»),
а не как обещание.
"""
from __future__ import annotations

import re

CATEGORIES = {
    'изображения': [
        'Nano Banana 2 Pro', 'Seedream 5 Pro', 'GPT Image 2.5', 'Midjourney 8.2',
        'StableDiffusion', 'Recraft V4 / V4.1 / V3 Vector', 'Ideogram Vector 1.0',
        'QuiverAI', 'Ideogram 4.5',
    ],
    'видео': [
        'Seedance', 'Kling AI', 'HeyGen', 'Google Veo 3.1', 'Runway Aleph',
        'Happy Horse', 'Gemini Omni', 'Sora 2',
    ],
    'музыка': ['Suno V6', 'Mureka AI', 'Lyria 3'],
    'текст': [
        'GPT 6 Astra', 'Claude Fable 5.1', 'Perplexity', 'YandexGPT', 'Meta', 'Gemini',
    ],
    'озвучка': ['Eleven Labs', 'Whisper Voices'],
    'кодинг': [
        'hy4-flash', 'gpt-6-luna', 'deepseek-v4.1-flash', 'glm-5.3-flash',
        'claude-opus-5.5', 'step-5-preview', 'mimo-v2.6-flash',
        'minimax-m3.1-flash', 'kimi-k3.1-pro', 'gpt-6.1-sol',
    ],
}

# Ключевые слова → категории. Порядок имеет значение: сначала узкие категории.
_KEYWORDS = {
    'кодинг': ('код', 'парсер', 'скрипт', 'автоматизац', 'python', 'api', 'бота',
               'разработ', 'сайт', 'wordpress', 'integrat', 'crm', 'telegram'),
    'видео': ('видео', 'шортс', 'рилс', 'rils', 'ролик', 'reel', 'montage', 'монтаж', 'sora', 'veo'),
    'изображения': ('логотип', 'вектор', 'брендбук', 'фирменн', 'изображ', 'картинк',
                    'фото', 'ретуш', 'генерац', 'design', 'дизайн', 'постер'),
    'музыка': ('музык', 'трек', 'песн', 'suno', 'аудио-дорожк'),
    'озвучка': ('озвучк', 'голос', 'диктор', 'tts', 'subtitl', 'субтитр'),
    'текст': ('текст', 'стать', 'описани', 'копирайт', 'перевод', 'пост', 'тз'),
}

_ALL = [m for models in CATEGORIES.values() for m in models]

# Портфолио: обязательные ссылки по категориям генеративных работ.
PORTFOLIO_URLS = {
    'изображения': 'https://apimedia.live/portfolio/image/',
    'видео': 'https://apimedia.live/portfolio/video/',
    'музыка': 'https://apimedia.live/portfolio/music/',
    'озвучка': 'https://apimedia.live/portfolio/voice/',
}


def relevant(description: str, limit: int = 10) -> list[str]:
    """Модели из реестра, релевантные ТЗ заказа."""
    text = str(description or '').lower()
    picked = []
    # Узкие упоминания в ТЗ имеют приоритет над общим списком категории.
    priority = [
        (('вектор', 'логотип', 'брендбук'), ['Recraft V4 / V4.1 / V3 Vector',
                                             'Ideogram Vector 1.0']),
        (('claude', 'opus', 'сложн', 'архитектур'), ['claude-opus-5.5']),
        (('аудио', 'озвучк', 'голос'), ['Eleven Labs', 'Whisper Voices']),
    ]
    for words, models in priority:
        if any(w in text for w in words):
            picked.extend(models)
    for cat, words in _KEYWORDS.items():
        if any(w in text for w in words):
            picked.extend(CATEGORIES[cat][:6])
    seen, out = set(), []
    for m in picked[:limit]:
        if m not in seen:
            seen.add(m)
            out.append(m)
    # Если ТЗ пустое/непонятное — показываем базовый стек кодинга (универсальный)
    return out or CATEGORIES['кодинг'][:limit]


def enforce_reply_link(text: str, description: str) -> str:
    """Гарантировать ХОТЯ БЫ ОДНУ ссылку, если названа экспертиза.

    Модель нестабильно выполняет obligatory-правило. Промпт по-прежнему
    отдаёт весь стек на откуп; здесь только страховка результата.
    """
    out = str(text or '').strip()
    low = str(description or '').lower()
    if 'Портфолио:' in out and 'apimedia.live' in out:
        return out
    import portfolio_catalog
    hints = {
        'видео': ('видео', 'рилс', 'ролик', 'клип', 'шортс', 'montage'),
        'изображения': ('логотип', 'дизайн', 'иллюстрац', 'презентац', 'картинк', 'изображ', 'брошюр'),
        'музыка': ('музык', 'трек', 'песн', 'suno'),
        'озвучка': ('озвучк', 'голос', 'диктор', 'озвучить'),
    }
    for group, words in hints.items():
        if any(w in low for w in words):
            for url, theme, count, g in portfolio_catalog.PORTFOLIO_ITEMS:
                if g == group and (theme.lower() in low or group == 'изображения' and 'презентац' in low):
                    out += chr(10) + 'Портфолио: ' + url
                    return out
            # fallback на любую подкатегорию группы
            for url, theme, count, g in portfolio_catalog.PORTFOLIO_ITEMS:
                if g == group:
                    out += chr(10) + 'Портфолио: ' + url
                    return out
    return out


def prompt_block(description: str = '') -> str:
    """Весь реестр + весь каталог портфолио — модель выбирает по смыслу сама."""
    parts = ['РЕЕСТР ИНСТРУМЕНТОВ И МОДЕЛЕЙ (выбери 2–3 по контексту заказа, '
             'назови через запятую как факт «Работаю с X, Y, Z» — готовый агентский '
             'автоматизированный комбайн под запрос, остальные не упоминай):']
    for cat, models in CATEGORIES.items():
        parts.append('• %s: %s' % (cat, ', '.join(models)))
    parts.append('')
    import portfolio_catalog
    parts.append(portfolio_catalog.catalog_block())
    parts.append('')
    parts.append('Ориентируйся по контексту и синонимам, а не по точным словам ТЗ. '
                 'Факты и экспертизу — одним предложением, без обещаний сроков и цены.')
    return '\n'.join(parts)
