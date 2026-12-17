# -*- coding: utf-8 -*-
"""MLL-фильтр заказов (владелец, 14.11):

  Пакетно оценивает новые заказы через OpenRouter (glm-5.3-flash, провайдер
  жёстко relace/fp4, fallback запрещён) по чёрному/белому спискам.
  Цель: отсекать скам, партнёрки, отзывы на картах и всё, где нужны чужие
  аккаунты. Фильтр итеративно улучшается — правила живут в настройках.

  Настройки (mll_settings.json → "mll"):
    model       — модель OpenRouter
    чёрный      — текст чёрного списка (маркеры отказа)
    белый       — текст белого списка (приоритетные категории)
    пакет       — сколько заказов оцениваем за один проход
    интервал_мин — как часто запускаем оценку
    цена_вход/цена_вых — $ за миллион токенов (для лога стоимости)

  Лог вызовов: portal/mll_log.jsonl (ts, заказ, вердикт, токены, стоимость).
"""
from __future__ import annotations

import datetime
import json
import urllib.request
from pathlib import Path

import mll_models

ЗДЕСЬ = Path(__file__).resolve().parent
НАСТРОЙКИ = ЗДЕСЬ / "mll_settings.json"
ЛОГ = ЗДЕСЬ / "mll_log.jsonl"
HERMES_ENV = Path(r"C:\Users\Administrator\AppData\Local\hermes\.env")
URL = "https://openrouter.ai/api/v1/chat/completions"
МОДЕЛИ = mll_models.MODEL_CHOICES

ПО_УМОЛЧАНИЮ = {
    "model": "z-ai/glm-5.3-flash",
    "чёрный": "скам, фишинг, партнёрские программы, отзывы на картах (Яндекс/Google), "
              "работа с чужими аккаунтами и аккаунтами сервисов, ставки/казино, дропы, "
              "крипто-схемы, продажа верификаций, накрутка, теневые схемы оплаты, "
              "Простое задание, Оформление дебетовой, Новичкам, звонок",
    "белый": "разработка сайтов и ботов, тексты и копирайтинг, дизайн и карточки товаров, "
             "парсинг и автоматизация (n8n), настройка серверов, SEO-тексты",
    "пакет": 10,
    "интервал_мин": 15,
    "цена_вход": 0.12,
    "цена_вых": 0.5,
}


def настройки() -> dict:
    try:
        д = json.loads(НАСТРОЙКИ.read_text(encoding="utf-8"))
    except Exception:
        д = {}
    м = д.get("mll") or {}
    out = dict(ПО_УМОЛЧАНИЮ)
    out.update({k: v for k, v in м.items() if v not in (None, "")})
    price_in,price_out=mll_models.price_per_million(str(out["model"]))
    if "цена_вход" not in м: out["цена_вход"]=price_in
    if "цена_вых" not in м: out["цена_вых"]=price_out
    return out


def сохранить(обновление: dict) -> dict:
    try:
        д = json.loads(НАСТРОЙКИ.read_text(encoding="utf-8"))
    except Exception:
        д = {}
    обновление=dict(обновление or {})
    if "model" in обновление:
        модель=str(обновление["model"]).strip()
        if not mll_models.valid_model_id(модель):
            raise ValueError("Некорректный OpenRouter model ID")
        обновление["model"]=модель
        цена_вход, цена_вых=mll_models.price_per_million(модель)
        обновление.setdefault("цена_вход", цена_вход)
        обновление.setdefault("цена_вых", цена_вых)
    д.setdefault("mll", {}).update({k: v for k, v in обновление.items() if k in ПО_УМОЛЧАНИЮ})
    НАСТРОЙКИ.write_text(json.dumps(д, ensure_ascii=False, indent=2), encoding="utf-8")
    return настройки()


def _ключ() -> str:
    if not HERMES_ENV.exists():
        raise RuntimeError("нет hermes .env")
    for line in HERMES_ENV.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("OPENROUTER_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"')
    raise RuntimeError("OPENROUTER_API_KEY не найден")


def вызвать(промпт: str) -> dict:
    """Один вызов OpenRouter. Возвращает {content, usage, cost_usd, raw}."""
    м = настройки()
    тело = {
        "model": м["model"],
        "messages": [{"role": "user", "content": промпт}],
        "reasoning": {"enabled": True},
        "provider": mll_models.provider_for_model(м["model"]),
        "temperature": 0.1,
    }
    req = urllib.request.Request(URL, data=json.dumps(тело, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + _ключ()})
    with urllib.request.urlopen(req, timeout=120) as r:
        d = json.loads(r.read().decode("utf-8"))
    content = mll_models.response_content(d)
    usage = d.get("usage") or {}
    cost = (usage.get("prompt_tokens", 0) / 1e6 * float(м["цена_вход"])
            + usage.get("completion_tokens", 0) / 1e6 * float(м["цена_вых"]))
    return {"content": content, "usage": usage, "cost_usd": round(cost, 6)}




def отзывная_задача(card: dict) -> bool:
    """Gate: only simple review surfaces (Отзовик, сайт, Банки.ру, клиники)."""
    text = " ".join(str(card.get(k) or "") for k in ("title", "description")).lower()
    if not any(m in text for m in (
        "отзыв", "отзывы", "рейтинг", "оценка организации", "оценка на сайте",
    )):
        return False
    hard = (
        "яндекс", "yandex", "карты", "google", "гугл", "2gis", "2гис",
        "авито", "ozon", "wildberries", " на вб", " wb ",
        "reddit", "trustpilot", "instagram", "накрут",
    )
    if any(b in text for b in hard):
        return False
    simple = (
        "отзовик", "otzovik", "irecommend", "ирекоменд",
        "на сайте", "сайт компании", "банки.ру", "согаз",
        "аптека", "клиник", "медиц", "готовый текст", "по инструкции",
    )
    return any(s in text for s in simple)


# Backwards-compatible name used by older tests/callers.
только_яндекс_отзыв = отзывная_задача

def build_batch_prompt(карточки: list, чёрный: str, белый: str) -> str:
    """Pass 1 is a hard out-of-scope gate; the positive list is never an allow-list."""
    lines=[]
    for i, card in enumerate(карточки):
        lines.append("[%d] id=%s price=%s\n%s" % (
            i,card["external_id"],card.get("price") or "-",
            (card.get("description") or card.get("title") or "")[:1500]))
    return (
        "Фильтр явных запретов для фриланс-заказов.\n"
        "ОТКАЗ (junk) только когда описание явно просит действие из чёрного списка: "
        + чёрный + ".\n"
        "Белый список — ЗАКРЫТЫЙ перечень: ok ТОЛЬКО если заказ явно относится к одному из его пунктов. "
        + белый + ".\n"
        "Всё, что не попадает в закрытый перечень, — junk, даже если это обычная цифровая работа. "
        "Не оставляй ok «на усмотрение» и не расширяй список по аналогии.\n"
        "Доступ к клиентскому аккаунту/системе самого заказчика — обычная предпосылка разработки и настройки. "
        "Необходимость доступа сама по себе не основание для junk; если нужны логин, права или материалы, "
        "поставь ok, чтобы Pass 2 записал вопрос заказчику.\n"
        "Отклоняй только если заказ явно просит продажу/передачу аккаунтов, массовые/фейковые аккаунты, "
        "несанкционированный доступ или обход бана/верификации, фейковые отзывы не с наших аккаунтов, накрутку лайков/подписчиков/голосов, спам, "
        "мошенничество или другое явно незаконное действие. Размещение отзывов на Яндекс.Картах с наших/предоставляемых аккаунтов — разрешённая работа, не накрутка. Не выводи нарушение только из слов «аккаунт» или «разные аккаунты».\n"
        'Ответ: JSON-массив строго [{"id":"<id из карточки>","v":"ok"|"junk","why":"до 10 слов"}]\n'
        "Ничего кроме массива.\n\nЗАКАЗЫ:\n" + "\n\n".join(lines)
    )


def прогон_батч(карточки: list, модель: str | None = None) -> dict:
    """Один вызов на весь пакет: короткие ID, вердикт одним словом, без reasoning."""

    м = настройки()
    модель = модель or м["model"]
    цена_вход,цена_вых=(float(м["цена_вход"]),float(м["цена_вых"])) if модель==м["model"] else mll_models.price_per_million(модель)
    промпт = build_batch_prompt(карточки, м["чёрный"], м["белый"])
    тело = {
        "model": модель,
        "messages": [{"role": "user", "content": промпт}],
        "reasoning": {"enabled": True, "max_tokens": 64},
        "provider": mll_models.provider_for_model(модель),
        "temperature": 0.1,
    }
    req = urllib.request.Request(URL, data=json.dumps(тело, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + _ключ()})
    with urllib.request.urlopen(req, timeout=180) as r:
        d = json.loads(r.read().decode("utf-8"))
    content = mll_models.response_content(d)
    usage = d.get("usage") or {}
    cost = (usage.get("prompt_tokens", 0) / 1e6 * цена_вход
            + usage.get("completion_tokens", 0) / 1e6 * цена_вых)
    return {"content": content, "usage": usage, "cost_usd": round(cost, 6), "model": модель}


def лог_запись(запись: dict) -> None:
    запись["ts"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    with ЛОГ.open("a", encoding="utf-8") as f:
        f.write(json.dumps(запись, ensure_ascii=False) + "\n")


def лог_хвост(n: int = 50) -> list[dict]:
    try:
        строки = ЛОГ.read_text(encoding="utf-8").splitlines()
    except Exception:
        return []
    out = []
    for стр in строки[-n:]:
        try:
            out.append(json.loads(стр))
        except Exception:
            continue
    return out[::-1]


def вердикт(карточка: dict) -> dict:
    """Оценка одной карточки: {вердикт: ok|junk, причина}."""
    if not отзывная_задача(карточка):
        return {"вердикт": "junk", "причина": "вне темы: не простые отзывы"}
    м = настройки()
    промпт = (
        "Ты фильтр заказов фриланса. Реши, брать ли заказ в работу.\n"
        "ОТКАЗАТЬ (junk), если заказ связан с: " + м["чёрный"] + ".\n"
        "ПРИОРИТЕТ (ok) ТОЛЬКО если заказ явно относится к: " + м["белый"] + ".\n"
        "Всё прочее — junk, даже если это цифровая работа; список закрытый.\n\n"

        "ЗАКАЗ:\n"
        f"Заголовок: {карточка.get('title') or ''}\n"
        f"Описание: {(карточка.get('description') or '')[:1500]}\n"
        f"Цена: {карточка.get('price') or 'не указана'}\n\n"
        'Ответь СТРОГО одним JSON без пояснений: '
        '{"вердикт":"ok"|"junk","причина":"кратко"}'
    )
    r = вызвать(промпт)
    try:
        текст = r["content"].strip()
        i, j = текст.find("{"), текст.rfind("}")
        пар = json.loads(текст[i:j + 1]) if i >= 0 and j > i else {}
    except Exception:
        пар = {}
    return {"вердикт": пар.get("вердикт") or ("junk" if "junk" in r["content"].lower() else "ok"),
            "причина": (пар.get("причина") or r["content"][:160]),
            "usage": r["usage"], "cost_usd": r["cost_usd"]}


def _синхронизировать_дубли_заказов(cur) -> int:
    """Mirror deduplicated marketplace cards so stale orders do not remain New."""
    cur.execute(
        "UPDATE orders o JOIN market_projects mp ON BINARY o.number=BINARY mp.order_number "
        "SET o.status='dublicate' WHERE mp.status='dublicate' "
        "AND o.status IN ('new','white','black')")
    return int(getattr(cur,"rowcount",0) or 0)


def пометить_дубли() -> int:
    """Дубли объявлений: та же биржа + тот же заголовок + цена → все, кроме
    первой, получают status='dublicate' в ленте и карточке orders."""
    import pymysql
    from app import DB as _DB
    c = pymysql.connect(**_DB, autocommit=True)
    cur = c.cursor()
    cur.execute(
        "SELECT source, LEFT(title, 120) t, price, COUNT(*) n, MIN(id) keep_id "
        "FROM market_projects "
        "GROUP BY source, LEFT(title, 120), price HAVING n > 1")
    дубли = cur.fetchall()
    всего = 0
    for д in дубли:
        cur.execute(
            "UPDATE market_projects SET status='dublicate', status_note='дубль объявления' "
            "WHERE source=%s AND LEFT(title,120)=%s AND price=%s AND status IN ('new','white','black') AND id>%s",
            (д["source"], д["t"], д["price"], д["keep_id"]))
        всего += cur.rowcount
    _синхронизировать_дубли_заказов(cur)
    c.close()
    return всего


def прогон() -> dict:
    """Один батч-вызов на пакет. Вердикты применяются к очереди и заказам."""
    м = настройки()
    пакет = int(м["пакет"])
    import pymysql
    from app import DB as _DB
    c = pymysql.connect(**_DB, autocommit=True)
    cur = c.cursor()
    биржи = (json.loads(НАСТРОЙКИ.read_text(encoding="utf-8")).get("биржи") or {})
    активные = tuple(k for k, v in биржи.items() if v)
    args: tuple = (пакет,)
    фильтр_бирж = ""
    if активные:
        фильтр_бирж = "AND source IN ({}) ".format(",".join(["%s"] * len(активные)))
        args = активные + (пакет,)
    дубли = пометить_дубли()
    if дубли:
        лог_запись({"тип": "дедупликация", "закрыто": дубли})
    cur.execute(
        "SELECT id, external_id, title, description, price, order_number FROM market_projects "
        "WHERE status='new' AND (analysis_json IS NULL OR analysis_json NOT LIKE '%%\"mll\"%%') "
        + фильтр_бирж + "LIMIT %s", args)
    строки = cur.fetchall()
    if not строки:
        c.close()
        return {"оценено": 0, "junk": 0, "cost_usd": 0}

    всего = len(строки)
    кандидаты = []
    вне_темы = []
    for стр in строки:
        if отзывная_задача(стр):
            кандидаты.append(стр)
        else:
            вне_темы.append(стр)
    for стр in вне_темы:
        try:
            d = json.loads(str(стр.get("analysis_json") or "{}"))
        except Exception:
            d = {}
        d["mll"] = {"вердикт": "junk", "причина": "вне темы: не простые отзывы"}
        cur.execute(
            "UPDATE market_projects SET status='black', status_note=%s, analysis_json=%s WHERE id=%s",
            ("вне темы: не простые отзывы", json.dumps(d, ensure_ascii=False), стр["id"]))
        лог_запись({"тип": "оценка", "external_id": стр["external_id"],
                    "title": стр["title"], "вердикт": "junk",
                    "причина": "вне темы: не простые отзывы"})
    if вне_темы:
        лог_запись({"тип": "яндекс-gate", "отсеяно": len(вне_темы)})
    if not кандидаты:
        c.close()
        return {"оценено": всего, "junk": len(вне_темы), "cost_usd": 0}
    строки = кандидаты

    карточки = [{"external_id": стр["external_id"], "title": стр["title"],
                 "description": стр["description"], "price": стр["price"]} for стр in строки]
    r = прогон_батч(карточки)
    ids = [str(стр["external_id"]) for стр in строки]
    пары = mll_models.parse_batch_array(r["content"], ids)
    по_id = mll_models.match_batch_results(ids, пары)

    prepared = []
    for стр in строки:
        внеш = str(стр["external_id"])
        v = по_id[внеш]
        вердикт = str(v.get("v") or "").strip().lower()
        if вердикт not in {"ok", "junk"}:
            raise ValueError(f"invalid pass1 verdict for {внеш}: {вердикт or 'empty'}")
        причина = (v.get("why") or "")[:160]
        prepared.append((стр, внеш, вердикт, причина))

    junk = sum(1 for _стр, _внеш, вердикт, _причина in prepared if вердикт == "junk")
    for стр, внеш, вердикт, причина in prepared:
        new_status = "white" if вердикт == "ok" else "black"
        cur.execute("UPDATE market_projects SET status=%s, status_note=%s, analysis_json=%s WHERE id=%s",
                    (new_status, причина,
                     json.dumps({"mll": вердикт, "reason": причина}, ensure_ascii=False), стр["id"]))
        if стр.get("order_number"):
            cur.execute("UPDATE orders SET status=%s WHERE number=%s",
                        (new_status, стр["order_number"]))
        лог_запись({"тип": "оценка", "external_id": внеш, "title": (стр["title"] or "")[:80],
                    "вердикт": вердикт, "причина": причина,
                    "tokens_in": r["usage"].get("prompt_tokens"),
                    "tokens_out": r["usage"].get("completion_tokens"),
                    "cost_usd": round(r["cost_usd"] / max(1, len(строки)), 6)})
    c.close()
    return {"оценено": всего, "junk": junk + len(вне_темы), "cost_usd": r["cost_usd"]}
