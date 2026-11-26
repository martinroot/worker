# -*- coding: utf-8 -*-
"""ToDo-план как ТЗ агенту: заголовки блоков + вложенные пункты 1.1 / 1.2.

Владелец: «План должен быть прям очень красиво оформлен. С пунктами ToDo —
заголовками, и пунктами 1.1 Создать инструмент, 1.2 Протестировать и т.д.
именно как ТЗ агенту для доведения до результата. Потом подаём как план
агенту /plan».
"""
from __future__ import annotations

import re

MAX_TEXT = 3900

# Заголовок блока → (что сделать, скиллы, пункты 1.1/1.2/..., критерий готовности)
BLOCKS = (
    ("📦 Блок 1. Материалы",
     "Собрать всё, что дал заказчик: ТЗ, файлы, образцы.",
     ("intake", "order", "brief", "material", "operating-picture",
      "codebase-inspection"),
     ("Прочитать ТЗ и получить доступ к материалам",
      "Проверить, что каждый файл открывается и читается",
      "Выписать требования заказчика списком"),
     "Все материалы в контексте профиля, список требований готов"),

    ("🎯 Блок 2. План",
     "Разбить заказ на конкретные шаги до результата.",
     ("operating-picture", "systematic-debugging", "dispatcher-operator-ui",
      "production-mvp-architecture"),
     ("Составить перечень работ по пунктам ТЗ",
      "Отметить, где данных не хватает, и не выдумывать их",
      "Определить порядок шагов и критерий результата"),
     "Есть нумерованный план, каждый пункт проверяем"),

    ("🛠 Блок 3. Инструменты",
     "Создать то, чем будем делать заказ.",
     ("execute-code", "software-development", "devops", "github",
      "dispatcher-operator-ui", "execute-code-authoring"),
     ("Создать нужный инструмент или скрипт",
      "Прогнать его на тестовом примере",
      "Записать, как им пользоваться"),
     "Инструмент запускается и делает то, что нужно заказчику"),

    ("⚙️ Блок 4. Работа",
     "Сделать основную часть заказа.",
     ("web-stack", "devops", "software-development", "github",
      "execute-code", "dev"),
     ("Собрать результат по требованиям ТЗ",
      "Пройти по каждому пункту требований",
      "Довести до состояния «можно отдавать»"),
     "Результат собран и соответствует ТЗ"),

    ("🔍 Блок 5. Проверка",
     "Проверить результат и найти слабые места.",
     ("dogfood", "test-driven-development", "web-stack-integration-qa",
      "systematic-debugging"),
     ("Прогнать проверки и тесты",
      "Осмотреть результат глазами заказчика",
      "Записать найденные дефекты"),
     "Проверки пройдены, дефекты устранены или названы"),

    ("🔧 Блок 6. Доработка",
     "Исправить найденное и усилить результат.",
     ("test-driven-development", "systematic-debugging", "github",
      "humanizer"),
     ("Исправить каждый найденный дефект",
      "Повторить проверку после правок",
      "Добавить то, что сделает результат лучше"),
     "Повторная проверка пройдена"),

    ("✅ Блок 7. Сдача",
     "Оформить и отдать результат заказчику.",
     ("sandbox-order-delivery", "review-order-fulfillment",
      "marketplace-intake-routing", "joblock-active-order"),
     ("Приложить готовые файлы в этот топик",
      "Написать короткий отчёт: что сделано",
      "Проверить, что заказчик получил файлы"),
     "Заказчик получил файлы и подтвердил приёмку"),
)

GAP_ADVICE = {
    "intake": "добрать joblock-active-order",
    "operating-picture": "добрать operating-picture-restore",
    "execute-code": "добрать execute-code-authoring",
    "web-stack": "добрать web-stack-integration-qa",
    "dogfood": "добрать dogfood",
    "test-driven": "добрать test-driven-development",
    "sandbox-order-delivery": "добрать sandbox-order-delivery",
    "github": "добрать github",
}


def _esc(value) -> str:
    return (str(value or "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _find_skill(keys: tuple, skills: list) -> str:
    low = [str(s or "").lower() for s in skills]
    for key in keys:
        for name in low:
            if key in name:
                return name
    return ""


def _gap(keys: tuple) -> str:
    for key in keys:
        if key in GAP_ADVICE:
            return GAP_ADVICE[key]
    return ""


def build(*, skills: list, order: dict) -> str:
    """ToDo-план как ТЗ агенту: заголовки блоков и пункты 1.1 / 1.2."""
    title = str(order.get("title") or "заказ")
    desc = re.sub(r"\s+", " ", str(order.get("description") or "")).strip()
    skills = skills or []

    L = ["🧭 <b>План-ТЗ для агента</b>", ""]
    L.append("<b>Заказ:</b> %s" % _esc(title[:90]))
    if desc:
        L.append("<b>От заказчика:</b> %s" % _esc(desc[:500]))

    if not skills:
        L.append("")
        L.append("⚠️ <b>У профиля нет скиллов.</b> Сначала доукомплектовать "
                 "профиль — выполнять заказ нечем.")
        return "\n".join(L)[:MAX_TEXT]

    L.append("")
    gaps = []

    for number, (heading, action, keys, items, check) in enumerate(BLOCKS, start=1):
        skill = _find_skill(keys, skills)
        if not skill:
            advice = _gap(keys)
            if advice:
                gaps.append(advice)

        L.append("")
        suffix = (" · <i>%s</i>" % _esc(skill)) if skill else " · <i>нет скилла</i>"
        L.append("%s%s" % (heading, suffix))
        L.append("   <i>%s</i>" % _esc(action))
        for i, item in enumerate(items, start=1):
            L.append("   %d.%d %s" % (number, i, _esc(item)))
        L.append("   ✅ <i>Готово, когда:</i> %s" % _esc(check))

    if gaps:
        L.append("")
        L.append("🛠 <b>Доработать в профиле:</b>")
        for advice in dict.fromkeys(gaps):
            L.append("• %s" % _esc(advice))

    L.append("")
    L.append("🤖 <b>%d скиллов</b> · оркестратор @ds_cyber → профиль Hermes"
             % len(skills))
    L.append("✅ <b>Результат:</b> готовые файлы в этом топике + короткий отчёт.")

    return "\n".join(L)[:MAX_TEXT]