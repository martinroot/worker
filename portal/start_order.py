# -*- coding: utf-8 -*-
"""Кнопка «Выполнить» под заказом.

Цепочка:
  1. Создаётся профиль Hermes из нужного шаблона (свои скиллы, чистая история).
  2. Через API трекера заказ уходит в нужный топик: заказ, файлы, материалы.
  3. Слой планирования строит план из текущих скиллов агента и оформляет его в ТГ.

Ничего не отправляется на биржу: это внутренний запуск работы.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import order_profiles
import planner_layer
import profile_switch

DEFAULT_TEMPLATE = "dev"
# Реальные шаблоны профилей на этой машине.
KNOWN_TEMPLATES = ("browser", "design", "dev", "retouch", "text")

# Авто-выбор шаблона по ключевым словам заказа.
_TEMPLATE_HINTS = (
    ("text", ("текст", "копирайт", "статья", "описание", "title", "seo-текст")),
    ("design", ("дизайн", "макет", "листовка", "баннер", "логотип", "фирменн", "презентац")),
    ("retouch", ("фото", "ретуш", "обработк", "изображени", "картинк")),
    ("browser", ("парсер", "автоматиз", "браузер", "скрап", "выгрузк", "бот")),
    ("dev", ("сайт", "код", "api", "скрипт", "сервер", "vps", "адаптив", "верстк")),
)


TRACKER_URL = os.environ.get("WINTASK_TRACKER") or "http://5.144.179.170:8080"
TELEGRAM_API = "https://api.telegram.org"

# Чат ленты заказов: только оттуда владелец может форкать профиль.
ORDER_CHAT_ID = "-1004478446318"
OWNER_ID = 353169388


def pick_template(title: str = "", description: str = "") -> str:
    """Подбирает шаблон по смыслу заказа, иначе отдаёт дефолт.

    Сначала смотрим ВЫПУЩЕННЫЕ шаблоны (собранные из выполненных заказов) —
    они точнее хардкода, потому что обучены на реальной работе. Если ничего
    не совпало, работают статические подсказки.
    """
    text = ("%s %s" % (title or "", description or "")).lower()
    try:
        import profile_graduation
        выученный = profile_graduation.match_template(title, description)
        if выученный:
            return выученный
    except Exception:
        pass
    for template, keys in _TEMPLATE_HINTS:
        for key in keys:
            if key in text:
                return template
    return DEFAULT_TEMPLATE


def _token(token: str | None = None) -> str:
    """Токен бота. По умолчанию — бот шлюза: он видит чат заказов и топики."""
    if token:
        return token
    try:
        import chat_handoff
        gateway = chat_handoff.gateway_token()
        if gateway:
            return gateway
    except Exception:
        pass
    path = Path(r"C:\Users\Administrator\AppData\Local\hermes\.env")
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("TELEGRAM_BOT_TOKEN="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("TELEGRAM_BOT_TOKEN не найден")


def build_payload(order: dict, *, evaluation: dict | None, files: list) -> dict:
    """Единый payload заказа для трекера: текст, оценка, файлы, материалы."""
    title = str(order.get("title") or "").strip()
    description = str(order.get("description") or "").strip()
    if not description:
        raise ValueError("У заказа нет текста ТЗ — запускать нечего.")

    return {
        "type": "order_start",
        "source": str(order.get("source") or ""),
        "external_id": str(order.get("external_id") or ""),
        "order_number": str(order.get("order_number") or ""),
        "title": title,
        "description": description,
        "price": order.get("price"),
        "project_url": str(order.get("project_url") or ""),
        "evaluation": evaluation,
        "files": [dict(f) for f in (files or [])],
        "delivery_id": uuid.uuid4().hex,
    }


def dispatch(order: dict, *, template: str = DEFAULT_TEMPLATE,
             chat_id=None, thread_id=None, files: list | None = None,
             evaluation: dict | None = None, owner_chat_id=None) -> dict:
    """Запускает заказ: профиль из шаблона → отправка в топик → план."""
    # Пустой шаблон = «подбери сам по смыслу заказа».
    if not template or template == DEFAULT_TEMPLATE:
        template = pick_template(order.get("title") or "", order.get("description") or "")

    try:
        payload = build_payload(order, evaluation=evaluation, files=files or [])
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    created = order_profiles.provision(
        dict(order), template,
        chat_id=owner_chat_id if owner_chat_id is not None else ORDER_CHAT_ID,
        user_id=int(order.get("user_id") or 0) or OWNER_ID,
    )
    if not created.get("ok"):
        return {"ok": False, "error": created.get("message") or "Профиль не создан"}

    profile = created.get("profile") or ""

    # ИЗОЛЯЦИЯ: конфиг вернулся к multiplex_profiles: false, поэтому единственный
    # рабочий механизм — последовательное переключение HERMES_HOME через switch().
    # Один шлюз обслуживает один профиль в момент времени; профили заказов не
    # пересекаются, пока выполняется только один заказ.
    try:
        switched = profile_switch.MANAGER.switch(
            profile,
            chat_id=owner_chat_id if owner_chat_id is not None else ORDER_CHAT_ID,
            user_id=int(order.get("user_id") or 0) or OWNER_ID)
        if not switched.get("ok"):
            return {"ok": False, "profile": profile,
                    "error": "Не переключил шлюз на профиль заказа: %s"
                             % (switched.get("message") or "неизвестная ошибка")}
    except Exception as exc:
        return {"ok": False, "profile": profile,
                "error": "Не переключил шлюз: %s" % str(exc)[:160]}

    # Отправку ведёт оркестратор: он сам создаёт топик и пишет туда от лица
    # @ds_cyber (бот шлюза не видит чужие чаты и не может писать от юзера).
    # chat_id/thread_id здесь — только чат ленты для проверки владельца.
    try:
        import cyberguse_orchestrator as orch
        result = orch.run_sync(
            order, profile_template=template,
            materials=files or [], evaluation_pass=evaluation,
            profile_hint=profile, create_profile=False)
        if result.get("ok"):
            result.setdefault("message",
                              "Профиль %s создан; заказ в топике." % profile)
        return result
    except Exception as exc:
        return {"ok": False, "profile": profile,
                "error": "Оркестратор недоступен: %s" % str(exc)[:160]}

    posted = telega_post_order(
        payload, chat_id=chat_id, thread_id=thread_id,
        caption=caption_for(payload, profile),
    )
    if not posted.get("ok"):
        return {"ok": False, "error": posted.get("error") or "Не отправили в топик",
                "profile": profile}

    plan = planner_layer.build_plan(
        skills=agent_skills(profile),
        order={"title": payload["title"], "description": payload["description"]},
    )
    plan_text = planner_layer.render(plan)

    sent_plan = telega_send(
        plan_text, chat_id=chat_id, thread_id=thread_id,
        keyboard=plan_keyboard(payload),
    )
    return {
        "ok": True,
        "profile": profile,
        "template": template,
        "message_id": posted.get("message_id"),
        "plan_sent": bool(sent_plan.get("ok")),
        "plan_steps": len(plan.get("steps") or []),
        "message": "Профиль %s создан из %s; заказ отправлен в топик." % (profile, template),
    }


def caption_for(payload: dict, profile: str) -> str:
    """Заголовок сообщения в топике: заказ и профиль."""
    files = payload.get("files") or []
    price = payload.get("price")
    price_text = (" · ₽%s" % price) if price not in (None, "") else ""
    parts = [
        "📦 <b>Заказ в работу</b>",
        str(payload.get("title") or "")[:120],
        str(payload.get("source") or "") + " · " + str(payload.get("external_id") or "") + price_text,
    ]
    if profile:
        parts.append("Профиль: <code>%s</code>" % profile)
    if files:
        parts.append("Файлов: %d" % len(files))
    return "\n".join(p for p in parts if p)


def agent_skills(profile: str) -> list:
    """Читает скиллы профиля Hermes (имена, без содержимого)."""
    root = Path(r"C:\Users\Administrator\AppData\Local\hermes\profiles") / str(profile or "")
    skills_dir = root / "skills"
    if not skills_dir.exists():
        return []
    names = []
    for entry in sorted(skills_dir.iterdir()):
        if entry.is_dir() and (entry / "SKILL.md").exists():
            names.append(entry.name)
        elif entry.is_file() and entry.suffix == ".md":
            names.append(entry.stem)
    return names


def telega_post_order(payload: dict, *, chat_id=None, thread_id=None,
                      caption: str = "") -> dict:
    """Отправляет заказ в топик через Bot API."""
    text = caption or str(payload.get("title") or "Заказ")
    if payload.get("description"):
        text += "\n\n" + str(payload["description"])[:3000]
    files = [f for f in (payload.get("files") or []) if f.get("path")]
    if files:
        text += "\n\n" + "\n".join(
            "• %s" % f.get("name") or "файл" for f in files[:10])
    result = telega_send(text, chat_id=chat_id, thread_id=thread_id)
    if result.get("ok") and files:
        # Файлы отправляем отдельными медиа-сообщениями в тот же топик.
        for item in files[:10]:
            telega_send_file(item, chat_id=chat_id, thread_id=thread_id)
    return result


def telega_send(text: str, *, chat_id=None, thread_id=None, keyboard=None) -> dict:
    """POST sendMessage. Возвращает {ok, message_id} или {ok: False, error}."""
    chat = chat_id if chat_id is not None else -1004434028499
    body = {
        "chat_id": int(chat),
        "text": str(text or "")[:4000],
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if thread_id is not None:
        body["message_thread_id"] = int(thread_id)
    if keyboard:
        body["reply_markup"] = keyboard
    return _api("sendMessage", body)


def telega_send_file(item: dict, *, chat_id=None, thread_id=None) -> dict:
    """Отправляет один файл документом в топик."""
    import mimetypes
    import os

    path = str(item.get("path") or "")
    if not path or not os.path.isfile(path):
        return {"ok": False, "error": "файл не найден"}

    name = str(item.get("name") or os.path.basename(path))
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    boundary = "----JobLockFile" + uuid.uuid4().hex
    chat = chat_id if chat_id is not None else -1004434028499

    chunks = []
    fields = {"chat_id": str(chat), "caption": ("📎 %s" % name)[:200]}
    if thread_id is not None:
        fields["message_thread_id"] = str(int(thread_id))
    for key, value in fields.items():
        chunks.append(
            ('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n'
             % (boundary, key, value)).encode("utf-8"))
    chunks.append(
        ('--%s\r\nContent-Disposition: form-data; name="document"; filename="%s"\r\n'
         'Content-Type: %s\r\n\r\n' % (boundary, name.replace('"', "_"), mime)).encode("utf-8"))
    chunks.append(Path(path).read_bytes() + b"\r\n")
    chunks.append(("--%s--\r\n" % boundary).encode("ascii"))

    req = urllib.request.Request(
        "%s/bot%s/sendDocument" % (TELEGRAM_API, _token()),
        data=b"".join(chunks),
        headers={"Content-Type": "multipart/form-data; boundary=%s" % boundary},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            return {"ok": bool(json.loads(response.read().decode("utf-8")).get("ok"))}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "error": "HTTP %s" % exc.code}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:120]}


def _api(method: str, body: dict) -> dict:
    """Обёртка над Bot API: возвращает ok/message_id/error, не бросает."""
    req = urllib.request.Request(
        "%s/bot%s/%s" % (TELEGRAM_API, _token(), method),
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = json.loads(exc.read().decode("utf-8")).get("description", "")
        except Exception:
            detail = str(exc.code)
        return {"ok": False, "error": detail or ("HTTP %s" % exc.code)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:150]}

    result = data.get("result") or {}
    return {
        "ok": bool(data.get("ok")),
        "message_id": result.get("message_id"),
        "error": data.get("description") or "",
    }


def plan_keyboard(payload: dict) -> dict:
    """Кнопки под планом: продолжить и открыть профиль."""
    return {
        "inline_keyboard": [
            [
                {"text": "▶️ Продолжить", "callback_data": "plan:run:%s" % payload.get("external_id")},
                {"text": "📋 Заказы", "callback_data": "plan:list"},
            ]
        ]
    }



if __name__ == "__main__":
    demo_order = {
        "source": "workzilla", "external_id": "0", "title": "Тест",
        "description": "Проверка кнопки", "price": 100,
    }
    print(json.dumps(build_payload(demo_order, evaluation=None, files=[]),
                     ensure_ascii=False)[:200])