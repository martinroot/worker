"""Каталог портфолио apimedia.live: все подкатегории передаются оценщику."""
from __future__ import annotations

# (URL, тематика, количество работ) — как прислал владелец.
PORTFOLIO_ITEMS = [
    ('https://apimedia.live/portfolio/image/face/', 'С лицом', 120, 'изображения'),
    ('https://apimedia.live/portfolio/image/animals/', 'Животные', 30, 'изображения'),
    ('https://apimedia.live/portfolio/image/art/', 'Искусство и иллюстрации', 64, 'изображения'),
    ('https://apimedia.live/portfolio/image/cinema/', 'Кино и экшен', 6, 'изображения'),
    ('https://apimedia.live/portfolio/image/fashion/', 'Мода', 79, 'изображения'),
    ('https://apimedia.live/portfolio/image/portrait/', 'Портреты', 140, 'изображения'),
    ('https://apimedia.live/portfolio/image/ads/', 'Реклама', 40, 'изображения'),
    ('https://apimedia.live/portfolio/image/nature/', 'Природа', 32, 'изображения'),
    ('https://apimedia.live/portfolio/image/holiday/', 'Праздники', 37, 'изображения'),
    ('https://apimedia.live/portfolio/image/fantasy/', 'Фэнтези', 19, 'изображения'),
    ('https://apimedia.live/portfolio/image/humor/', 'Юмор', 13, 'изображения'),
    ('https://apimedia.live/portfolio/image/infograph/', 'Инфографика', 27, 'изображения'),
    ('https://apimedia.live/portfolio/image/food/', 'Еда', 10, 'изображения'),

    ('https://apimedia.live/portfolio/video/ads/', 'Реклама', 26, 'видео'),
    ('https://apimedia.live/portfolio/video/animals/', 'Животные', 52, 'видео'),
    ('https://apimedia.live/portfolio/video/art/', 'Искусство и иллюстрации', 12, 'видео'),
    ('https://apimedia.live/portfolio/video/cinema/', 'Кино и экшен', 100, 'видео'),
    ('https://apimedia.live/portfolio/video/face/', 'С лицом', 286, 'видео'),
    ('https://apimedia.live/portfolio/video/fashion/', 'Мода', 108, 'видео'),
    ('https://apimedia.live/portfolio/video/fantasy/', 'Фэнтези', 22, 'видео'),
    ('https://apimedia.live/portfolio/video/food/', 'Еда', 5, 'видео'),
    ('https://apimedia.live/portfolio/video/holiday/', 'Праздники', 40, 'видео'),
    ('https://apimedia.live/portfolio/video/humor/', 'Юмор', 51, 'видео'),
    ('https://apimedia.live/portfolio/video/nature/', 'Природа', 32, 'видео'),
    ('https://apimedia.live/portfolio/video/portrait/', 'Портреты', 99, 'видео'),

    ('https://apimedia.live/portfolio/music/animals/', 'Животные', 3, 'музыка'),
    ('https://apimedia.live/portfolio/music/art/', 'Искусство и иллюстрации', 2, 'музыка'),
    ('https://apimedia.live/portfolio/music/cinema/', 'Кино и экшен', 3, 'музыка'),
    ('https://apimedia.live/portfolio/music/fantasy/', 'Фэнтези', 2, 'музыка'),
    ('https://apimedia.live/portfolio/music/food/', 'Еда', 1, 'музыка'),
    ('https://apimedia.live/portfolio/music/holiday/', 'Праздники', 1, 'музыка'),
    ('https://apimedia.live/portfolio/music/humor/', 'Юмор', 1, 'музыка'),
    ('https://apimedia.live/portfolio/music/nature/', 'Природа', 2, 'музыка'),
    ('https://apimedia.live/portfolio/music/portrait/', 'Портреты', 1, 'музыка'),

    ('https://apimedia.live/portfolio/voice/ads/', 'Реклама', 1, 'озвучка'),
    ('https://apimedia.live/portfolio/voice/art/', 'Искусство и иллюстрации', 1, 'озвучка'),
    ('https://apimedia.live/portfolio/voice/cinema/', 'Кино и экшен', 1, 'озвучка'),
    ('https://apimedia.live/portfolio/voice/fashion/', 'Мода', 1, 'озвучка'),
    ('https://apimedia.live/portfolio/voice/infograph/', 'Инфографика', 1, 'озвучка'),
]

# Обратная совместимость: базовые категории.
BASE_URLS = {
    'изображения': 'https://apimedia.live/portfolio/image/',
    'видео': 'https://apimedia.live/portfolio/video/',
    'музыка': 'https://apimedia.live/portfolio/music/',
    'озвучка': 'https://apimedia.live/portfolio/voice/',
}


def catalog_block() -> str:
    """Весь каталог для промпта — модель выбирает подкатегорию по смыслу."""
    lines = ['ПОРТФОЛИО (выбери 1–2 ПОДХОДЯЩИЕ подкатегории по смыслу заказа):']
    current = None
    for url, theme, count, group in PORTFOLIO_ITEMS:
        if group != current:
            lines.append('• %s:' % group)
            current = group
        lines.append('  %s — %s (%d)' % (theme, url, count))
    return '\n'.join(lines)
