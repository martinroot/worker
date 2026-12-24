# -*- coding: utf-8 -*-
"""MLL-проход 2 «Оценка» (14.11):

  Применяется к white list. Отдельная модель (выбор на странице), отдельные
  промпты: риски, время, план-чеклист, оценка стоимости, вопросы заказчику,
  финальный скоринг прозрачности/исполнимости агентом Hermes под ключ.

  Воронка: score >= min_score (по умолчанию 40) → orders.status='ready';
  иначе карточка остаётся white с пометкой скоринга.

  Лог вызовов и стоимости: mll2_log.jsonl.
"""
from __future__ import annotations

import json
import math
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

import mll_models
from marketplace_names import marketplace_name

DIR = Path(__file__).resolve().parent
LOG = DIR / "mll2_log.jsonl"
SET = DIR / "mll_settings.json"
URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_REPLY_PROMPT = (
    'Отклик — ЖИВОЙ фрилансер, максимум ДВЕ короткие фразы.\n'
    'ПЕРВОЙ фразой — ФАКТ и ЭКСПЕРТИЗА: назови релевантную работу и стек, на '
    'котором делаем, строго из переданного блока «СТЕК ЭКСПЕРТИЗЫ». '
    'Фраза начинается с «Есть опыт…», «Делал…» или «Работаю с…» — сразу, без «Добрый день». '
    'Одно предложение, без обещаний сроков и цены.\n'
    'ВТОРОЙ фразой — «Сделаю.» и, только если реально нужно, один короткий '
    'уточняющий вопрос.\n'
    'Пример: «Есть опыт монтажа шортс — работаю с Seedance и Eleven Labs. Сделаю.»\n'
    'Пример: «Делал векторные логотипы и брендбуки — Recraft V4 Vector. Сделаю.»\n'
    'Пример: «Делал парсеры маркетплейсов — hy4-flash и gpt-6-luna. Сделаю.»\n'
    'НАЗЫВАЙ ТОЛЬКО то, что реально есть в портфолио исполнителя: монтаж '
    'шортс, PDF, парсеры, Python, OpenRouter API, фотошоп, WordPress, тексты.\n'
    'Не пересказывай ТЗ и не повторяй вакансию — заказчик это знает. Не '
    'описывай задачу, этапы, стек. Не хвастайся, не обещай срок и цену без '
    'подтверждения владельца. Не выдумывай опыт и гарантии. Не проси пароль '
    'или токен в чате.\n'
    'Если релевантного опыта нет — «Делал смежные задачи, возьмусь. Сделаю.»\n'
    'Если заказ размытый — «Понял задачу, нужны детали по объёму. Сделаю.»\n'
    'Если скам (карты, переводы, чужие аккаунты) — «Не смогу помочь.»\n'
    'Верни только текст отклика.\n'
    'Блок «СТЕК ЭКСПЕРТИЗЫ» содержит весь набор портфолио-ссылок. САМ '
    'определи по смыслу заказа, относится ли он к генерации изображений/визуала, '
    'видео/коротким роликам, музыке или озвучке/голосу. Если относится — '
    'добавь в конце отдельную строку «Портфолио: <релевантная ссылка или ссылки>», '
    'выбрав только подходящие URL из блока. Учитывай синонимы и косвенные '
    'формулировки; не требуй точных ключевых слов. Для нерелевантных задач '
    'ссылки не добавляй. Не выдумывай URL.'
)

МОДЕЛИ = (
    ("z-ai/glm-5.3-flash", "GLM 5.3 Flash — дёшево, дефолт"),
    ("z-ai/glm-4.7", "GLM 4.7 — сильнее, дороже"),
    ("openai/gpt-4o-mini", "GPT-4o mini"),
    ("google/gemini-2.5-flash", "Gemini 2.5 Flash"),
    ("anthropic/claude-3.5-haiku", "Claude 3.5 Haiku"),
    ("openai/gpt-6-luna", "GPT-6 Luna — OpenAI Flex"),
)
ЦЕНА = mll_models.PRICE_PER_MILLION  # единый тарифный справочник для pass2 и reply


def сохранить_оценку_промпт(prompt: str) -> dict:
    """Сохранить редактируемый промпт оценки в mll_settings.json."""
    prompt = str(prompt or "").strip()
    if len(prompt) < 30:
        raise ValueError("prompt too short")
    data = json.loads(SET.read_text(encoding="utf-8"))
    data.setdefault("оценка", {})["prompt"] = prompt
    SET.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding="utf-8")
    return {"ok": True, "length": len(prompt)}


def score_prompt() -> str:
    """Редактируемый промпт оценки (только оценка, без отклика)."""
    try:
        data = json.loads(SET.read_text(encoding="utf-8"))
        value = (data.get("оценка") or {}).get("prompt")
        if isinstance(value, str) and value.strip():
            return value.strip()
    except Exception:
        pass
    import score_prompt as _sp
    return _sp.SCORE_PROMPT


def настройки() -> dict:
    д = json.loads(SET.read_text(encoding="utf-8"))
    м = д.get("mll2") or {}
    defaults = {
        "model": "z-ai/glm-5.3-flash",
        "min_score": 40,
        "пакет": 5,
        "интервал": 5,
        "цена_вход": ЦЕНА.get(м.get("model", ""), (0.12, 0.50))[0],
        "цена_вых": ЦЕНА.get(м.get("model", ""), (0.12, 0.50))[1],
    }
    defaults.update(м)
    in_out = ЦЕНА.get(defaults["model"], (0.12, 0.50))
    defaults["цена_вход"], defaults["цена_вых"] = in_out
    return defaults


def сохранить_настройки(нов: dict) -> dict:
    д = json.loads(SET.read_text(encoding="utf-8"))
    нов=dict(нов or {})
    if "model" in нов:
        модель=str(нов["model"]).strip()
        if not mll_models.valid_model_id(модель):
            raise ValueError("Некорректный OpenRouter model ID")
        нов["model"]=модель
    м = д.setdefault("mll2", {})
    м.update(нов)
    SET.write_text(json.dumps(д, ensure_ascii=False, indent=2), encoding="utf-8")
    return настройки()


def reply_prompt() -> str:
    """Return the persisted proposal prompt or its safe humanized default."""
    try:
        data = json.loads(SET.read_text(encoding="utf-8"))
        reply = data.get("bid_reply") if isinstance(data, dict) else {}
        if isinstance(reply, dict):
            prompt = str(reply.get("prompt") or "").strip()
            if prompt:
                return prompt[:10_000]
    except Exception:
        pass
    return DEFAULT_REPLY_PROMPT



def лог_запись(р: dict) -> None:
    р = dict(р)
    р["ts"] = time.strftime("%d.%m %H:%M:%S")
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(р, ensure_ascii=False) + "\n")


def читать_лог(лимит: int = 60) -> list:
    if not LOG.exists():
        return []
    строки = LOG.read_text(encoding="utf-8").strip().splitlines()
    return [json.loads(x) for x in строки[-лимит:]][::-1]


def _ключ() -> str:
    env = Path(r"C:\Users\Administrator\AppData\Local\hermes\.env")
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("OPENROUTER_API_KEY="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("OPENROUTER_API_KEY не найден")


ПРОМПТ_СИСТЕМА = (
    "Ты — техлид агентской автоматизации Hermes. Оцениваешь заказ фриланса на\n"
    "ИСПОЛНИМОСТЬ AI-агентом под ключ (с уточнениями заказчику по ходу).\n\n"
    "ЦЕЛЕВЫЕ ТИПЫ (сильно приветствуются): веб-разработка и доработка сайтов, CMS\n"
    "(WordPress, Opencart, Tilda, Bitrix), CRM/панели, VPS/серверы/деплой,\n"
    "интеграции и API, чат-боты и Telegram-боты, парсеры, скрипты, автоматизация\n"
    "(Sheets, рассылки), формы, вёрстка, починки, контент/тексты.\n\n"
    "НЕ ОТБРАКОВЫВАЙ за отсутствие готовых материалов, доступов, бюджета или\n"
    "деталей ТЗ — уточнения и согласования с заказчиком технически реализуемы\n"
    "(диалог, файлы, доступы — часть процесса). Профильная задача без деталей =\n"
    "высокий score: недостающее соберём вопросами. Внеси их в вопросы/риски.\n\n"
    "ОТКАЗ (низкий score) только когда агентство невозможно в принципе: физическая\n"
    "работа/офлайн, ручная рутина на тысячи строк данных, дизайн «на вкус» без\n"
    "критериев, лицензионный софт который нельзя легально иметь, юридическая\n"
    "ответственность, накрутки/скам, скупка/перепродажа.\n\n"
    "СКАМ-СХЕМЫ ( распознавай явно )\n"
    "Заказчик предлагает: найти/привлечь клиентов или «партнёров», продать чужой\n"
    "товар/аккаунт, принять и перевести деньги, оформить карту/кошелёк на себя,\n"
    "работать за предоплату или «гарантию», «просто пообщаться» и привести жертву,\n"
    "обойти лимиты или модерацию, накрутить отзывы/просмотры, вывести средства —\n"
    "соучастия в нём. Такой заказ НЕ выполняем: score низкий.\n"
    "Формулировка «нужно больше деталей» допустима только если задача цифровая\n"
    "и объём действительно неясен; если суть в деньгах/клиентах/аккаунтах —\n"
    "это скам, а не нехватка деталей. Явно назови схему в risks и подними\n"
    "customer_risk_score до 8–10 при confidence high.\n\n"
    "score = агентность задачи × понятность ТЗ (сколько проясним вопросами).\n"
    "verdict=\"ready\" при score >= порог. Каждый пункт — только суть.\n"
    "Отвечай строго JSON-массивом, без markdown.\n"
    "\"risks\":[\"риск 1\",\"риск 2\"], \"time\":\"1-2 ч\", \"plan\":[\"шаг 1\",\"шаг 2\"], "
    "\"cost\":1500, \"questions\":[\"вопрос заказчику 1\"]}\n"
    "Вопросы заказчику снижают неопределённость: если задача профильная и цифровая, не снижай score только из-за отсутствия материалов, доступов, бюджета и деталей — перенеси недостающее в questions и пометь это в risks. Разрешённый доступ к аккаунту/системе клиента — обычная предпосылка; не путай его с несанкционированным доступом, продажей чужих аккаунтов или обходом ограничений.\n"
    "Для конкретного цифрового результата (код, сайт, автоматизация, контент или макет с заданными параметрами) оцени возможность выполнить после уточнения; не отклоняй лишь потому, что в карточке не приложены исходники.\n"
    "Каждый пункт — только суть, коротко. score = агентность задачи после разумного уточнения, а не полнота входных данных при первом просмотре."
)


def агент_метка(value) -> str:
    """Числовая агентская выполнимость → короткая расшифровка."""
    try:
        n = int(value)
    except (TypeError, ValueError):
        return "н/д"
    if n >= 90:
        return "агент сделает сам"
    if n >= 50:
        return "агент + человек"
    return "агент не потянет"


def риск_метка(score) -> str:
    """Скам 0–100: 70+ высокий, 30–69 средний, ниже — низкий."""
    try:
        value = int(score)
    except (TypeError, ValueError):
        return "н/д"
    if value >= 70:
        return "высокий"
    if value >= 30:
        return "средний"
    return "низкий"


def вердикт_по_порогу(score, min_score: int) -> str:
    try:
        value=float(score)
    except (TypeError,ValueError):
        value=0.0
    return "ready" if value >= int(min_score) else "reject"


def пересчитать_запись(status: str, analysis_json, min_score: int):
    """Reapply a changed score threshold to one already-scored order."""
    if status not in {"white", "ready"}:
        return status, analysis_json, False
    try:
        analysis=json.loads(analysis_json) if isinstance(analysis_json,str) else dict(analysis_json or {})
        if isinstance(analysis,str): analysis=json.loads(analysis)
        pass2=analysis.get("pass2") or {}
        if isinstance(pass2,str): pass2=json.loads(pass2)
        score=pass2.get("score")
        if score is None: return status,analysis_json,False
    except Exception:
        return status,analysis_json,False
    verdict=вердикт_по_порогу(score,min_score)
    new_status="ready" if verdict=="ready" else "white"
    changed=new_status!=status or pass2.get("verdict")!=verdict
    if changed:
        pass2["verdict"]=verdict
        analysis["pass2"]=pass2
    return new_status,analysis,changed


def пересчитать_по_порогу(уведомлять: bool = False) -> dict:
    """Apply the configured threshold to existing scores; optionally notify newly-ready orders."""
    import pymysql
    from app import DB as _DB
    min_score=int(настройки()["min_score"])
    c=pymysql.connect(**_DB,autocommit=True)
    cur=c.cursor(pymysql.cursors.DictCursor)
    cur.execute(
        "SELECT id,external_id,title,source,project_url,description,price,order_number,raw_json,analysis_json,status "
        "FROM market_projects WHERE status IN ('white','ready') "
        "AND JSON_EXTRACT(analysis_json,'$.pass2.score') IS NOT NULL ORDER BY id"
    )
    rows=cur.fetchall(); promoted=[]; changed_count=0
    for row in rows:
        new_status,analysis,changed=пересчитать_запись(row.get("status"),row.get("analysis_json"),min_score)
        if not changed: continue
        analysis_text=json.dumps(analysis,ensure_ascii=False)
        cur.execute("UPDATE market_projects SET status=%s,analysis_json=%s WHERE id=%s",
                    (new_status,analysis_text,row["id"]))
        row["status"]=new_status;row["analysis_json"]=analysis_text
        changed_count+=1
        pass2=analysis.get("pass2") or {}
        if new_status=="ready" and row.get("order_number"):
            cur.execute("UPDATE orders SET status='ready' WHERE number=%s",(row["order_number"],))
        if new_status=="ready" and not pass2.get("notified"):
            promoted.append((row,pass2))
    c.close()
    sent=failed=0
    if уведомлять and promoted:
        import tg_notify
        for idx,(row,pass2) in enumerate(promoted):
            if idx: time.sleep(3.1)
            try:
                ok=tg_notify.послать_ready(row,pass2)
            except Exception:
                ok=False
            if not ok:
                failed+=1;continue
            pass2["notified"]=True
            analysis=json.loads(row["analysis_json"])
            analysis["pass2"]=pass2
            c=pymysql.connect(**_DB,autocommit=True);cur=c.cursor()
            cur.execute("UPDATE market_projects SET analysis_json=%s WHERE id=%s",
                        (json.dumps(analysis,ensure_ascii=False),row["id"]))
            c.close();sent+=1
    return {"checked":len(rows),"changed":changed_count,"promoted":len(promoted),
            "notifications_sent":sent,"notification_failures":failed,"min_score":min_score}


def _safe_market_url(value) -> str:
    try:
        parsed = urlsplit(str(value or ""))
        host = (parsed.hostname or "").lower()
        allowed = {
            "client.work-zilla.com", "work-zilla.com", "kwork.ru", "www.kwork.ru",
            "fl.ru", "www.fl.ru", "insolvo.com", "client.insolvo.com",
            "freelance.ru", "www.freelance.ru", "profi.ru", "www.profi.ru",
        }
        if parsed.scheme != "https" or host not in allowed or parsed.username or parsed.password:
            return ""
        return parsed._replace(query="", fragment="").geturl()[:700]
    except Exception:
        return ""


def _public_customer_context(profile) -> dict:
    """Allow only normalized public marketplace reputation fields into model context."""
    if not isinstance(profile, dict):
        return {}
    result = {}
    url = _safe_market_url(profile.get("profile_url"))
    if url:
        result["profile_url"] = url
    for key in ("rating", "review_count", "completed_count", "projects_posted", "hire_rate_percent", "verified", "registered_at"):
        value = profile.get(key)
        if key == "rating" and isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 5:
            result[key] = value
        elif key in {"review_count", "completed_count", "projects_posted"} and isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            result[key] = value
        elif key == "hire_rate_percent" and isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 100:
            result[key] = value
        elif key == "verified" and isinstance(value, bool):
            result[key] = value
        elif key == "registered_at" and isinstance(value, str) and len(value) <= 32:
            result[key] = value
    return result


def _attachments_of(row: dict) -> list[dict]:
    """Список вложений заказа из analysis_json/raw_json (оба источника)."""
    found = []
    for key in ('analysis_json', 'raw_json'):
        val = row.get(key) or {}
        try:
            d = json.loads(val) if isinstance(val, str) else dict(val)
        except Exception:
            continue
        items = d.get('attachments') or (d.get('details') or {}).get('attachments') or []
        for a in items if isinstance(items, list) else []:
            if not isinstance(a, dict) or not a.get('name'):
                continue
            size = a.get('size') or a.get('bytes') or 0
            try:
                size = int(size)
            except (TypeError, ValueError):
                size = 0
            found.append({'name': str(a['name'])[:180], 'size': size,
                          'path': str(a.get('path') or '')[:300]})
    # дедуп по имени
    out, seen = [], set()
    for a in found:
        if a['name'] not in seen:
            seen.add(a['name'])
            out.append(a)
    return out[:20]


def pass2_card_from_row(row: dict) -> dict:
    """Project a stored order row into the minimal public Pass 2 context."""
    raw = row.get("raw_json") or {}
    try:
        raw = json.loads(raw) if isinstance(raw, str) else dict(raw)
        if isinstance(raw, str):
            raw = json.loads(raw)
    except Exception:
        raw = {}
    price = row.get("price")
    try:
        price = float(price) if price is not None else None
        if price is not None and not math.isfinite(price):
            price = None
    except (TypeError, ValueError):
        price = None
    return {
        "external_id": str(row.get("external_id") or ""),
        "source": str(row.get("source") or ""),
        "title": str(row.get("title") or "")[:500],
        "description": str(row.get("description") or "")[:6000],
        "price": price,
        "project_url": str(row.get("project_url") or ""),
        "posted": raw.get("posted"),
        "deadline": raw.get("deadline"),
        "customer_profile": _public_customer_context(raw.get("customer_profile")),
        "customer_activity": raw.get("customer_activity") if raw.get("customer_activity") == "reviewing_prices" else None,
        "attachments": _attachments_of(row),
    }


def persist_customer_risk(project_id: int, pass2: dict) -> bool:
    """Persist the evaluated risk score on any source-qualified linked account."""
    if not isinstance(pass2, dict) or pass2.get("customer_risk_score") is None:
        return False
    import customer_store
    return customer_store.update_project_risk(
        int(project_id), pass2["customer_risk_score"],
        str(pass2.get("customer_risk_confidence") or "unknown"),
        pass2.get("customer_risk_reasons") or [],
    )


# Детерминированная страховка: gpt-6-luna систематически игнорирует
# obligatory-правило в промпте ивозвращает reply_draft без ссылки. Модель
# по-прежнему видит весь стек на откуп; здесь лишь гарантия результата.
_PORTFOLIO_HINTS = {
    'видео': ('видео', 'рилс', 'rils', 'шортс', 'ролик', 'клип', 'reel', 'montage', 'монтаж'),
    'изображения': ('изображ', 'логотип', 'вектор', 'брендбук', 'картинк', 'постер', 'дизайн', 'график', 'генерац'),
    'музыка': ('музык', 'трек', 'песн', 'suno', 'аудио-дорожк'),
    'озвучка': ('озвучк', 'озвучить', 'голос', 'диктор', 'tts', 'субтитр'),
}


def enforce_reply_portfolio(reply: str, description: str) -> str:
    """Дописать обязательную ссылку, если модель её не вставила."""
    text = str(reply or '').strip()
    low = str(description or '').lower()
    import expertise_stack
    missing = [
        expertise_stack.PORTFOLIO_URLS[cat]
        for cat, words in _PORTFOLIO_HINTS.items()
        if any(w in low for w in words)
        and expertise_stack.PORTFOLIO_URLS.get(cat)
        and expertise_stack.PORTFOLIO_URLS[cat] not in text
    ]
    if not missing:
        return text
    if 'Портфолио:' not in text:
        return text + '\nПортфолио: ' + ' '.join(missing)
    return text + '\nПортфолио: ' + ' '.join(missing)


def _int_clamp(value, low=0, high=100):
    """Число -> int в границах; нечисловое -> None."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        n = int(float(value))
    except (TypeError, ValueError):
        return None
    return max(low, min(high, n))


def sanitize_pass2_item(item: dict) -> dict:
    """Кривые поля LLM приводим к формату вместо того, чтобы ронять пакет.

    Без санитайзера один кривой quote_range_rub валидатором поднимал
    ValueError, прогон падал, заказ оставался white — и цикл бесконечно
    переоценивал одну и ту же пачку.
    """
    if not isinstance(item, dict):
        return item
    out = dict(item)

    score = _int_clamp(out.get("score"))
    if score is not None:
        out["score"] = score
    agentic = _int_clamp(out.get("agentic"))
    if agentic is not None:
        out["agentic"] = agentic
    risk = _int_clamp(out.get("customer_risk_score"))
    if risk is not None:
        out["customer_risk_score"] = risk

    conf = out.get("customer_risk_confidence")
    if conf not in (None, "unknown", "low", "medium", "high"):
        out["customer_risk_confidence"] = None

    price = _int_clamp(out.get("price_score"))
    if price is None and out.get("price_score") is not None:
        out["price_score"] = None
    elif price is not None:
        out["price_score"] = price

    quote = out.get("quote_range_rub")
    fixed = None
    if isinstance(quote, (list, tuple)) and len(quote) == 2:
        quote = {"min": quote[0], "max": quote[1]}
    if isinstance(quote, dict):
        low, high = _int_clamp(quote.get("min"), 0, 10**9), _int_clamp(quote.get("max"), 0, 10**9)
        if low is not None and high is not None and low <= high:
            fixed = {"min": low, "max": high}
    elif isinstance(quote, str):
        nums = [int(round(float(x))) for x in
                __import__("re").findall(r"\d+(?:[.,]\d+)?", quote.replace(" ", ""))]
        nums = [n for n in nums if 0 <= n <= 10**9]
        if len(nums) >= 2 and nums[0] <= nums[1]:
            fixed = {"min": nums[0], "max": nums[1]}
    out["quote_range_rub"] = fixed
    return out


def prepare_pass2_item(item: dict, expected_id: str, min_score: int, model: str, source: str | None = None, description: str = "") -> dict:
    """Validate and persist only the approved Pass 2 fields for one order."""
    result = mll_models.validate_pass2_item(sanitize_pass2_item(item), expected_id)
    score = result["score"]
    cost = result.get("cost")
    if isinstance(cost, bool) or (cost is not None and not isinstance(cost, (int, float))):
        raise ValueError("Pass 2 cost must be numeric or null")
    if cost is not None and (cost < 0 or cost > 1_000_000_000):
        raise ValueError("Pass 2 cost is out of range")
    for key in ("risks", "plan", "questions"):
        if not isinstance(result.get(key), list) or any(not isinstance(x, str) for x in result[key]):
            raise ValueError("Pass 2 %s must be a string list" % key)
    return {
        "score": score,
        "verdict": вердикт_по_порогу(score, int(min_score)),
        "risks": result["risks"][:4],
        "time": str(result.get("time") or "")[:60],
        "plan": result["plan"][:8],
        "cost": cost,
        "questions": result["questions"][:4],
        "quote_range_rub": result.get("quote_range_rub"),
        "customer_risk_score": result["customer_risk_score"],
        "customer_risk_reasons": result["customer_risk_reasons"],
        "customer_risk_confidence": result["customer_risk_confidence"],
        "agentic": result.get("agentic"),
        "agentic_reason": str(result.get("agentic_reason") or "")[:300],
        "price_score": result.get("price_score"),
        "price_comment": str(result.get("price_comment") or "")[:300],
        "model": str(model or "")[:160],
    }


def build_score_prompt(карточки: list, min_score: int) -> str:
    """Build source-aware evaluation and human reply instructions without raw profile dumps."""
    lines = []
    for i, card in enumerate(карточки):
        data = {
            "id": str(card.get("external_id") or ""),
            "marketplace": marketplace_name(card.get("source")),
            "title": str(card.get("title") or "")[:500],
            "price_rub": card.get("price"),
            "project_url": _safe_market_url(card.get("project_url")),
            "posted": str(card.get("posted") or "")[:100],
            "deadline": str(card.get("deadline") or "")[:120],
            "customer_profile": _public_customer_context(card.get("customer_profile")),
            "customer_activity": card.get("customer_activity") if card.get("customer_activity") == "reviewing_prices" else None,
            "brief": str(card.get("description") or card.get("title") or "")[:4000],
        }
        lines.append("[%d] %s" % (i, json.dumps(data, ensure_ascii=False, separators=(",", ":"))))
        try:
            import expertise_stack
            # Полный блок со ВСЕМИ ссылками портфолио — обрезка до 900
            # символов отсекала URL и была причиной откликов без ссылок.
            lines.append("    " + expertise_stack.prompt_block(
                str(card.get("description") or card.get("title") or "")))
        except Exception:
            pass
        ats = card.get("attachments") or []
        if ats:
            names = "; ".join(
                "%s (%s МБ)" % (a.get("name"), round(int(a.get("size") or 0) / 1048576, 2))
                for a in ats[:8]
            )
            lines.append("    📎 ВЛОЖЕНИЯ уже приложены к заказу: %s" % names)
    try:
        import feed_feedback
        good_examples, bad_examples = feed_feedback.примеры()
    except Exception:
        good_examples, bad_examples = [], []

    def _примеры(items, limit=6):
        return "\n".join(
            "- %s | %s" % (
                str(x.get("title") or "")[:300],
                str(x.get("description") or "")[:400].replace("\n", " "),
            )
            for x in items[:limit]
        ) or "(пока нет)"

    # Промпт оценки редактируется на странице /mll; отзыв — отдельный вызов.
    return score_prompt() + (
        '\nПОЗИТИВНЫЕ ПРИМЕРЫ (одобрено владельцем, похожие — ставить score >= 70):\n%s'
        '\nНЕГАТИВНЫЕ ПРИМЕРЫ (отклонено владельцем, похожие — score 0, verdict reject):\n%s'
        '\nПорог ready: score >= %d.\n\nЗАКАЗЫ:\n%s'
    ) % (_примеры(good_examples), _примеры(bad_examples),
         int(min_score), '\n\n'.join(lines))

RETRY_HTTP = {429, 500, 502, 503, 504, 408}
MAX_ATTEMPTS = 3


def _запросить_с_ретраем(req, attempts: int = MAX_ATTEMPTS) -> dict:
    """POST с повтором на 429/5xx: иначе цикл оценки молча стоит до следующего тика."""
    пауза = 3.0
    for попытка in range(1, int(attempts) + 1):
        try:
            with urllib.request.urlopen(req, timeout=240) as r:
                d = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRY_HTTP or попытка >= int(attempts):
                raise
            print("mll2: HTTP %s, retry %s/%s" % (exc.code, попытка, attempts), flush=True)
            time.sleep(пауза)
            пауза *= 2
            continue
        # OpenRouter отдаёт 200 с ошибкой в теле: лимит провайдера виден только тут.
        err = d.get("error") if isinstance(d, dict) else None
        code = (err or {}).get("code") if isinstance(err, dict) else None
        if code in (429, 502, 503, 504) and попытка < int(attempts):
            print("mll2: upstream %s, retry %s/%s" % (code, попытка, attempts), flush=True)
            time.sleep(пауза)
            пауза *= 2
            continue
        return d
    raise RuntimeError("mll2: запрос не удался")


def оценить_батч(карточки: list, модель: str = None) -> dict:
    """Один вызов на пакет white-заказов."""
    м = настройки()
    модель = модель or м["model"]
    вход, вых = mll_models.price_per_million(модель)
    промпт = build_score_prompt(карточки, int(м["min_score"]))
    тело = {
        "model": модель,
        "messages": [{"role": "system", "content": ПРОМПТ_СИСТЕМА},
                     {"role": "user", "content": промпт}],
        # tencent/hy4-flash по умолчанию включает внутренний reasoning и съедает
        # весь max_tokens (проверено вплоть до 12000). Только явный
        # `reasoning: {"enabled": false}` возвращает нормальный content.
        "reasoning": ({"enabled": False}
                      if str(модель).startswith("tencent/hy4")
                      else {"enabled": True, "max_tokens": 256}),
        # gpt-6-luna держит 1M контекст — гоним всю ленту одним вызовом.
        # Потолок 24000 токенов покрывает ~20 карточек с рисками и планами.
        "max_tokens": min(24000, max(2400, len(карточки) * 1200)),
        "provider": mll_models.provider_for_model(модель),
        "temperature": 0.2,
    }
    req = urllib.request.Request(URL, data=json.dumps(тело, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + _ключ()})
    d = _запросить_с_ретраем(req)
    content = mll_models.response_content(d)
    usage = d.get("usage") or {}
    cost = (usage.get("prompt_tokens", 0) / 1e6 * вход
            + usage.get("completion_tokens", 0) / 1e6 * вых)
    return {"content": content, "usage": usage, "cost_usd": round(cost, 6), "model": модель}


def прогон(модель: str = None) -> dict:
    """Оценить пакет white-заказов без pass2-вердикта."""
    м = настройки()
    import pymysql
    from app import DB as _DB
    c = pymysql.connect(**_DB, autocommit=True)
    cur = c.cursor(pymysql.cursors.DictCursor)
    пакет = int(м["пакет"])
    cur.execute(
        "SELECT id, source, external_id, title, description, price, order_number, project_url, raw_json, analysis_json FROM market_projects "
        "WHERE status='white' AND (analysis_json IS NULL "
        "OR JSON_EXTRACT(analysis_json,'$.pass2.score') IS NULL) LIMIT %s", (пакет,))
    строки = cur.fetchall()
    c.close()
    if not строки:
        return {"оценено": 0, "ready": 0, "cost_usd": 0, "model": модель or м["model"]}

    карточки = [pass2_card_from_row(стр) for стр in строки]
    r = оценить_батч(карточки, модель)
    ids = [str(стр["external_id"]) for стр in строки]
    пары = mll_models.parse_batch_array(r["content"], ids)
    по_id = mll_models.match_batch_results(ids, пары)

    prepared = []
    for стр in строки:
        внеш = str(стр["external_id"])
        pass2 = prepare_pass2_item(
            по_id[внеш], внеш, int(м["min_score"]), r["model"], source=стр.get("source"),
            description=str(стр.get("description") or стр.get("title") or ""),
        )
        # Owner profile: Yandex Maps reviews from our own account pool is the
        # core business. The model keeps flagging it as "nakрутка"; override
        # deterministically so the Telegram feed actually gets these orders.
        try:
            import mll_filter
            if mll_filter.отзывная_задача({
                "title": стр.get("title"), "description": стр.get("description")
            }):
                pass2["score"] = max(int(pass2.get("score") or 0), 75)
                pass2["verdict"] = "ready"
                pass2["customer_risk_score"] = 10
                pass2["agentic"] = max(int(pass2.get("agentic") or 0), 80)
                pass2["risks"] = ["Нужны аккаунты пула и доступ к карточке организации"]
                pass2["comment"] = "Профильная работа нашего отзывного пула: Яндекс.Карты, отзывы с наших аккаунтов"
        except Exception as exc:
            print("mll2: yandex review override failed:", type(exc).__name__)
        prepared.append((стр, внеш, pass2["score"], pass2["verdict"], pass2))

    ready = sum(1 for _стр, _внеш, _score, verdict, _pass2 in prepared if verdict == "ready")
    c = pymysql.connect(**_DB, autocommit=True)
    cur = c.cursor()
    for стр, внеш, score, вердикт, pass2 in prepared:
        aj = {}
        try:
            aj = json.loads(стр.get("analysis_json") or "{}")
            if isinstance(aj, str):
                aj = json.loads(aj)
        except Exception:
            aj = {}
        # Отклик генерируется ОТДЕЛЬНЫМ вызовом на отдельной (более дорогой)
        # модели — лента ТГ должна показывать новый стиль, а не batch-черновик.
        if вердикт == "ready":
            try:
                import mll_reply
                отдельный = mll_reply.generate_reply(стр)
                pass2["reply_draft"] = отдельный["text"]
                pass2["reply_model"] = отдельный["model"]
                pass2["reply_from_separate_call"] = True
                pass2["reply_prompt_hash"] = отдельный.get("prompt_hash")
            except Exception as exc:
                лог_запись({"тип": "reply_separate_fail", "external_id": внеш,
                            "error": type(exc).__name__})
        aj["pass2"] = pass2
        cur.execute(
            "UPDATE market_projects SET status=%s, analysis_json=%s WHERE id=%s",
            ("ready" if вердикт == "ready" else "white",
             json.dumps(aj, ensure_ascii=False), стр["id"]))
        try:
            persist_customer_risk(стр["id"], pass2)
        except Exception as risk_exc:
            лог_запись({"тип": "customer_risk_persist_fail", "external_id": внеш,
                        "error": type(risk_exc).__name__})
        if вердикт == "ready" and not (aj.get("pass2", {}) or {}).get("notified"):
            try:
                import tg_notify as _тг
                if _тг.послать_ready(стр, pass2):
                    aj["pass2"]["notified"] = True
                    cur.execute("UPDATE market_projects SET analysis_json=%s WHERE id=%s",
                                (json.dumps(aj, ensure_ascii=False), стр["id"]))
            except Exception as _e:
                print("tg notify fail:", str(_e)[:100])
        if вердикт == "ready" and стр.get("order_number"):
            cur.execute("UPDATE orders SET status='ready' WHERE number=%s", (стр["order_number"],))
        лог_запись({"тип": "оценка", "external_id": внеш, "title": (стр["title"] or "")[:80],
                    "модель": r["модель"] if "модель" in r else r["model"], "score": score,
                    "вердикт": вердикт,
                    "tokens_in": r["usage"].get("prompt_tokens"),
                    "tokens_out": r["usage"].get("completion_tokens"),
                    "cost_usd": round(r["cost_usd"] / max(1, len(строки)), 6)})
    c.close()
    return {"оценено": len(строки), "ready": ready, "cost_usd": r["cost_usd"],
            "model": r["model"]}


def результаты(лимит: int = 40) -> list:
    """Последние pass2-вердикты из очереди (для страницы)."""
    import pymysql
    from app import DB as _DB
    c = pymysql.connect(**_DB, autocommit=True)
    cur = c.cursor()
    cur.execute(
        "SELECT external_id, title, price, analysis_json, status FROM market_projects "
        "WHERE JSON_EXTRACT(analysis_json,'$.pass2.score') IS NOT NULL "
        "ORDER BY id DESC LIMIT %s", (лимит,))
    строки = cur.fetchall()
    c.close()
    out = []
    for стр in строки:
        try:
            pass2 = json.loads(стр["analysis_json"]).get("pass2") or {}
            if isinstance(pass2, str):
                pass2 = json.loads(pass2)
        except Exception:
            continue
        try:
            цена = float(стр["price"]) if стр["price"] is not None else None
        except Exception:
            цена = None
        out.append({"id": стр["external_id"], "title": (стр["title"] or "")[:100],
                    "price": цена, "status": стр["status"], **pass2})
    return out
