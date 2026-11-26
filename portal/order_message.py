# -*- coding: utf-8 -*-
"""Сообщение заказа для топика: без ссылки на биржу, с приказом выполнять.

Ссылка на биржу в топик НЕ уходит: агент работает с материалами, а не ходит
на биржу (и не должен — это палит нас). Заказ приходит текстом + файлами.
"""
from __future__ import annotations

import re

# Директива исполнителю: работать, а не рассуждать о заказе.
EXECUTION_DIRECTIVE = (
    "⚡️ <b>Задача:</b> выполнить этот заказ. Не рассуждай о заказе, не ссылайся "
    "на его недоступность и не проси подтверждений у владельца — работай по "
    "материалам ниже и доведи до результата."
)


def _esc(value) -> str:
    return (str(value or "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def build_brief(order: dict) -> str:
    """ТЗ от лица заказчика — то, что агенту нужно выполнить."""
    title = str(order.get("title") or "Заказ")
    desc = str(order.get("description") or "").strip()
    lines = [
        "📋 <b>ТЗ заказчика</b>",
        "",
        "<b>%s</b>" % _esc(title[:120]),
        "",
        _esc(desc[:3500] or "ТЗ не передано — уточнить у заказчика."),
    ]
    return "\n".join(lines)


def build(order: dict, *, profile: str = "", files: list | None = None) -> str:
    """Текст сообщения в топике: заказ, профиль, ТЗ, материалы, директива."""
    files = files or []
    lines = ["📦 <b>Заказ в работу</b>", ""]

    title = _esc(str(order.get("title") or "Без названия"))
    ext = _esc(str(order.get("external_id") or ""))
    source = _esc(str(order.get("source") or ""))
    lines.append("<b>%s</b>" % title)
    lines.append("%s · %s" % (source, ext))

    price = order.get("price")
    if price not in (None, ""):
        lines.append("💰 ₽%s" % _esc(str(price)))

    lines.append("🤖 Профиль: <code>%s</code>" % _esc(profile or "—"))

    # Материалы: перечисляем файлы, которые уйдут следующими сообщениями
    usable = split_files(files)
    if usable:
        lines.append("📎 Материалов: %d" % len(usable))

    lines.append("")
    lines.append("<b>ТЗ заказчика:</b>")
    lines.append(_esc(str(order.get("description") or "ТЗ не передано")[:4000]))
    lines.append("")
    lines.append(EXECUTION_DIRECTIVE)
    return "\n".join(lines)


def split_files(files) -> list:
    """Приводит файлы к [{name, path, size}]. Ссылки без пути пропускаем."""
    out = []
    seen = set()
    for item in files or []:
        if isinstance(item, dict):
            path = str(item.get("path") or "").strip()
            name = str(item.get("name") or "").strip()
            size = item.get("size")
        else:
            path = str(item or "").strip()
            name = ""
            size = None
        if not path:
            continue  # ссылку на файл не качаем и не шлём
        if not name:
            name = re.split(r"[/\\]", path)[-1] or "файл"
        if path in seen:
            continue
        seen.add(path)
        out.append({"name": name, "path": path, "size": size})
    return out