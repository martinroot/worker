# -*- coding: utf-8 -*-
"""Страница настройки: галочками — биржи, на которых ведём активность.

Хранение: mll_settings.json ключ "биржи" = {"workzilla": true, ...}.
Эти галочки — единственный источник правды для цикла/парсеров.
Подключение: install(app) в app.py.
"""
from __future__ import annotations

import json
import os
from fastapi import Request

НАСТРОЙКИ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mll_settings.json")

БИРЖИ = (
    ("workzilla", "Workzilla", "поиск раз в 60 с, статусы фокус-заказа"),
    ("kwork", "Kwork", "лента проектов и мои услуги"),
    ("insolvo", "Insolvo", "лента проектов"),
    ("fl", "FL.ru", "лента проектов (крупные заказы)"),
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
        # по умолчанию: все включены
        биржи = {k: True for k, _, _ in БИРЖИ}
    return биржи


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


def страница() -> str:
    nav = ""
    try:
        from portal_nav import render_nav, NAV_CSS
        nav = render_nav("settings")
    except Exception:
        NAV_CSS = ""
        nav = '<a href="/" style="color:#7fa7e0">← Заказы</a>'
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
        '<button type="submit">Сохранить</button><div id="msg"></div></form>'
        '<script>const api=location.pathname.startsWith("/portal/")?"/portal":"";'
        'fetch(api+"/api/settings/exchanges").then(r=>r.json()).catch(()=>{});'
        'document.getElementById("f").onsubmit=async e=>{e.preventDefault();'
        'const body={};for(const cb of e.target.querySelectorAll("input"))'
        '{body[cb.name]=cb.checked;}'
        'const r=await fetch(api+"/api/settings/exchanges",{method:"POST",'
        'headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});'
        'const j=await r.json();document.getElementById("msg").textContent='
        'j.ok?"Сохранено: активны — "+j.активные.join(", "):"Ошибка сохранения";};'
        '</script></body></html>'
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
    print("settings_page: /settings, /api/settings/exchanges")
