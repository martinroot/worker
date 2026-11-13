# -*- coding: utf-8 -*-
"""Страница /sandbox: артефакты песочницы как мониторимый сайт.

Показывает последний jobsy-заказ с сессией агента: статус, файлы, код.
Подключение: install(app) в app.py.
"""
from __future__ import annotations

import json
import html as _html
import urllib.request
from pathlib import Path

WORKSPACE = Path(r"C:\var\lib\jobsy\data\workspace\sessions")
JOBSY = "http://127.0.0.1:8000"


def _заказы() -> list[dict]:
    try:
        with urllib.request.urlopen(JOBSY + "/api/orders", timeout=15) as r:
            return json.loads(r.read().decode("utf-8")).get("orders", [])
    except Exception:
        return []


def _сессия_заказа(number: str) -> Path | None:
    """Папка сессии по заказу: ищем по session_id в state.json заказа."""
    jf = Path(r"C:\var\lib\jobsy\data\orders") / number / "state.json"
    try:
        д = json.loads(jf.read_text(encoding="utf-8"))
        sid = str(д.get("session_id") or "")
        if sid:
            p = WORKSPACE / sid
            if p.exists():
                return p
    except Exception:
        pass
    # fallback: самая свежая папка сессии
    папки = [p for p in WORKSPACE.iterdir() if p.is_dir()] if WORKSPACE.exists() else []
    return max(папки, key=lambda p: p.stat().st_mtime) if папки else None


def страница() -> str:
    заказы = [o for o in _заказы() if str(o.get("title", "")).startswith("SANDBOX")]
    заказы.sort(key=lambda o: o.get("created_at") or "", reverse=True)
    блоки = []
    for o in заказы[:3]:
        номер = o.get("number", "")
        sess = _сессия_заказа(номер)
        файлы_html = ""
        if sess:
            for f in sorted(sess.iterdir()):
                if f.is_file() and f.suffix in (".py", ".md", ".txt", ".json"):
                    тело = _html.escape(f.read_text(encoding="utf-8", errors="replace")[:6000])
                    файлы_html += (
                        f'<details style="margin:8px 0"><summary style="cursor:pointer">'
                        f'<b>{_html.escape(f.name)}</b> ({f.stat().st_size} Б)</summary>'
                        f'<pre style="background:#0e1420;color:#d6e2f0;padding:10px;'
                        f'overflow:auto;max-height:420px;font-size:12px">{тело}</pre></details>'
                    )
        блоки.append(
            f'<div style="border:1px solid #2a3550;border-radius:10px;padding:12px;margin:12px 0">'
            f'<b>{_html.escape(номер)}</b> — {_html.escape(o.get("title") or "")} '
            f'<span style="color:#3DDC97;font-weight:700">{_html.escape(o.get("status") or "")}</span>'
            f'<div style="color:#8fa0b8;font-size:12px;margin:6px 0">'
            f'{_html.escape(str(sess) if sess else "сессия не найдена")}</div>'
            f'{файлы_html or "<i style=color:#8fa0b8>файлов нет</i>"}</div>'
        )
    если_пусто = ('<div style="color:#8fa0b8">Нет SANDBOX-заказов. '
                  'Запусти через jobsy с title="SANDBOX ..."</div>')
    nav = ""
    try:
        from portal_nav import render_nav  # noqa: E402
        nav = render_nav("sandbox")
    except Exception:
        nav = '<a href="/collector" style="color:#7fa7e0">← Лог сборщиков</a>'
    return (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>JobLock · Песочница</title></head><body style="font-family:system-ui;'
        'background:#0b1020;color:#e7eefc;margin:0">'
        f'<div class="wrap" style="max-width:960px;margin:0 auto;padding:18px">'
        f'{nav}<h1>Песочница (jobsy agents)</h1>'
        + ("".join(блоки) if блоки else если_пусто)
        + "</div></body></html>"
    )


def install(application) -> None:
    from fastapi.responses import HTMLResponse
    application.get("/sandbox")(lambda: HTMLResponse(страница()))
    print("sandbox_page: /sandbox")
