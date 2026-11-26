# -*- coding: utf-8 -*-
"""Страница настройки: галочками — биржи, на которых ведём активность.

Хранение: mll_settings.json ключ "биржи" = {"workzilla": true, ...}.
Эти галочки — единственный источник правды для цикла/парсеров.
Подключение: install(app) в app.py.
"""
from __future__ import annotations

import html
import json
import os
from fastapi import Request

НАСТРОЙКИ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mll_settings.json")

БИРЖИ = (
    ("workzilla", "Workzilla", "поиск раз в 60 с, статусы фокус-заказа"),
    ("kwork", "Kwork", "лента проектов и мои услуги"),
    ("insolvo", "Insolvo", "лента проектов"),
    ("fl", "FL.ru", "лента проектов (крупные заказы)"),
    ("freelance_ru", "Freelance.ru", "публичная лента /task (25 свежих заказов)"),
    ("profi_ru", "Profi.ru", "новые заказы из авторизованной вкладки Profi.ru"),
    ("sandbox", "Песочница (демо-заказы)", "лента демо-заказов → мониторинг"),
)


def _прочитать() -> dict:
    try:
        with open(НАСТРОЙКИ, encoding="utf-8") as f:
            д = json.load(f)
    except Exception:
        д = {}
    биржи = д.get("биржи")
    if not isinstance(биржи, dict):
        биржи = {}
    # New integrations default on while preserving explicit owner choices.
    return {k: bool(биржи.get(k, True)) for k, _, _ in БИРЖИ}


def _записать(биржи: dict) -> None:
    try:
        with open(НАСТРОЙКИ, encoding="utf-8") as f:
            д = json.load(f)
    except Exception:
        д = {}
    д["биржи"] = {k: bool(биржи.get(k)) for k, _, _ in БИРЖИ}
    with open(НАСТРОЙКИ, "w", encoding="utf-8") as f:
        json.dump(д, f, ensure_ascii=False, indent=2)


def _активные() -> list[str]:
    return [k for k, v in _прочитать().items() if v]


def _html_галочки() -> str:
    биржи = _прочитать()
    строки = []
    for k, имя, описание in БИРЖИ:
        вкл = "checked" if биржи.get(k) else ""
        строки.append(
            f'<label class="row"><input type="checkbox" name="{k}" {вкл}>'
            f'<span><b>{имя}</b><br><small style="color:#7a8494">{описание}</small></span></label>'
        )
    return "\n".join(строки)



def _mll_js() -> str:
    from pathlib import Path as _P
    return (_P(__file__).with_name("mll_panel.js")).read_text(encoding="utf-8")


def _responses_js() -> str:
    from pathlib import Path as _P
    return (_P(__file__).with_name("responses_settings.js")).read_text(encoding="utf-8")


def страница() -> str:
    nav = ""
    try:
        from portal_nav import render_nav, NAV_CSS
        nav = render_nav("settings")
        mll_js = _mll_js()
        responses_js = _responses_js()
    except Exception:
        NAV_CSS = ""
        nav = '<a href="/" style="color:#7fa7e0">← Заказы</a>'
        mll_js = ""
        responses_js = ""
    from mll_filter import МОДЕЛИ as MLL_MODELS, настройки as MLL_SETTINGS
    model_options = "".join(
        '<option value="%s">%s</option>' % (html.escape(v, quote=True), html.escape(label))
        for v, label in MLL_MODELS)
    model_value = html.escape(str(MLL_SETTINGS()["model"]), quote=True)
    return (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>JobLock · Настройка бирж</title><style>' + NAV_CSS + '</style><style>'
        'body{font:14px/1.55 system-ui,Segoe UI,sans-serif;background:#0b1020;color:#e7eefc;margin:0}'
        '.wrap{max-width:640px;margin:0 auto;padding:18px}'
        'h1{font-size:20px} .row{display:flex;gap:10px;align-items:flex-start;'
        'border:1px solid #223;border-radius:10px;padding:12px;margin:8px 0;cursor:pointer}'
        '.row input{margin-top:3px;width:18px;height:18px;accent-color:#3DDC97}'
        'button{background:#2a6f4f;color:#fff;border:0;border-radius:8px;padding:10px 18px;'
        'font-size:14px;font-weight:700;cursor:pointer;margin-top:10px}'
        '#msg{color:#3DDC97;margin-top:10px;font-weight:600}</style></head><body>'
        f'<div class="wrap">{nav}<h1>Активность на биржах</h1>'
        '<form id="f">' + _html_галочки() +
        '<button type="submit" class="btn btn-success" style="margin-top:10px">Сохранить биржи</button><div id="msg"></div></form>' +
        '<div class="card-dark" id="responses-settings" style="background:#111a30;border:1px solid #223;border-radius:12px;padding:14px;margin-top:18px">'
        '<h2 style="font-size:16px;margin:0 0 10px">Отклики</h2>'
        '<p style="color:#9aa8bd">Test только заполняет форму. Live отправляет после нажатия «Откликнуться» в Telegram и требует включённого общего BID_MODE. AUTO откликается автоматически, без клика по каждой карточке; режим продолжает решать — отправлять или только заполнять форму.</p>' +
        '<div id="responseRows"><span class="text-secondary">Загружаю настройки…</span></div>'
        '<button type="button" id="responseSave">Сохранить настройки откликов</button><div id="responseMsg"></div></div>' +
        '<div class="card-dark" style="background:#111a30;border:1px solid #223;border-radius:12px;padding:14px;margin-top:18px">'
        '<h2 style="font-size:16px;margin:0 0 10px">MLL Pass 1 · Black/White</h2>'
        '<div class="row"><span><b>Модель Black/White</b><br>'
        '<input id="mllModel" list="mllModels" value="' + model_value + '" '
        'style="width:min(100%,460px);height:auto;margin-top:6px;background:#0b1020;color:#e7eefc;border:1px solid #223;border-radius:8px;padding:8px">'
        '<datalist id="mllModels">' + model_options + '</datalist><br>'
        '<small style="color:#7a8494">Выберите из списка или введите OpenRouter ID. GPT-6 Luna закрепляется за OpenAI Flex без fallback.</small></span></div>'
        '<div class="row"><span><b>Чёрный список</b> — маркеры отказа (скам, партнёрки, отзывы на картах, чужие аккаунты)<br>'
        '<textarea id="mllBlack" rows="4" style="width:100%;background:#0b1020;color:#e7eefc;border:1px solid #223;border-radius:8px;padding:8px"></textarea></span></div>'
        '<div class="row"><span><b>Белый список</b> — приоритетные категории<br>'
        '<textarea id="mllWhite" rows="3" style="width:100%;background:#0b1020;color:#e7eefc;border:1px solid #223;border-radius:8px;padding:8px"></textarea></span></div>'
        '<div class="row" style="gap:16px;align-items:center">'
        '<label>Пакет за раз: <input id="mllPack" type="number" min="1" max="50" style="width:70px;background:#0b1020;color:#e7eefc;border:1px solid #223;border-radius:6px;padding:4px"></label>'
        '<label>Интервал, мин: <input id="mllEvery" type="number" min="1" style="width:70px;background:#0b1020;color:#e7eefc;border:1px solid #223;border-radius:6px;padding:4px"></label>'
        '<button type="button" id="mllSave" class="btn btn-sm btn-success" style="margin:0">Сохранить MLL</button>'
        '<button type="button" id="mllRun" class="btn btn-sm btn-outline-secondary" style="margin:0">Оценить сейчас</button>'
        '<span id="mllMsg" style="color:#3DDC97;font-weight:600"></span></div>'
        '<div style="margin-top:10px"><b>Лог вызовов и стоимости</b>'
        '<table class="table table-dark table-sm" style="font-size:12px;margin-top:6px">'
        '<thead><tr><th>время</th><th>тип</th><th>заказ</th><th>вердикт</th><th>причина</th><th>tok in/out</th><th>$</th></tr></thead>'
        '<tbody id="mllLog"><tr><td colspan="7" class="text-secondary">—</td></tr></tbody></table></div>'
        '<script>const api=location.pathname.startsWith("/portal/")?"/portal":"";'
        'fetch(api+"/api/settings/exchanges").then(r=>r.json()).catch(()=>{});'
        'document.getElementById("f").onsubmit=async e=>{e.preventDefault();'
        'const body={};for(const cb of e.target.querySelectorAll("input"))'
        '{body[cb.name]=cb.checked;}'
        'const r=await fetch(api+"/api/settings/exchanges",{method:"POST",'
        'headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});'
        'const j=await r.json();document.getElementById("msg").textContent='
        'j.ok?"Сохранено: активны — "+j.активные.join(", "):"Ошибка сохранения";};'
                        '</script>'
        + '<script>' + responses_js + '</script><script>' + mll_js + '</script></body></html>'
    )


def install(application) -> None:
    from fastapi.responses import HTMLResponse, JSONResponse
    from fastapi import Request

    async def _post(req: Request):
        b = await req.json()
        биржи = _прочитать()
        биржи.update({k: bool(v) for k, v in (b or {}).items() if any(k == x for x, _, _ in БИРЖИ)})
        _записать(биржи)
        return JSONResponse({"ok": True, "биржи": _прочитать(), "активные": _активные()})

    application.get("/settings")(lambda: HTMLResponse(страница()))
    application.get("/api/settings/exchanges")(
        lambda: JSONResponse({"ok": True, "биржи": _прочитать(), "активные": _активные()}))
    application.post("/api/settings/exchanges")(_post)

    def _response_snapshot() -> dict:
        try:
            import offer_drafts
            reader = getattr(offer_drafts, "latest_response_check", None)
            check = reader("workzilla") if reader else None
        except Exception:
            check = None
        try:
            import bids
            global_mode = bids.effective_mode()
        except Exception:
            global_mode = "test"
        return {"workzilla_status": check or {}, "global_bid_mode": global_mode}

    def responses_get():
        import response_settings
        return JSONResponse({"ok": True, "responses": response_settings.load_settings(), **_response_snapshot()})

    async def responses_post(request: Request):
        import response_settings
        body = await request.json()
        try:
            saved = response_settings.save_settings(body.get("responses") if isinstance(body, dict) else None)
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        return JSONResponse({"ok": True, "responses": saved, **_response_snapshot()})

    application.get("/api/settings/responses")(responses_get)
    application.post("/api/settings/responses")(responses_post)

    async def responses_global_post(request: Request):
        """Глобальный предохранитель. live требует явного подтверждения."""
        import response_settings
        body = await request.json()
        mode = str((body or {}).get("mode") or "").strip().lower()
        confirm = bool((body or {}).get("confirm_live"))
        try:
            saved = response_settings.set_global_mode(mode, confirm_live=confirm)
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        return JSONResponse({"ok": True, "global_bid_mode": saved, **_response_snapshot()})

    application.post("/api/settings/responses/global")(responses_global_post)

    def mll_get():
        import mll_filter
        return JSONResponse({"ok": True, "mll": mll_filter.настройки()})

    async def mll_post(request: Request):
        b = await request.json()
        import mll_filter
        try:
            mll_filter.сохранить(b.get("mll") or {})
        except ValueError as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=400)
        return JSONResponse({"ok": True, "mll": mll_filter.настройки()})

    def mll_log():
        import mll_filter
        return JSONResponse({"ok": True, "log": mll_filter.лог_хвост(50)})

    async def mll_run():
        import mll_filter, asyncio
        r = await asyncio.to_thread(mll_filter.прогон)
        return JSONResponse({"ok": True, **r})

    application.get("/api/mll/settings")(mll_get)
    application.post("/api/mll/settings")(mll_post)
    application.get("/api/mll/log")(mll_log)
    application.post("/api/mll/run")(mll_run)
    print("settings_page: /settings, /api/settings/exchanges")
