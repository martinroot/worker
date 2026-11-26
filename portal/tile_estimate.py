"""Deterministic quantity takeoff for a simple rectangular tile surface."""
from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation, ROUND_CEILING

_PAIR = re.compile(
    r"(?P<a>\d+(?:[.,]\d+)?)\s*[x×х*]\s*(?P<b>\d+(?:[.,]\d+)?)\s*"
    r"(?P<unit>мм|миллимет(?:р|ра|ров)?|см|сантиметр(?:а|ов)?|м|метр(?:а|ов)?)(?![а-яёa-z])",
    re.IGNORECASE,
)
_TILE_WORD = re.compile(r"плитк|керамогранит|кафель", re.IGNORECASE)
_SURFACE_WORD = re.compile(r"помещ|комнат|поверхн|стен|стена|пол|ванн|кухн|фартук", re.IGNORECASE)
_PRICE = re.compile(
    r"(?P<price>\d[\d\s]*(?:[.,]\d{1,2})?)\s*(?:₽|руб(?:лей|ля|ль)?\.?)\s*(?:/\s*|за\s*)"
    r"(?P<unit>м²|м2|кв\.?\s*м|шт\.?|штуку|плитку)(?![а-яёa-z0-9])",
    re.IGNORECASE,
)


def _decimal(raw: str) -> Decimal:
    return Decimal(raw.replace(",", "."))


def _to_mm(value: Decimal, unit: str) -> Decimal:
    u = unit.lower()
    if u.startswith(("мм", "миллиметр")):
        return value
    if u.startswith(("см", "сантиметр")):
        return value * 10
    if u.startswith(("м", "метр")):
        return value * 1000


def _fmt(value: Decimal, places: int = 2) -> str:
    quant = Decimal(1).scaleb(-places)
    out = format(value.quantize(quant).normalize(), "f")
    return out.replace(".", ",")


def _money(value: Decimal) -> str:
    return f"{int(value):,}".replace(",", " ")


def calculate(description: str, waste_percent: int = 10, grout_mm: Decimal = Decimal("2")) -> dict:
    """Calculate one or more explicitly dimensioned rectangular surfaces.

    Example: «Пол 4×3 м, стены 2,5×2,4 м, плитка 60×60 см».
    A photo may be a visual reference, but cannot replace measured dimensions.
    """
    matches = list(_PAIR.finditer(description or ""))
    if len(matches) < 2:
        return {
            "ok": False,
            "missing": ["размеры поверхности и размер плитки с единицами измерения"],
            "question": (
                "Расчёт по изображению не выполняется. Напишите размеры поверхности и плитки, "
                "например: «пол 4×3 м, плитка 60×60 см». Для нескольких поверхностей укажите "
                "каждую отдельно: «пол 4×3 м, стены 2,5×2,4 м, плитка 60×60 см»."
            ),
        }

    surfaces = []
    tile = None
    unlabelled = []
    for match in matches:
        before = description[max(0, match.start() - 60):match.start()]
        tile_positions = [m.start() for m in _TILE_WORD.finditer(before)]
        surface_positions = [m.start() for m in _SURFACE_WORD.finditer(before)]
        last_tile = max(tile_positions, default=-1)
        last_surface = max(surface_positions, default=-1)
        if last_tile > last_surface:
            tile = match
        elif last_surface >= 0:
            surfaces.append(match)
        else:
            unlabelled.append(match)

    # Concise format: first pair is the surface, second is the tile size.
    if not surfaces and not tile and len(matches) == 2:
        surfaces, tile = [matches[0]], matches[1]
    elif not surfaces and tile and len(matches) == 2:
        surfaces = [m for m in matches if m is not tile]
    elif surfaces and tile is None and unlabelled:
        tile = unlabelled[-1]
    elif tile and not surfaces and unlabelled:
        surfaces = unlabelled

    if not surfaces or tile is None:
        return {
            "ok": False,
            "missing": ["отдельно обозначенные размеры поверхности и плитки"],
            "question": "Уточните размеры: отметьте «пол/стена/поверхность» и «плитка», добавьте единицы (м, см или мм).",
        }

    try:
        tile_a = _to_mm(_decimal(tile.group("a")), tile.group("unit"))
        tile_b = _to_mm(_decimal(tile.group("b")), tile.group("unit"))
        dimensions = [
            (_to_mm(_decimal(m.group("a")), m.group("unit")),
             _to_mm(_decimal(m.group("b")), m.group("unit")))
            for m in surfaces
        ]
    except InvalidOperation:
        return {"ok": False, "missing": ["числовые размеры"], "question": "Пришлите размеры числами, например: пол 4×3 м, плитка 60×60 см."}

    if min(tile_a, tile_b, *(v for pair in dimensions for v in pair)) <= 0:
        return {"ok": False, "missing": ["положительные размеры"], "question": "Размеры должны быть больше нуля. Проверьте исходные числа и единицы."}
    if max(tile_a, tile_b) > 10000 or max(v for pair in dimensions for v in pair) > 100000:
        return {"ok": False, "missing": ["проверка единиц измерения"], "question": "Проверьте единицы: поверхности обычно указывают в метрах, плитку — в сантиметрах или миллиметрах."}

    tile_area_m2 = (tile_a / 1000) * (tile_b / 1000)
    total_area = Decimal("0")
    total_pieces = 0
    rows_cols = []
    lines = []

    def axis(mm: Decimal, tile_mm: Decimal) -> tuple[int, Decimal]:
        pitch = tile_mm + grout_mm
        count = max(1, math.ceil(float((mm + grout_mm) / pitch)))
        if count == 1:
            edge = mm
        else:
            edge = (mm - (count - 2) * tile_mm - (count - 1) * grout_mm) / 2
        return count, edge

    for index, (length_mm, width_mm) in enumerate(dimensions, 1):
        area = (length_mm / 1000) * (width_mm / 1000)
        cols, cut_x = axis(length_mm, tile_a)
        rows, cut_y = axis(width_mm, tile_b)
        pieces = cols * rows
        total_area += area
        total_pieces += pieces
        rows_cols.append((rows, cols))
        lines.append(
            f"• Поверхность {index}: {_fmt(length_mm / 1000)}×{_fmt(width_mm / 1000)} м = "
            f"{_fmt(area)} м²; сетка {cols}×{rows}, краевые подрезки ориентировочно "
            f"по {_fmt(cut_x)} мм и {_fmt(cut_y)} мм на противоположных сторонах."
        )

    area_only = math.ceil(float(total_area / tile_area_m2))
    tile_count = max(total_pieces, area_only)
    needed = math.ceil(tile_count * (100 + waste_percent) / 100)
    price_match = _PRICE.search(description or "")
    cost_line = ""
    material_total = None
    if price_match:
        raw_price = price_match.group("price").replace(" ", "").replace(",", ".")
        unit_price = Decimal(raw_price)
        price_unit = price_match.group("unit").lower().replace(" ", "")
        if price_unit in ("м²", "м2", "кв.м"):
            priced_quantity = Decimal(needed) * tile_area_m2
            material_total = (priced_quantity * unit_price).to_integral_value(rounding=ROUND_CEILING)
            cost_line = f"\n• Материал по указанной цене {_money(unit_price)} ₽/м², с запасом: около {_money(material_total)} ₽."
        else:
            material_total = (Decimal(needed) * unit_price).to_integral_value(rounding=ROUND_CEILING)
            cost_line = f"\n• Материал по указанной цене {_money(unit_price)} ₽/шт., с запасом: около {_money(material_total)} ₽."
    report = (
        f"Расчёт для {len(dimensions)} прямоугольной поверхности(ей), плитка "
        f"{_fmt(tile_a)}×{_fmt(tile_b)} мм.\n"
        + "\n".join(lines)
        + f"\n• Итого без вычета ниш/проёмов: {_fmt(total_area)} м²."
        + f"\n• Раскладка: центрированная сетка с швом {_fmt(grout_mm)} мм."
        + f"\n• Плиток по сетке: {tile_count} шт.; с запасом {waste_percent}%: {needed} шт."
        + cost_line
        + "\nПредварительный расчёт, не исполнительная схема. Проёмы, ниши, рисунок, "
        "диагональная укладка и требования производителя могут изменить расход; "
        "перед покупкой проверьте раскладку на объекте с мастером. "
        "Изображения не анализируются; расчёт основан только на переданных размерах."
    )
    return {
        "ok": True,
        "surface_m2": total_area,
        "surface_count": len(dimensions),
        "tile_count": tile_count,
        "tile_count_area_only": area_only,
        "needed_with_waste": needed,
        "material_total": material_total,
        "waste_percent": waste_percent,
        "rows_columns": rows_cols,
        "rows": rows_cols[0][0],
        "columns": rows_cols[0][1],
        "report": report,
    }
