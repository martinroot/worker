"""Топик строго на заказ: не переиспользуем чужие топики, не плодим дубли."""
from __future__ import annotations

import re

# Топики, которые бот/люди создали руками — их не трогаем.
MANUAL_TOPICS = {"General", "Top32", "image"}

# Маркер заказа в названии топика: "<external_id> · <title>"
_MARKER = re.compile(r"(?:^|·)\s*([A-Za-z]{2,6}-)?(\d{4,})")


def order_marker(order: dict) -> str:
    """Числовой идентификатор заказа для поиска топика."""
    ext = str(order.get("external_id") or "").strip()
    if ext.isdigit():
        return ext
    digits = re.sub(r"\D", "", ext)
    if len(digits) >= 4:
        return digits
    return ext


def topic_title(order: dict) -> str:
    """Название топика: id заказа + суть, до 90 символов."""
    ext = str(order.get("external_id") or "")
    title = " ".join(str(order.get("title") or "").split())
    text = ("%s · %s" % (ext, title)).strip(" ·") or "Заказ"
    return text[:90]


def find_topic_for_order(topics: list, order: dict) -> int | None:
    """Ищет СУЩЕСТВУЮЩИЙ топик этого заказа. None — топика нет."""
    marker = order_marker(order)
    if not marker:
        return None
    for topic in topics or []:
        title = str(topic.get("title") or "").strip()
        if not title or title in MANUAL_TOPICS:
            continue
        # Точное совпадение id в начале названия — чтобы 2254 не поймал 22541521
        if re.match(r"^\s*%s\b" % re.escape(marker), title):
            tid = topic.get("id") or topic.get("topic_id")
            if tid:
                return int(tid)
    return None


def find_all_topics_for_order(topics: list, order: dict) -> list:
    """Все топики заказа (на случай дублей) — для чистки."""
    marker = order_marker(order)
    out = []
    if not marker:
        return out
    for topic in topics or []:
        title = str(topic.get("title") or "").strip()
        if not title or title in MANUAL_TOPICS:
            continue
        if re.match(r"^\s*%s\b" % re.escape(marker), title):
            tid = topic.get("id") or topic.get("topic_id")
            if tid:
                out.append(int(tid))
    return out


def is_manual_topic(title: str) -> bool:
    return str(title or "").strip() in MANUAL_TOPICS