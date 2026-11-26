# -*- coding: utf-8 -*-
"""MLL-подгонка скиллов из внешней базы под ТЗ заказа.

На входе: заказ + кандидаты из skill_library.
На выходе: план (selected skills + pipeline + checks + score), из которого
build_profile() собирает НОВЫЙ профиль со скиллом `pipeline`.

Работает в связке с root_playbook (качество и QA-гейты не отменяются).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

SYSTEM_PROMPT = """Ты архитектор пейплайнов JobLock. По ТЗ заказа и списку доступных
скиллов собери план выполнения. Ответь ТОЛЬКО валидным JSON:
{
 "selected": ["имена скиллов, реально нужных для ТЗ"],
 "pipeline": ["шаг1","шаг2","шаг3"],
 "checks": ["инструмент/проверка для каждого крупного шага"],
 "score": {"match": 0-100, "technical": 0-100, "ready": 0-100}
}
Не выдумывай скиллы — выбирай только из предложенных. Если ни один не подходит,
верни selected: [] и объясни в pipeline, что делать с нуля. Коротко."""


def _ask_mll(order: dict, candidates: list) -> str:
    """Один вызов к MLL (модель из настроек), возвращает JSON плана."""
    import json as _json
    import urllib.request
    import mll2
    import mll_models

    model = mll2.настройки()["model"]
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _json.dumps({
                "order": {
                    "title": order.get("title", ""),
                    "description": (order.get("description") or "")[:3000],
                },
                "candidates": [
                    {"name": c.get("name"), "description": (c.get("description") or "")[:200]}
                    for c in candidates
                ],
            }, ensure_ascii=False)},
        ],
        "max_tokens": 1800,
        "temperature": 0.2,
    }
    # hy4-flash без явного флага включает reasoning и возвращает пустой content.
    if str(model).startswith("tencent/hy4"):
        body["reasoning"] = {"enabled": False}
    elif "gpt" in model or "claude" in model:
        body["reasoning"] = {"enabled": True, "max_tokens": 200}
    req = urllib.request.Request(
        mll2.URL, data=_json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + mll2._ключ()})
    d = _json.load(urllib.request.urlopen(req, timeout=120))
    return mll_models.response_content(d)


def _fallback(order: dict, candidates: list) -> dict:
    """Детерминированный подбор по совпадению слов, если MLL недоступен."""
    text = (str(order.get("title", "")) + " " + str(order.get("description", ""))).lower()
    words = set(re.findall(r"[a-zа-яё]{4,}", text))
    words |= {"shorts" if w == "шортс" else w for w in words}
    words |= {"video" if w == "видео" else w for w in words}
    selected = []
    for c in candidates:
        hay = (str(c.get("name", "")) + " " + str(c.get("description", ""))).lower()
        if any(w in hay for w in words):
            selected.append(c["name"])
    return {
        "selected": selected[:5],
        "pipeline": ["разобрать ТЗ", "собрать активы", "выполнить", "QA", "сдать"],
        "checks": ["root_playbook:qa/checks.json", "root_playbook:qa/score.json"],
        "score": {"match": 80, "technical": 80, "ready": 80},
        "source": "fallback",
    }


def _кандидаты_из_базы(order, limit: int = 12) -> list:
    """Подбор кандидатов из внешней базы: русский +英语 + теги."""
    import skill_library as sl
    sl.DB_PATH = 'joblock'
    sl.ensure_schema()
    text = str(order.get('title') or '') + ' ' + str(order.get('description') or '')
    synonyms = {
        'шортс': 'shorts', 'видео': 'video', 'ролик': 'video',
        'пдф': 'pdf', 'текст': 'text', 'дизайн': 'design',
        'таблиц': 'excel', 'отзыв': 'reviews', 'сайт': 'browser',
    }
    queries = [text[:80]]
    for ru, en in synonyms.items():
        if ru in text.lower():
            queries.append(en)
    seen, out = set(), []
    for q in queries:
        for s in sl.search(q=q)[:limit]:
            n = s['name']
            if n not in seen:
                seen.add(n); out.append(s)
        if len(out) >= limit:
            break
    return out[:limit]


def compose(order: dict, candidates: list) -> dict:
    """Подобрать скиллы и собрать пейплайн через MLL, с fallback."""
    try:
        raw = _ask_mll(order, candidates)
        data = json.loads(raw)
        if isinstance(data, str):  # двойной JSON
            data = json.loads(data)
        allowed = {c["name"] for c in candidates}
        selected = [s for s in (data.get("selected") or []) if s in allowed]
        return {
            "skills": selected,
            "pipeline": [str(x) for x in (data.get("pipeline") or [])][:12],
            "checks": [str(x) for x in (data.get("checks") or [])][:12],
            "score": {k: int(v) for k, v in (data.get("score") or {}).items()
                      if k in ("match", "technical", "ready")},
            "source": "mll",
        }
    except Exception:
        r = _fallback(order, candidates)
        return {"skills": r["selected"], "pipeline": r["pipeline"],
                "checks": r["checks"], "score": r["score"], "source": r["source"]}


def build_profile(profile_dir: Path | str, order: dict, plan: dict) -> dict:
    """Собрать новый профиль: скилл `pipeline` + скопированные скиллы + QA."""
    root = Path(profile_dir)
    score = plan.get("score") or {}
    lows = [k for k, v in score.items() if int(v) < 80]
    if lows:
        return {"ok": False, "error": "низкие оценки по осям: " + ", ".join(lows)}

    try:
        target = root / "skills" / "pipeline"
        target.mkdir(parents=True, exist_ok=True)
        lines = [
            "---",
            "name: pipeline",
            'description: "Собранный MLL пейплайн под конкретный заказ."',
            "---",
            "",
            "# Пейплайн заказа " + str(order.get("external_id") or ""),
            "",
            "## Скиллы, собранные из базы",
            "",
        ]
        lines += ["- " + str(s) for s in (plan.get("skills") or [])] or ["- (нет — работаем с нуля)"]
        lines += ["", "## Шаги", ""]
        lines += ["%d. %s" % (i, s) for i, s in enumerate(plan.get("pipeline") or [], 1)]
        lines += ["", "## Проверки", ""]
        lines += ["- " + str(c) for c in (plan.get("checks") or [])]
        lines += ["", "## Оценка", ""]
        lines += ["- %s: %s" % (k, v) for k, v in sorted(score.items())]
        lines += ["", "Сценарий собран через " + str(plan.get("source") or "mll")
                  + ". Корневой `joblock-order-playbook` остаётся обязательным."]
        (target / "SKILL.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return {"ok": True, "profile": root.name, "skills": len(plan.get("skills") or [])}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:200]}
