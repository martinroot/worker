"""Shared OpenRouter choices and deterministic provider/pricing rules for MLL passes."""
from __future__ import annotations

import json
import re

_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}/[A-Za-z0-9][A-Za-z0-9._:-]{0,95}$")


def valid_model_id(model: str) -> bool:
    value=(model or "").strip()
    return len(value)<=160 and bool(_MODEL_ID_RE.fullmatch(value))

MODEL_CHOICES = (
    ("tencent/hy4-flash", "HY4 Flash — Tencent (быстрая)"),
    ("z-ai/glm-5.3-flash", "GLM 5.3 Flash — Relace FP4"),
    ("z-ai/glm-5.3", "GLM 5.3 — Relace FP4"),
    ("z-ai/glm-4.7", "GLM 4.7 — Relace FP4"),
    ("openai/gpt-6-luna", "GPT-6 Luna — OpenAI Flex"),
    ("openai/gpt-6.1-sol", "GPT-6.1 Sol — дороже, лучше понимает ТЗ (отклики)"),
    ("openai/gpt-4o-mini", "GPT-4o mini"),
    ("google/gemini-2.5-flash", "Gemini 2.5 Flash"),
    ("anthropic/claude-3.5-haiku", "Claude 3.5 Haiku"),
    ("deepseek/deepseek-v4.1-flash", "DeepSeek V4.1 Flash"),
)

# USD per million tokens, matched to the explicitly selected OpenRouter route where known.
PRICE_PER_MILLION = {
    "tencent/hy4-flash": (0.035, 0.1405),  # OpenRouter, справка /api/v1/models
    "openai/gpt-6-luna": (0.05, 0.25),  # OpenAI Flex route
    "z-ai/glm-5.3-flash": (0.0399, 0.0784),
    "z-ai/glm-5.3": (0.079, 1.40),
    "z-ai/glm-4.7": (0.55, 2.20),
    "deepseek/deepseek-v4.1-flash": (0.02, 1.0),
    "openai/gpt-4o-mini": (0.15, 0.60),
    "google/gemini-2.5-flash": (0.10, 0.40),
    "anthropic/claude-3.5-haiku": (0.80, 4.00),
}


def provider_for_model(model: str) -> dict:
    """Pin known tested routes and disable provider fallbacks for every MLL request."""
    model=(model or "").strip()
    if model == "openai/gpt-6-luna":
        return {"only": ["openai/flex"], "allow_fallbacks": False}
    if model.startswith("z-ai/"):
        return {"only": ["relace/fp4"], "allow_fallbacks": False}
    # Custom models use OpenRouter's model-native route, but never provider fallbacks.
    return {"allow_fallbacks": False}


def price_per_million(model: str) -> tuple[float, float]:
    return PRICE_PER_MILLION.get(model, (0.12, 0.50))


def response_content(payload: dict) -> str:
    """Extract a chat completion or raise the provider's real error, not KeyError('choices')."""
    if not isinstance(payload, dict):
        raise RuntimeError("OpenRouter returned a non-object response")
    error = payload.get("error")
    if error:
        if isinstance(error, dict):
            code = error.get("code", "?")
            message = str(error.get("message") or "provider error")[:400]
            metadata = error.get("metadata") or {}
            error_type = metadata.get("error_type") if isinstance(metadata, dict) else None
            suffix = f" ({error_type})" if error_type else ""
            raise RuntimeError(f"OpenRouter error {code}{suffix}: {message}")
        raise RuntimeError(f"OpenRouter error: {str(error)[:400]}")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise RuntimeError(f"OpenRouter response missing choices; keys={','.join(sorted(payload.keys()))}")
    message = choices[0].get("message") or {}
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("OpenRouter response has empty message content")
    return content


def match_batch_results(expected_ids: list[str], items: list[dict]) -> dict[str, dict]:
    """Map results by exact source-qualified ID; allow a unique suffix only.

    17.11: модель вернула «Insolvo:938003», а в базе external_id = «938003».
    Матчер разбирал только суффикс после «-», поэтому пара Insolvo падала с
    «missing ids» каждый прогон, и очередь white не двигалась. Префикс биржи
    через «:» принимаем, но ТОЛЬКО если хвост однозначно определяет ID —
    иначе пришлось бы угадывать, а это хуже честной ошибки.
    """
    expected = [str(value) for value in expected_ids]
    indexed: dict[str, dict] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        key = str(item.get("id") or "").strip()
        if not key:
            continue
        if key in indexed:
            raise ValueError(f"duplicate model result id: {key}")
        indexed[key] = item
    # Префикс биржи в ответе модели («Insolvo:938003») — индексируем и по хвосту.
    by_tail: dict[str, list[str]] = {}
    for key in indexed:
        tail = str(key).rsplit(":", 1)[-1].rsplit("-", 1)[-1]
        by_tail.setdefault(tail, []).append(key)
    # Хвост после «:» или «-» — на случай, если модель приписала биржу.
    tails: dict[str, list[str]] = {}
    for key in expected:
        tail = str(key).rsplit(":", 1)[-1].rsplit("-", 1)[-1]
        tails.setdefault(tail, []).append(key)
    mapped: dict[str, dict] = {}
    missing = []
    for key in expected:
        item = indexed.get(key)
        if item is None:
            tail = str(key).rsplit(":", 1)[-1].rsplit("-", 1)[-1]
            candidates = by_tail.get(tail, [])
            if len(tails.get(tail, [])) == 1 and len(candidates) == 1:
                item = indexed.get(candidates[0])
        if item is None:
            missing.append(key)
        else:
            # Канонизируем ID: модель могла приписать биржу («Insolvo-937991»),
            # а валидатор и БД ждут ровно тот ID, который был в запросе.
            # Копируем, чтобы не менять входной список.
            if str(item.get("id")) != str(key):
                item = dict(item)
                item["id"] = str(key)
            mapped[key] = item
    if missing:
        raise ValueError("model batch result missing ids: " + ",".join(missing[:20]))
    return mapped


def parse_batch_array(text: str, expected_ids: list[str] | None = None) -> list[dict]:
    """Find a complete JSON result array inside plain, fenced, or trailing-prose output."""
    if not isinstance(text, str):
        raise ValueError("model output is not text")
    decoder = json.JSONDecoder()
    candidates = []
    coverage_errors = []
    for start, char in enumerate(text):
        if char != "[":
            continue
        try:
            value, _end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            continue
        if not isinstance(value, list):
            continue
        if expected_ids is not None:
            try:
                match_batch_results(expected_ids, value)
            except ValueError as exc:
                coverage_errors.append(str(exc))
                continue
        candidates.append(value)
    if candidates:
        return candidates[-1]
    if coverage_errors:
        raise ValueError(coverage_errors[-1])
    raise ValueError("model output contains no valid JSON array")


def validate_pass2_item(item: dict, expected_id: str, max_reply_chars: int = 1500) -> dict:
    """Validate one evaluation + reply result before any database write."""
    if not isinstance(item, dict):
        raise ValueError("Pass 2 item is not an object")
    if str(item.get("id") or "") != str(expected_id):
        raise ValueError("Pass 2 id mismatch")

    score = item.get("score")
    if isinstance(score, bool) or not isinstance(score, int) or not 0 <= score <= 100:
        raise ValueError("Pass 2 score must be an integer from 0 to 100")
    if item.get("verdict") not in {"ready", "reject"}:
        raise ValueError("Pass 2 verdict must be ready or reject")

    reply = item.get("reply_draft") or "Сделаю."  # отдельный вызов mll_reply

    risk = item.get("customer_risk_score")
    if risk is not None and (isinstance(risk, bool) or not isinstance(risk, int) or not 0 <= risk <= 100):
        raise ValueError("customer_risk_score must be null or an integer from 0 to 100")
    confidence = item.get("customer_risk_confidence")
    if confidence not in {"unknown", "low", "medium", "high"}:
        raise ValueError("customer_risk_confidence is invalid")
    if risk is None and confidence != "unknown":
        raise ValueError("unknown customer risk must use unknown confidence")
    reasons = item.get("customer_risk_reasons")
    if not isinstance(reasons, list) or len(reasons) > 6 or any(not isinstance(x, str) or len(x) > 200 for x in reasons):
        raise ValueError("customer_risk_reasons must be a short string list")

    quote = item.get("quote_range_rub")
    if quote is not None:
        if not isinstance(quote, dict):
            raise ValueError("quote_range_rub must be null or an object")
        low, high = quote.get("min"), quote.get("max")
        if (isinstance(low, bool) or not isinstance(low, (int, float)) or
                isinstance(high, bool) or not isinstance(high, (int, float)) or
                low < 0 or high < low):
            raise ValueError("quote_range_rub bounds are invalid")

    # Агентская выполнимость — число 0–100: 0 не тянет, 100 делает всё сам.
    agentic = item.get("agentic")
    if agentic is not None and (
            isinstance(agentic, bool) or not isinstance(agentic, int) or not 0 <= agentic <= 100):
        raise ValueError("agentic must be null or an integer from 0 to 100")
    agentic_reason = item.get("agentic_reason")
    if agentic_reason is not None and (
            not isinstance(agentic_reason, str) or len(agentic_reason) > 300):
        raise ValueError("agentic_reason must be a short string")

    return dict(item, reply_draft=reply.strip(), customer_risk_reasons=reasons[:6])

