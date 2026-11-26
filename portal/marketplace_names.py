"""Human-readable marketplace names for operator-facing order context."""
from __future__ import annotations


_NAMES = {
    "workzilla": "Workzilla",
    "kwork": "Kwork",
    "fl": "FL.ru",
    "insolvo": "Insolvo",
    "freelance_ru": "Freelance.ru",
    "profi_ru": "Profi.ru",
    "sandbox": "Песочница",
}


def marketplace_name(source) -> str:
    value = str(source or "").strip()
    return _NAMES.get(value.lower(), value or "Неизвестная биржа")
