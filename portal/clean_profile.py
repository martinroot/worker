# -*- coding: utf-8 -*-
"""Чистый лист для каждого заказа.

Профиль Hermes копируется из шаблона (`profile create --clone-all`), и вместе
навыками приезжает ЧУЖАЯ память (MEMORY.md/USER.md) и история сессий. Для
заказа это недопустимо: агент должен знать только свой заказ.

`sanitize()` оставляет:
  • skills/ — они и есть цель (профиль = шаблон + свои инструменты);
  • config.yaml, .env, SOUL.md — настройки профиля.

и вычищает:
  • memories/*  — заменяет на память конкретного заказа;
  • sessions/*  — история чужого чата не должна тянуться в новый заказ.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

MEMORY_DIR = "memories"
SESSIONS_DIR = "sessions"
SKILLS_DIR = "skills"

_ORDER_MEMORY = """# Заказ {external_id}

Это профиль ОДНОГО заказа. Ты работаешь только над ним.

- Заказ: {title}
- Биржа: {source}
- ID на бирже: {external_id}
- Ссылка: {url}
- Бюджет: {price}

## ТЗ заказчика

{description}

## Правила этого профиля

- Каждый заказ — с чистого листа: не переноси сюда факты из других заказов.
- Материалы заказчика и файлы — единственный источник ввода.
- Не выдумывай доступы, сроки и результаты.
"""


def _clear_dir(path: Path) -> int:
    """Удаляет содержимое каталога. Возвращает число удалённых элементов."""
    if not path.exists():
        return 0
    removed = 0
    for entry in path.iterdir():
        try:
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink()
            removed += 1
        except Exception:
            continue
    return removed


def _clear_memory(path: Path) -> int:
    """Вычищает память профиля, оставляя каталог на месте."""
    if not path.exists():
        return 0
    removed = 0
    for entry in path.iterdir():
        try:
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink()
            removed += 1
        except Exception:
            continue
    return removed


def sanitize(profile_dir: Path | str, *, order: dict | None = None,
             write_order_memory: bool = True) -> dict:
    """Готовит профиль под конкретный заказ: память чистая, скиллы на месте."""
    root = Path(profile_dir)
    order = dict(order or {})
    report = {"ok": True, "profile": root.name, "memory_cleared": False,
              "sessions_cleared": False, "memory_written": False}

    if not root.exists():
        return {"ok": False, "error": "Профиль не найден: %s" % root}

    # 0. Корневой сценарий качества — наследует КАЖДЫЙ профиль, даже пустой.
    # Должен быть до очистки скиллов и после, чтобы не потеряться при клоне.
    try:
        import root_playbook
        root_playbook.install(root)
        report["root_playbook"] = True
    except Exception as exc:
        report["root_playbook"] = False
        print("clean_profile: не установил корневой плейбук: %s" % str(exc)[:120])

    # 1. Память — только своя, по этому заказу.
    mem_dir = root / MEMORY_DIR
    cleared = _clear_memory(mem_dir) if mem_dir.exists() else 0
    report["memory_cleared"] = bool(cleared) or mem_dir.exists()

    if write_order_memory and order:
        try:
            mem_dir.mkdir(parents=True, exist_ok=True)
            (mem_dir / "MEMORY.md").write_text(
                _ORDER_MEMORY.format(
                    external_id=order.get("external_id") or "",
                    title=order.get("title") or "Заказ",
                    source=order.get("source") or "",
                    url=order.get("project_url") or "—",
                    price=order.get("price") if order.get("price") is not None else "—",
                    description=(order.get("description") or "ТЗ не передано")[:4000],
                ), encoding="utf-8")
            (mem_dir / "USER.md").write_text(
                "# Заказчик\n\nПрофиль создан под конкретный заказ. "
                "Данных о заказчике нет — общайся по фактам из ТЗ.\n",
                encoding="utf-8")
            report["memory_written"] = True
        except Exception as exc:
            print("clean_profile: не записал память заказа: %s" % str(exc)[:120])

    # 2. История чатов — чужая, вычищаем полностью.
    sess = root / SESSIONS_DIR
    if sess.exists():
        removed = _clear_dir(sess)
        report["sessions_cleared"] = True
        if removed:
            print("clean_profile: удалено сессий: %d" % removed)

    # 3. Скиллы не трогаем — это и есть наследуемый инструментарий.
    report["skills"] = list_skills(root)
    return report


def list_skills(profile_dir: Path | str) -> list:
    """Имена скиллов профиля (папка skills/ с SKILL.md внутри)."""
    root = Path(profile_dir) / SKILLS_DIR
    if not root.exists():
        return []
    names = []
    try:
        for entry in sorted(root.iterdir()):
            if entry.is_dir() and (entry / "SKILL.md").exists():
                names.append(entry.name)
            elif entry.is_file() and entry.suffix == ".md":
                names.append(entry.stem)
    except Exception:
        return names
    return names


def is_clean(profile_dir: Path | str) -> bool:
    """Профиль чистый, если в памяти нет чужих заказов и нет сессий."""
    root = Path(profile_dir)
    mem = root / MEMORY_DIR / "MEMORY.md"
    if mem.exists():
        text = mem.read_text(encoding="utf-8", errors="replace")
        if "maximhot" in text.lower() or "fabra" in text.lower():
            return False
    sess = root / SESSIONS_DIR
    if sess.exists() and any(sess.iterdir()):
        return False
    return True


def ensure_clean(profile_dir: Path | str, order: dict | None = None) -> dict:
    """Проверяет и при необходимости чистит профиль под заказ."""
    root = Path(profile_dir)
    if is_clean(root):
        return {"ok": True, "clean": True, "profile": root.name, "skills": list_skills(root)}
    return sanitize(root, order=order)