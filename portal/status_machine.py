"""Единая машина статусов заказов по всем биржам.

До неё в системе жили две несвязанные схемы:
  * портал orders (MySQL) — new/queued/running/needinfo/failed/blocked/done;
  * реестр отзывов flow (SQLite) — new/bid/assigned/preparing/published/
    on-review/verified/closed/waiting-account/skipped.

Здесь они сводятся в ОДИН канон: заказ с любой биржи (Workzilla/Kwork/Insolvo)
имеет ровно один статус, переходы между которыми разрешены явно. Ни одна
система не переписывается: их собственные статусы остаются как есть, а канон
вычисляется поверх (маппинг + правила слияния). Страница /orders показывает
единое состояние, и обе базы всегда сходятся на нём.

Канон (семь состояний, по смыслу жизненного цикла заказа):
    new      — получен, ещё не откликались;
    active   — отклик/исполнение идут (в работе);
    waiting  — ждём: данные/ответ заказчика, модерацию, аккаунт;
    done     — работа сдана, ждём оплаты/подтверждения;
    closed   — закрыто: оплачено, снято заказчиком или невыполнимо;
    failed   — сбой исполнения (можно повторить);
    blocked  — упёрлись, нужна помощь владельца.
"""
from __future__ import annotations

# ── Канон: порядок, названия, цвета ────────────────────────────────────────
КЛЮЧИ = ("new", "active", "waiting", "done", "closed", "failed", "blocked")
НАЗВАНИЯ = {
    "new": "Новый", "active": "В работе", "waiting": "Ждём",
    "done": "Сдано", "closed": "Закрыто", "failed": "Сбой", "blocked": "Блок",
}
ЦВЕТА = {
    "new": "#98A3B3", "active": "#4FC3F7", "waiting": "#FFB02E",
    "done": "#3DDC97", "closed": "#5B6570", "failed": "#FF6B4A",
    "blocked": "#FF6B4A",
}

# Маппинг статусов портала (orders.status) в канон.
ПОРТАЛ_В_КАНОН = {
    "new": "new",
    "queued": "active",     # в очереди на исполнение — работа идёт
    "running": "active",
    "needinfo": "waiting",  # ждём клиента/материалы
    "done": "done",
    "failed": "failed",
    "blocked": "blocked",
    "paid": "closed",
    "dispatched": "waiting",
    "dublicate": "closed",
    "duplicate": "closed",
}
# Маппинг статусов реестра отзывов (flow.state) в канон.
FLOW_В_КАНОН = {
    "new": "new",
    "bid": "active",            # отклик отправлен
    "assigned": "active",       # аккаунт назначен
    "preparing": "active",      # готовим форму/отзыв
    "published": "done",        # опубликован, ждём принятия
    "on-review": "done",        # сдано на проверку
    "verified": "closed",       # принято/оплачено
    "closed": "closed",
    "waiting-account": "waiting",  # ждём аккаунт из пула
    "skipped": "closed",
    "need-info": "waiting",
}

# Разрешённые переходы канона (порядок = допустимые шаги вперёд).
# Ключ — текущий статус, значение — статусы, в которые можно перейти.
ПЕРЕХОДЫ: dict[str, tuple[str, ...]] = {
    "new": ("active", "waiting", "blocked", "closed"),
    "active": ("waiting", "done", "failed", "blocked", "closed"),
    "waiting": ("active", "done", "blocked", "closed", "failed"),
    "done": ("closed", "waiting", "blocked"),   # done→waiting: модерация вернула
    "failed": ("active", "blocked", "closed"),  # повтор возможен
    "blocked": ("active", "done", "closed"),
    "closed": (),                                # финал
}

# Приоритет при слиянии: если заказ есть и в портале, и в реестре — какой
# канон считать итоговым. Реестр отзывов точнее знает движение (отклик,
# аккаунт, публикация), поэтому он главнее для своих заказов.
РЕЕСТР_ГЛАВНЕЕ = True


def нормализовать(status: str | None, источник: str = "портал") -> str:
    """Свой статус системы → канон. Неизвестный статус → 'waiting' (без потерь)."""
    s = (status or "").strip().lower()
    if not s:
        return "new"
    карта = ПОРТАЛ_В_КАНОН if источник == "портал" else FLOW_В_КАНОН
    return карта.get(s, "waiting")


def слить(портал_status: str | None, flow_status: str | None,
          реестр_главнее: bool = РЕЕСТР_ГЛАВНЕЕ) -> str:
    """Единый канон для заказа, который есть в одной или обеих системах.

    Правило: реестр (отзывный контур) главнее для отзывных заказов — он
    знает про отклик/аккаунт/публикацию, которых портал не видит. Если заказ
    только в одной системе — берём её статус.
    """
    if flow_status and портал_status:
        if реестр_главнее:
            return нормализовать(flow_status, "реестр")
        return нормализовать(портал_status, "портал")
    if flow_status:
        return нормализовать(flow_status, "реестр")
    return нормализовать(портал_status, "портал")


def можно_перейти(из: str, в: str) -> bool:
    return в in ПЕРЕХОДЫ.get(из, ())


def метка(канон: str) -> str:
    return НАЗВАНИЯ.get(канон, канон)


def цвет(канон: str) -> str:
    return ЦВЕТА.get(канон, "#98A3B3")
