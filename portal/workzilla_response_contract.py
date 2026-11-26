# -*- coding: utf-8 -*-
"""Диагностика неопределённого результата отклика Workzilla (без повторной отправки)."""


def classify_send_exception() -> dict:
    """Клик мог дойти — поэтому submitted=True, ноaccept неизвестен."""
    return {'status': 'uncertain', 'submitted': True, 'accept': None,
            'reason': 'send_attempt_exception'}


def is_accepted(accept, readback: bool) -> bool:
    """accept=0 уже подтверждает отправку; readback — дополнительная гарантия."""
    return accept == 0 and bool(readback)


def uncertain(accept, readback: bool, reason: str) -> dict:
    return {'status': 'uncertain', 'submitted': True, 'accept': accept,
            'readback': bool(readback), 'reason': reason}
