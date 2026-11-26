# -*- coding: utf-8 -*-
"""Выпуск шаблона из выполненного заказа.

Владелец: «после каждого выполнения мы эту сессию должны уметь превратить в
профиль». Механизм: сессия заказа → дистиллят (скилл + память) → НОВЫЙ профиль
Hermes, который становится шаблоном для похожих заказов.

Почему именно так:
  • сессия живёт у шлюза (`slug`), а не у профиля заказа, — читать её надо из
    базы сессий по номеру топика (`session_distill.find_session`);
  • готовый шаблон — обычный профиль Hermes, поэтому `profile create --clone-all
    --clone-from ord-…` даёт ему те же инструменты, что были у заказа;
  • память шаблона пишем ОБЩУЮ, без номера заказа и имени заказчика, иначе
    следующий заказ узнает про предыдущего клиента (проверено 19.11).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import profile_switch
import session_distill

ORDER_CHAT_ID = profile_switch.ORDER_CHAT_ID
OWNER_ID = profile_switch.OWNER_ID

#: Типы шаблонов: совпадают с ключами pick_template.
KINDS = ("design", "text", "dev", "browser", "retouch", "seo", "manager")

DEFAULT_PROFILE_ROOT = Path(
    r"C:\Users\Administrator\AppData\Local\hermes\profiles")

_REGISTRY = Path(__file__).parent / "order_templates.json"


@dataclass
class Result:
    returncode: int
    stdout: str = ""
    stderr: str = ""


def _registry_list() -> list:
    try:
        data = json.loads(_REGISTRY.read_text(encoding="utf-8"))
    except Exception:
        return []
    return data if isinstance(data, list) else []


def _registry_save(record: dict) -> bool:
    items = [r for r in _registry_list() if r.get("name") != record.get("name")]
    items.append(record)
    try:
        _REGISTRY.write_text(json.dumps(items, ensure_ascii=False, indent=2),
                             encoding="utf-8")
        return True
    except Exception:
        return False


def register_template(record: dict) -> bool:
    """Шаблон попадает в реестр, чтобы pick_template мог его выбрать."""
    if not record.get("name"):
        return False
    return _registry_save(dict(record))


def templates() -> list:
    """Выпущенные шаблоны: чему мы уже научились на заказах."""
    return _registry_list()


def _root(word: str) -> str:
    """Грубая нормализация слова, чтобы «листовка» ловила «листовку».

    Полноценная лемматизация для русского — отдельная зависимость, а нам
    достаточно совпадения по первым 5–6 буквам основы.
    """
    w = str(word or "").strip().lower()
    return w[:6] if len(w) > 6 else w


def _совпало(base: str, token: str) -> bool:
    """Совпадение основы ключа и слова запроса.

    Строго: одно целиком содержит другое ИЛИ они расходятся не больше чем на
    два символа. Без этого «на» (предлог из запроса) сравнивалось бы с
    «нарезк» через startswith и тянуло любой заказ в видео.
    """
    if not base or not token:
        return False
    if base == token:
        return True
    short, long = (base, token) if len(base) <= len(token) else (token, base)
    if len(short) < 4:
        return False
    if long.startswith(short) or long.endswith(short):
        # «парсер» vs «парсеры» — расхождение 1 символ, это совпадение.
        return len(long) - len(short) <= 3
    return False


def _catalog() -> list:
    """Шаблоны из базы (profile_store) + реестр order_templates.json.

    База — главный источник: шаблоны заводится через раздел «Профили».
    Реестр оставлен как дополнение для шаблонов, выпущенных до появления базы.
    """
    items = []
    try:
        import profile_store
        for row in profile_store.list_templates():
            if str(row.get("status") or "") == "retired":
                continue
            items.append({"name": row.get("name"),
                          "keywords": row.get("keywords") or "",
                          "title": row.get("title") or "",
                          "kind": row.get("kind") or ""})
    except Exception:
        pass
    try:
        items.extend(templates())
    except Exception:
        pass
    return items


def match_template(title: str = "", description: str = "") -> str:
    """Выпущенный шаблон по ключевым словам, иначе пустая строка.

    Сравниваем ОСНОВЫ слов: ключевое слово «листовка» должно находить
    «листовку» и «листовки». Иначе реестр шаблонов работает только на
    дословном совпадении, то есть почти никогда.

    Смотрим и в ключевые слова, и в название шаблона: владелец называет
    шаблон «Монтаж видео / Shorts», а заказ приходит как «Смонтировать
    ролики» — совпадения по полям не будет, по основе слова будет.
    """
    text = ("%s %s" % (title or "", description or "")).lower()
    tokens = [_root(t) for t in re.split(r"[^\w]+", text, flags=re.UNICODE) if t]
    if not tokens:
        return ""
    best, score = "", 0
    for item in _catalog():
        words = [w.strip().lower() for w in
                 ("%s, %s" % (item.get("keywords") or "",
                              item.get("title") or "")).split(",") if w.strip()]
        hit = 0
        for w in words:
            # Длинные ключи («монтаж видео») ищем как подстроку — они точнее.
            variants = [w] + [x for x in re.split(r"[^\w]+", w) if x]
            for part in variants:
                base = _root(part)
                if len(base) < 4:
                    continue
                if any(_совпало(base, t) for t in tokens):
                    hit += 1
                    break
        if hit > score:
            best, score = str(item.get("name") or ""), hit
    return best


class ProfileFacade:
    """Тонкая обёртка над Hermes CLI: только create профиля."""

    def __init__(self, create_runner=None, existing=None,
                 profile_root: Path | None = None):
        self.runner = create_runner or subprocess.run
        self.profile_root = Path(profile_root or DEFAULT_PROFILE_ROOT)
        self.existing = set(existing or ())

    def names(self) -> set:
        if self.existing:
            return set(self.existing)
        try:
            return {p["name"] for p in profile_switch.MANAGER.profiles()}
        except Exception:
            return set()

    def create_from(self, source: str, name: str) -> Result:
        args = ["hermes", "profile", "create", name, "--clone-all",
                "--clone-from", source, "--no-alias"]
        try:
            r = self.runner(args, 240)
        except Exception as exc:
            return Result(returncode=1, stderr=str(exc))
        if isinstance(r, Result):
            return r
        return Result(returncode=int(getattr(r, "returncode", 1) or 0),
                      stdout=str(getattr(r, "stdout", "") or ""),
                      stderr=str(getattr(r, "stderr", "") or ""))

    def graduate(self, order_profile: dict, *, template_name: str,
                 chat_id, user_id, **kw) -> dict:
        """То же, что модульный graduate(), но на этом фасаде."""
        return graduate(order_profile, template_name=template_name,
                        chat_id=chat_id, user_id=user_id, facade=self, **kw)


def write_skill(profile_dir: Path, skill: dict) -> Path:
    """Скилл в профиль шаблона: `<profile>/skills/<name>/SKILL.md`."""
    name = session_distill.skill_slug(skill.get("name"))
    target = Path(profile_dir) / "skills" / name
    target.mkdir(parents=True, exist_ok=True)
    body = str(skill.get("body") or "").strip()
    desc = str(skill.get("description") or "").strip()
    text = ("---\nname: %s\ndescription: %s\n---\n\n%s\n"
            % (name, desc or name, body))
    (target / "SKILL.md").write_text(text, encoding="utf-8")
    return target


def write_memory(profile_dir: Path, memory: list, order: dict) -> Path:
    """Общая память шаблона: без номера заказа и данных заказчика."""
    path = Path(profile_dir) / "memories" / "MEMORY.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Шаблон, собранный из заказа", "",
             "Этот профиль — ШАБЛОН, а не конкретный заказ. "
             "Факты ниже применимы к похожим заказам.", ""]
    for item in memory or []:
        lines.append("- " + str(item).strip())
    if not memory:
        lines.append("- Особых фактов не накоплено; работай по материалам заказа.")
    lines += ["", "## Правила шаблона", "",
              "- Номер заказа, имя заказчика и ссылки на биржу сюда НЕ переносить.",
              "- Каждый новый заказ начинается с чистого листа."]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _clean_history(profile_dir: Path) -> None:
    """Сессии и HANDOFF предыдущего заказа в шаблон не тянутся."""
    for sub in ("sessions", "plans", "pending_messages"):
        d = Path(profile_dir) / sub
        if d.is_dir():
            shutil.rmtree(d, ignore_errors=True)


class GraduationError(RuntimeError):
    pass


def graduate(order_profile: dict, *, template_name: str, chat_id, user_id,
             facade: ProfileFacade | None = None, transcript_rows=None,
             session_id: str | None = None) -> dict:
    """Выполненный заказ → профиль-шаблон."""
    if str(chat_id) != ORDER_CHAT_ID or str(user_id) != OWNER_ID:
        return {"ok": False, "error": "Выпуск шаблона доступен только владельцу."}

    name = session_distill.skill_slug(template_name)
    if not name or name == "order-skill":
        return {"ok": False, "error": "Недопустимое имя шаблона."}

    facade = facade or ProfileFacade()
    if name in facade.names():
        return {"ok": False, "error": "Шаблон с именем «%s» уже существует." % name}

    source = str(order_profile.get("profile") or "")
    if not source:
        return {"ok": False, "error": "У заказа нет профиля — нечего превращать."}

    # Сессия: у шлюза по топику. Если не нашли — работаем по тем строкам, что дали.
    rows = transcript_rows
    if rows is None:
        sid = session_id or session_distill.find_session(
            order_profile.get("topic_id") or order_profile.get("external_id"))
        rows = session_distill.transcript(sid) if sid else []
    if not session_distill.has_work(rows):
        return {"ok": False, "error": "Сессия пустая — превращать нечего."}

    distilled = session_distill.distill(session_distill.transcript_text(rows),
                                       order_profile)
    if not distilled.get("ok"):
        return {"ok": False, "error": distilled.get("error") or "Дистилляция не удалась."}

    result = facade.create_from(source, name)
    if result.returncode != 0:
        return {"ok": False, "error": "Hermes не создал профиль-шаблон.",
                "detail": (result.stderr or "")[:200]}

    profile_dir = facade.profile_root / name
    _clean_history(profile_dir)
    skill_path = write_skill(profile_dir, distilled["skill"])
    memory_path = write_memory(profile_dir, distilled.get("memory") or [], order_profile)

    saved = register_template({
        "name": name,
        "kind": distilled.get("kind") or "manager",
        "keywords": distilled.get("keywords") or "",
        "skill": distilled["skill"]["name"],
        "origin": "%s:%s" % (order_profile.get("source") or "",
                             order_profile.get("external_id") or ""),
        "from_profile": source,
    })

    return {
        "ok": True,
        "template": name,
        "kind": distilled.get("kind") or "manager",
        "skill": str(skill_path),
        "memory": str(memory_path),
        "registered": saved,
        "message": "Шаблон «%s» создан из заказа %s." % (
            name, order_profile.get("external_id") or ""),
    }