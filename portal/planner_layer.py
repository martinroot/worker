# -*- coding: utf-8 -*-
"""Слой планирования: строит план выполнения заказа из текущих скиллов агента.

На вход — список скиллов профиля и краткое описание заказа. На выход — план
с numbered-шагами и человекочитаемый текст для Telegram. Планировщик не вызвывает
модель: он раскладывает уже имеющиеся у агента возможности по этапам работы.
"""
from __future__ import annotations

import re

MAX_STEPS = 14
MAX_TEXT = 3800

# Порядок этапов: от подготовки к сдаче. Скиллы подтягиваются в свой этап.
СТАДИИ = [
    ("Подготовка", ("intake", "order", "brief", "material", "template",
                    "operating-picture", "codebase")),
    ("Разработка", ("web-stack", "devops", "software-development", "github",
                    "dispatcher", "test-driven", "systematic-debugging",
                    "codebase-inspection", "execute-code")),
    ("Проверка", ("dogfood", "web-stack-integration-qa", "test", "smoke",
                  "visible-marketplace")),
    ("Сдача", ("marketplace-intake", "review-order", "sandbox-order",
               "joblock-orders", "joblock-order")),
]

_ESC = {
    "&": "&amp;", "<": "&lt;", ">": "&gt;",
}


def _clean(value: str) -> str:
    """Убирает HTML-опасные символы для подписи в Telegram."""
    text = str(value or "")
    for src, dst in _ESC.items():
        text = text.replace(src, dst)
    return text


def classify_skill(skill: str) -> str:
    """Возвращает стадию, к которой относится скилл."""
    name = str(skill or "").lower()
    for stage, keys in СТАДИИ:
        for key in keys:
            if key in name:
                return stage
    return "Разработка"


def build_plan(*, skills: list, order: dict) -> dict:
    """Собирает план: шаги 1..N с указанием скилла и что делать."""
    title = str((order or {}).get("title") or "заказ")
    description = str((order or {}).get("description") or "")

    steps = []
    seen = set()
    n = 0
    # Сначала общие этапы, даже если скиллов под них нет.
    for stage, _keys in СТАДИИ:
        matched = [s for s in (skills or []) if classify_skill(s) == stage]
        if not matched:
            continue
        n += 1
        steps.append({
            "n": n,
            "stage": stage,
            "do": _шаг_текст(stage, title, len(matched)),
            "skill": matched[0],
            "skills": matched[:6],
        })
        seen.add(stage)

    # Если скиллов нет вовсе — честно говорим, что план общий.
    if not steps:
        n += 1
        steps.append({
            "n": n,
            "stage": "Подготовка",
            "do": "Уточнить требования у заказчика и собрать материалы.",
            "skill": "",
            "skills": [],
        })

    return {
        "order": title,
        "goal": _цель(title, description),
        "skills_total": len(skills or []),
        "steps": steps[:MAX_STEPS],
    }


def _шаг_текст(stage: str, title: str, count: int) -> str:
    """Что делать на этапе — коротко и по делу."""
    if stage == "Подготовка":
        return "Собрать материалы и требования по заказу «%s»." % title[:70]
    if stage == "Разработка":
        return "Сделать основную работу по заказу, опираясь на %d профил%s." % (
            count, _склонение(count))
    if stage == "Проверка":
        return "Проверить результат: тесты, прогон, осмотр готового."
    return "Оформить сдачу: файлы, отчёт, приёмка заказчиком."


def _склонение(n: int) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return "ь"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "а"
    return "ей"


def _цель(title: str, description: str) -> str:
    """Формулировка цели: что заказчик получает в итоге."""
    base = re.sub(r"\s+", " ", str(description or "")).strip()
    if base:
        return "Результат по заказу «%s»: %s" % (str(title)[:60], base[:160])
    return "Результат по заказу «%s»." % str(title)[:80]


def render(plan: dict) -> str:
    """Текст плана для Telegram: без markdown-блоков, с эскейпом HTML."""
    if not isinstance(plan, dict) or not plan.get("steps"):
        return "🧭 <b>План</b>\nПока нечего планировать: нет шагов."

    lines = ["🧭 <b>План выполнения</b>", ""]
    goal = str(plan.get("goal") or "").strip()
    if goal:
        lines.append(_clean(goal))
        lines.append("")

    for step in plan["steps"]:
        skill = str(step.get("skill") or "").strip()
        suffix = (" · <i>%s</i>" % _clean(skill)) if skill else ""
        lines.append("%d. %s%s" % (step.get("n"), _clean(step.get("do")), suffix))

    total = int(plan.get("skills_total") or 0)
    lines.append("")
    lines.append("Скиллов агента: %d" % total)
    text = "\n".join(lines)
    return text[:MAX_TEXT]


if __name__ == "__main__":
    demo = build_plan(
        skills=["joblock-active-order", "web-stack-integration-qa", "github"],
        order={"title": "Листовка А5", "description": "Жёлто-чёрная гамма, для печати."},
    )
    print(render(demo))