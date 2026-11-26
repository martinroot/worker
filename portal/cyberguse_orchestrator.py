# -*- coding: utf-8 -*-
"""Оркестрация заказа через userbot @ds_cyber.

Зачем userbot, а не бот: **боты не видят сообщений других ботов**. Если
Hermes-бот должен прочитать сообщение в топике, отправить его должен человек.
Поэтому оркестратором выступает юзер-аккаунт @ds_cyber (Telethon-сессия): он
создаёт топик, кладёт туда заказ, файлы и план, после чего профиль Hermes
начинает работать в этом топике и видит контекст.

Цепочка:
  1. Профиль из шаблона (order_profiles.provision).
  2. Топик в форуме от лица @ds_cyber (CreateForumTopic).
  3. Сообщение в топик: заказ + материалы + файлы.
  4. CoT-план от слоя оркестрации, оформленный в ТГ.

Секреты (TG_API_ID/HASH, сессия) берутся из wintask_watch.env и не логируются.
"""
from __future__ import annotations

import asyncio
import json
import os
import random
from pathlib import Path

import deep_plan
import order_message
import order_profiles
import operator_card
import order_topic_registry
import planner_layer
import topic_cleaner

BASE = Path(os.environ.get("WINTASK_WATCH_DIR") or r"C:\sites\joblock\wintask_watch")
EXEC_CHAT = -1004489232913
SESSION_FILE = BASE / "session.session"
MAX_PLAN_TEXT = 3800

ORCHESTRATOR_PROMPT = (
    "Ты — оркестратор заказов. Работаешь ОТ ЛИЦА пользователя @ds_cyber: "
    "именно ты пишешь сообщения в топик, потому что боты не читают сообщения "
    "других ботов — если напишет бот, Hermes его не увидит.\n"
    "Порядок на каждый заказ:\n"
    "1. Подготовь материалы: текст заказа, файлы, оценку, историю.\n"
    "2. Создай топик с понятным названием (номер заказа + суть).\n"
    "3. Отправь в топик сообщение с заказом и материалами — сам, своим аккаунтом.\n"
    "4. Составь план пошагово: что делаем, какими скиллами, как проверяем результат.\n"
    "5. Дальше в топике работает профиль Hermes — он видит всё, что ты написал.\n"
    "Пиши кратко и по делу. Не пересказывай ТЗ целиком, не лей воду. "
    "Не выдумывай доступы и результаты."
)


def env(name: str, default: str = "") -> str:
    """Читает секрет из wintask_watch.env (значения никогда не печатаем)."""
    path = BASE / "wintask_watch.env"
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip()
    except Exception:
        pass
    return os.environ.get(name, default)


def topic_title(order: dict) -> str:
    """Название топика — единый источник с реестром (чтобы поиск совпадал)."""
    return order_topic_registry.topic_title(order)


def build_plan_text(*, skills: list, order: dict, materials: list | None = None,
                    history: list | None = None) -> str:
    """CoT-план для ТГ: этапы, скиллы, материалы, критерий готовности."""
    base = planner_layer.build_plan(
        skills=skills or [],
        order={"title": order.get("title") or "", "description": order.get("description") or ""},
    )
    lines = ["🧭 <b>План выполнения</b>", ""]
    goal = str(base.get("goal") or "").strip()
    if goal:
        lines.append(goal)
        lines.append("")

    for step in base.get("steps") or []:
        skill = str(step.get("skill") or "").strip()
        suffix = (" · <i>%s</i>" % skill) if skill else ""
        lines.append("%d. %s%s" % (step.get("n"), step.get("do"), suffix))

    mats = [str(m) for m in (materials or []) if m]
    if mats:
        lines.append("")
        lines.append("📎 <b>Материалы:</b> %d" % len(mats))
        for m in mats[:6]:
            lines.append("• %s" % m)

    if history:
        lines.append("")
        lines.append("🕘 <b>История:</b> %d сообщ." % len(history))

    lines.append("")
    lines.append("🤖 <b>Исполнитель:</b> @ds_cyber → профиль Hermes")
    lines.append("✅ <b>Готово, когда:</b> результат в топике и заказчик принял работу.")

    text = "\n".join(lines)
    # HTML-эскейп для Telegram
    for src, dst in (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;")):
        text = text.replace(src, dst)
    # Возвращаем наши теги
    for tag in ("b", "i"):
        text = text.replace("&lt;%s&gt;" % tag, "<%s>" % tag)
        text = text.replace("&lt;/%s&gt;" % tag, "</%s>" % tag)
    return text[:MAX_PLAN_TEXT]


async def connect():
    """Подключает userbot-сессию @ds_cyber."""
    from telethon import TelegramClient

    if not SESSION_FILE.exists():
        raise RuntimeError("Сессия userbot не найдена: %s" % SESSION_FILE)
    api_id = int(env("TG_API_ID", "0"))
    api_hash = env("TG_API_HASH")
    if not api_id or not api_hash:
        raise RuntimeError("Нет TG_API_ID/TG_API_HASH в wintask_watch.env")

    client = TelegramClient(str(SESSION_FILE), api_id, api_hash)
    await client.connect()
    if not await client.is_user_authorized():
        raise RuntimeError("Сессия @ds_cyber не авторизована")
    return client


async def _create_topic(client, peer, title: str, random_id: int) -> int | None:
    """Создаёт топик. Возвращает id топика или None (топик удалён/сбой)."""
    from telethon.tl.functions.messages import CreateForumTopicRequest

    try:
        res = await client(CreateForumTopicRequest(
            peer=peer, title=title, random_id=random_id))
    except Exception as exc:
        print("cyberguse: топик не создан: %s" % str(exc)[:120])
        return None

    # id топика = id первого сообщения в нём
    for upd in getattr(res, "updates", []) or []:
        msg = getattr(upd, "message", None)
        if msg is None:
            msg = getattr(upd, "message", None) or upd
        mid = getattr(msg, "id", None)
        if mid:
            return int(mid)
    return None


async def _list_topics(client, peer) -> list:
    """Список топиков форума: [{id, title}]."""
    from telethon.tl.functions.messages import GetForumTopicsRequest

    try:
        res = await client(GetForumTopicsRequest(
            peer=peer, offset_date=None, offset_id=0, offset_topic=0, limit=100))
    except Exception as exc:
        print("cyberguse: не смог прочитать топики: %s" % str(exc)[:100])
        return []

    out = []
    for t in getattr(res, "topics", []) or []:
        out.append({"id": getattr(t, "id", None),
                    "title": getattr(t, "title", "") or ""})
    return out


async def _topic_messages(client, peer, topic_id: int) -> list:
    """Сообщения топика. Нужны, чтобы отличить пустой топик от грязного."""
    try:
        return list(await client.get_messages(peer, reply_to=topic_id, limit=100))
    except Exception as exc:
        print("cyberguse: не смог прочитать сообщения топика %s: %s"
              % (topic_id, str(exc)[:100]))
        return []


async def _cleanup_topic(client, peer, topic_id: int) -> bool:
    """Чистит сообщения топика, но НЕ удаляет сам топик.

    DeleteTopicHistoryRequest удаляет топик целиком. DeleteHistory на канале
    не трогает топики. Поэтому удаляем явным списком id через
    DeleteMessagesRequest — работает внутри топика форума.
    """
    return await topic_cleaner.clear_topic(client, peer, int(topic_id))


async def _pin(client, peer, message) -> bool:
    """Закрепляет карточку оператора в топике."""
    from telethon.tl.functions.messages import UpdatePinnedMessageRequest

    msg_id = getattr(message, "id", None)
    if not msg_id:
        return False
    try:
        await client(UpdatePinnedMessageRequest(
            peer=peer, id=int(msg_id), silent=True))
        return True
    except Exception as exc:
        print("cyberguse: не закрепил карточку: %s" % str(exc)[:110])
        return False


def _model_of(profile: str) -> str:
    """Модель профиля из его config.yaml."""
    path = Path(r"C:\Users\Administrator\AppData\Local\hermes\profiles") \
        / str(profile or "") / "config.yaml"
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("model:"):
                return line.split(":", 1)[1].strip().strip('"\'')
    except Exception:
        pass
    try:
        import mll2
        return str(mll2.настройки().get("model") or "")
    except Exception:
        return ""


async def _send(client, peer, text: str, **kwargs):
    """Отправка сообщения от лица пользователя."""
    return await client.send_message(peer, text, parse_mode="html", **kwargs)


async def _send_file(client, peer, path: str, caption: str = "", **kwargs):
    """Отправка файла от лица пользователя."""
    return await client.send_file(peer, path, caption=caption,
                                  parse_mode="html", **kwargs)


async def orchestrate(order: dict, *, profile_template: str = "",
                      materials: list | None = None,
                      history: list | None = None,
                      skills: list | None = None,
                      evaluation_pass: dict | None = None,
                      profile_hint: str = "",
                      create_profile: bool = True) -> dict:
    """Полная инициализация заказа: профиль → топик → сообщение → план.

    `create_profile=False` — профиль уже создан вызывающим (start_order.dispatch),
    второй раз форкать не нужно.
    """
    if not str(order.get("description") or "").strip():
        return {"ok": False, "error": "У заказа нет ТЗ — запускать нечего."}

    if not profile_template:
        import start_order
        profile_template = start_order.pick_template(
            order.get("title") or "", order.get("description") or "")

    # Профиль мог создать вызывающий (start_order.dispatch) — тогда не форкаем.
    if create_profile or not profile_hint:
        created = order_profiles.provision(
            dict(order), profile_template,
            chat_id=start_chat_id(), user_id=start_user_id())
        if not created.get("ok"):
            return {"ok": False, "error": created.get("message") or "Профиль не создан"}
        profile = created.get("profile") or ""
    else:
        profile = profile_hint

    client = await connect()
    try:
        peer = await client.get_entity(EXEC_CHAT)
        title = topic_title(order)

        # Один заказ = один ЧИСТЫЙ топик. Очистка ненадёжна (DeleteTopicHistory
        # уносит топик целиком, DeleteMessages из топика не удаляет), поэтому:
        # пустой топик переиспользуем, грязный — заменяем новым.
        existing = await _list_topics(client, peer)
        topic_id = order_topic_registry.find_topic_for_order(existing, order)
        if topic_id:
            msgs = await _topic_messages(client, peer, topic_id)
            if topic_cleaner.can_reuse(topic_id=topic_id, messages=msgs):
                print("cyberguse: переиспользую пустой топик %s" % topic_id)
            else:
                print("cyberguse: топик %s грязный (%d сообщ.) — создаю новый"
                      % (topic_id, len(msgs)))
                topic_id = None
        if not topic_id:
            topic_id = await _create_topic(
                client, peer, title, random.randrange(1, 2 ** 62))
        if not topic_id:
            return {"ok": False, "error": "Топик не создан", "profile": profile}

        if skills is None:
            skills = _skills_of(profile)

        # КАРТОЧКА ОПЕРАТОРА — первой, до инициализации агента, с закрепом.
        card = operator_card.build(order, {
            "profile": profile,
            "template": profile_template,
            "model": _model_of(profile),
            "skills": skills,
            "orchestrator": "@ds_cyber",
            "topic_id": topic_id,
        })
        card_msg = await _send(client, peer, card, reply_to=topic_id)
        await _pin(client, peer, card_msg)

        # Сообщение с заказом: пишет ЧЕЛОВЕК, чтобы Hermes-бот его увидел.
        # Ссылку на биржу не шлём — агент работает по материалам.
        body = order_message.build(order, profile=profile, files=materials)
        await _send(client, peer, body, reply_to=topic_id)

        # ТЗ заказчика — отдельным сообщением, от его лица.
        await _send(client, peer, order_message.build_brief(order), reply_to=topic_id)

        # Файлы — строго в тот же топик, что и заказ (reply_to обязателен).
        sent_files = []
        for item in order_message.split_files(materials):
            path = item["path"]
            if not Path(path).is_file():
                print("cyberguse: файл не найден: %s" % path[:60])
                continue
            try:
                await _send_file(client, peer, path,
                                 caption="📎 %s" % item["name"],
                                 reply_to=topic_id)
                sent_files.append(item["name"])
            except Exception as exc:
                print("cyberguse: файл не ушёл: %s" % str(exc)[:100])

        plan_text = deep_plan.build(skills=skills or [], order=order)
        await _send(client, peer, plan_text, reply_to=topic_id)

        return {
            "ok": True, "profile": profile, "topic_id": topic_id,
            "topic_title": title, "files_sent": len(sent_files),
            "message": "Топик %s создан, заказ и план отправлены от лица @ds_cyber"
                       % topic_id,
        }
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass


def _esc(value: str) -> str:
    return (str(value or "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _skills_of(profile: str) -> list:
    """Скиллы профиля Hermes (имена)."""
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


def start_chat_id():
    """Чат ленты заказов: только оттуда владелец может форкать профиль."""
    return "-1004478446318"


def start_user_id() -> int:
    return 353169388


def run_sync(order: dict, *, profile_template: str = "",
             materials: list | None = None, history: list | None = None,
             skills: list | None = None, evaluation_pass: dict | None = None,
             profile_hint: str = "", create_profile: bool = True) -> dict:
    """Синхронная обёртка: работает и из скрипта, и из async-цикла FastAPI.

    `asyncio.run` падает, если цикл событий уже запущен (FastAPI). Поэтому
    уводим корутину в отдельный поток со своим циклом.
    """
    coro = orchestrate(order, profile_template=profile_template,
                       materials=materials, history=history, skills=skills,
                       evaluation_pass=evaluation_pass,
                       profile_hint=profile_hint,
                       create_profile=create_profile)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    result: dict = {}

    def worker():
        try:
            result.update(asyncio.run(coro))
        except Exception as exc:
            result.update({"ok": False, "error": str(exc)[:200]})

    import threading
    thread = threading.Thread(target=worker, daemon=True, name="cyberguse")
    thread.start()
    thread.join(timeout=300)
    if thread.is_alive():
        return {"ok": False, "error": "Оркестрация не уложилась в 5 минут"}
    return result


if __name__ == "__main__":
    demo = {"source": "workzilla", "external_id": "0", "title": "Тест",
            "description": "Проверка оркестратора", "price": 100,
            "project_url": "https://client.work-zilla.com/freelancer/0"}
    print(json.dumps(build_plan_text(
        skills=["joblock-active-order"], order=demo, materials=["brief.pdf"]),
        ensure_ascii=False)[:400])