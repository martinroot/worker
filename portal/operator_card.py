# -*- coding: utf-8 -*-
"""Карточка оператора: техническая сводка по заказу в топике.

Идёт ПЕРВЫМ сообщением, до инициализации агента, и закрепляется. Владелец:
«До инициализации агента выводить техническую информацию по заказу для
оператора в топике с закрепом: модель, скилы, ссылка, тз, оркестрация и т.д.
именно как карточка заголовок».
"""
from __future__ import annotations

import re

MAX_TEXT = 3900


def _esc(value) -> str:
    return (str(value or "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _one_line(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _skills_text(skills) -> str:
    names = [str(s) for s in (skills or []) if s]
    if not names:
        return "— (не найдены, профиль пустой)"
    shown = ", ".join(names[:10])
    if len(names) > 10:
        shown += " … +%d" % (len(names) - 10)
    return "%d: %s" % (len(names), shown)


def build(order: dict, profile: dict | None = None) -> str:
    """Текст карточки оператора."""
    profile = profile or {}
    order = order or {}

    L = ["🛠 <b>КАРТОЧКА ОПЕРАТОРА</b>", ""]

    # Заголовок: что за заказ
    title = _esc(_one_line(order.get("title"))[:90] or "Без названия")
    ext = _esc(_one_line(order.get("external_id")))
    source = _esc(_one_line(order.get("source")))
    number = _esc(_one_line(order.get("order_number")))
    L.append("<b>%s</b>" % title)
    header = " · ".join(x for x in (
        source,
        ("ID " + ext) if ext else "",
        ("№ " + number) if number else "",
    ) if x)
    if header:
        L.append(header)

    price = order.get("price")
    if price not in (None, ""):
        L.append("💰 Бюджет: %s ₽" % _esc(price))

    L.append("")
    L.append("<b>Технический блок</b>")
    L.append("🤖 <b>Профиль:</b> <code>%s</code>" % _esc(profile.get("profile") or "—"))
    L.append("🧩 <b>Шаблон:</b> %s" % _esc(profile.get("template") or "—"))
    L.append("🧠 <b>Модель:</b> %s" % _esc(profile.get("model") or "—"))
    L.append("🎛 <b>Оркестратор:</b> %s" % _esc(profile.get("orchestrator") or "@ds_cyber"))

    topic_id = profile.get("topic_id")
    if topic_id:
        L.append("🗂 <b>Топик:</b> <code>%s</code>" % _esc(topic_id))

    L.append("")
    L.append("<b>🧩 Скиллы профиля</b>")
    L.append(_esc(_skills_text(profile.get("skills"))))

    url = str(order.get("project_url") or "").strip()
    if url:
        L.append("")
        L.append("<b>🔗 Заказ на бирже</b>")
        L.append(_esc(url))

    desc = _one_line(order.get("description"))
    if desc:
        L.append("")
        L.append("<b>📋 ТЗ</b>")
        L.append(_esc(desc[:1200]))

    L.append("")
    L.append("<b>🚀 Оркестрация</b>")
    L.append("КиберГусь (@ds_cyber) пишет от своего лица → профиль Hermes "
             "видит сообщения и выполняет заказ.")
    L.append("Порядок: карточка → ТЗ → файлы → план-ТЗ → работа агента.")

    L.append("")
    L.append("✅ <b>Статус:</b> заказ передан в работу")
    return "\n".join(L)[:MAX_TEXT]


def position() -> int:
    """Карточка идёт первой, до сообщений агента."""
    return 0


def should_pin() -> bool:
    """Карточку закрепляем в топике."""
    return True