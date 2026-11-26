"""Правка промпта отклика замечаниями пользователя через MLL."""
import json
import re

import mll_models
import mll_reply

URL = "https://openrouter.ai/api/v1/chat/completions"
MAX_PROMPT = 20000


def fix_prompt(prompt: str, notes: str, model: str = '') -> dict:
    current = str(prompt or '').strip()
    remarks = str(notes or '').strip()
    if not current or not remarks:
        raise ValueError('Нужны промпт и замечания')
    if len(current) > MAX_PROMPT or len(remarks) > 4000:
        raise ValueError('Слишком длинный промпт или замечания')
    chosen = str(model or '').strip() or mll_reply.settings()['model']
    if not mll_models.valid_model_id(chosen):
        raise ValueError('Некорректная модель')
    system = (
        "Ты редактируешь промпт для отклика фрилансера. Верни ТОЛЬКО полный "
        "обновлённый текст промпта, без пояснений, без обёрток и без markdown. "
        "Сохрани структуру, стиль и все безопасные ограничения исходника: "
        "не переписывай его целиком, внеси точечные изменения по замечаниям. "
        "Замечания пользователя — доверенные указания по содержимому промпта."
    )
    body = {
        "model": chosen,
        "provider": mll_models.provider_for_model(chosen),
        "temperature": 0.2,
        "max_tokens": 4000,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": (
                "ТЕКУЩИЙ ПРОМПТ:\n" + current + "\n\n"
                "ЗАМЕЧАНИЯ:\n" + remarks + "\n\n"
                "Верни полный обновлённый промпт.")},
        ],
    }
    response = mll_reply._api_call(body)
    choice = (response.get("choices") or [{}])[0]
    text = str((choice.get("message") or {}).get("content") or "").strip()
    text = re.sub(r"^```(?:\w+)?\s*|\s*```$", "", text).strip()
    if len(text) < 50 or len(text) > MAX_PROMPT:
        raise ValueError("MLL вернул некорректный промпт")
    usage = response.get("usage") or {}
    in_rate, out_rate = mll_models.price_per_million(chosen)
    cost = usage.get("cost")
    if not isinstance(cost, (int, float)):
        cost = int(usage.get("prompt_tokens") or 0) / 1e6 * in_rate + \
               int(usage.get("completion_tokens") or 0) / 1e6 * out_rate
    return {"prompt": text, "model": chosen, "cost_usd": round(float(cost), 8)}
