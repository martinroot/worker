"""Реестр агентов-исполнителей: биржа, фильтры, нагрузка.

Сводная витрина по паспортам agents (MySQL) + теме-маркерам HARD (ingest.py)
+ реальной нагрузке из orders. Показывает: кто жив, по каким темам ловит
карточки, на каких биржах (RU-блоки = Workzilla/Kwork, EN-блоки = Insolvo/
Kwork English) и сколько заказов висит в каждом статусе.

  GET /agents          — HTML-витрина
  GET /api/agents-full — те же данные JSON (имя /api/agents занято порталом)
"""
from __future__ import annotations

import html
import json
import re

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

import ingest as ING

# EN-маркеры в HARD = иностранные фиды (Insolvo, Kwork English).
EN_МАРКЕРЫ = ("article", "copywriting", "rewrit", "translate", "spreadsheet",
              "invoice", "photo", "photograph", "portrait", "retouch", "restor",
              "marketplace", "listing", "banner", "creative", "advertising",
              "scraping", "scraper", "crawl", "data extraction")


def _фильтры_по_слагу(slug: str) -> dict:
    """Темы-маркеры из HARD для агента: {биржа: [маркеры...]}."""
    биржи: dict[str, list[str]] = {"workzilla/kwork_ru": [], "insolvo/kwork_en": []}
    for маркеры, слаг_агента in ING.HARD:
        if слаг_агента != slug:
            continue
        англ = any(k in EN_МАРКЕРЫ for k in маркеры)
        ключ = "insolvo/kwork_en" if англ else "workzilla/kwork_ru"
        биржи[ключ].extend(m for m in маркеры if len(m) >= 2)
    return биржи


def _данные() -> list[dict]:
    import pymysql

    pc = pymysql.connect(host="127.0.0.1", port=3306, user="root",
                         password="", database="joblock", charset="utf8mb4")
    cur = pc.cursor(pymysql.cursors.DictCursor)
    cur.execute("""SELECT code, slug, cat, title, status, run_count,
                          orders_ok, orders_fail, orders_need, stability,
                          pipeline_v, price FROM agents
                   ORDER BY status DESC, cat, id""")
    агенты = cur.fetchall()
    cur.execute("SELECT agent_code, status, COUNT(*) n FROM orders "
                "GROUP BY agent_code, status")
    нагрузка: dict[str, dict[str, int]] = {}
    for r in cur.fetchall():
        ac = r["agent_code"] or ""
        нагрузка.setdefault(ac, {})[r["status"]] = r["n"]
    cur.execute("SELECT COUNT(*) n FROM orders")
    всего = cur.fetchone()["n"]
    pc.close()

    out = []
    for a in агенты:
        код = a["code"]
        out.append({
            "code": код, "slug": a["slug"], "cat": a["cat"], "title": a["title"],
            "status": a["status"], "run_count": a["run_count"],
            "ok": a["orders_ok"], "fail": a["orders_fail"], "need": a["orders_need"],
            "stability": float(a["stability"] or 0),
            "pipeline_v": a["pipeline_v"],
            "price": float(a["price"]) if a["price"] is not None else None,
            "фильтры": _фильтры_по_слагу(a["slug"]),
            "load": нагрузка.get(код, {}),
            "load_total": sum(нагрузка.get(код, {}).values()),
        })
    return out, всего


def _эск(v) -> str:
    return html.escape("" if v is None else str(v), quote=True)


def агенты_page(request: Request) -> HTMLResponse:
    агенты, всего = _данные()
    живы = sum(1 for a in агенты if a["status"] == "live")
    в_работе = sum(a["load"].get("new", 0) + a["load"].get("running", 0) +
                   a["load"].get("queued", 0) for a in агенты)

    def пилюля(st: str) -> str:
        if st == "live":
            return '<span class="pill live">live</span>'
        return '<span class="pill draft">draft</span>'

    def стабильность(s: float) -> str:
        цв = "#3DDC97" if s >= 0.6 else ("#FFB02E" if s >= 0.2 else "#FF6B4A")
        return f'<span style="color:{цв}">{s:.2f}</span>'

    def фильтр_бейдж(a: dict) -> str:
        части = []
        for биржа, маркеры in a["фильтры"].items():
            if not маркеры:
                continue
            имя = "WZ/KW-ru" if "workzilla" in биржа else "IN/KW-en"
            список = ", ".join(маркеры[:6])
            if len(маркеры) > 6:
                список += f" +{len(маркеры) - 6}"
            части.append(f'<span class="flt"><b>{имя}</b> {_эск(список)}</span>')
        return "".join(части) or '<span class="dim">— нет маркеров —</span>'

    def нагрузка_бейдж(load: dict, total: int) -> str:
        if not load:
            return '<span class="dim">—</span>'
        цвета = {"new": "#4FC3F7", "needinfo": "#FFB02E",
                 "failed": "#FF6B4A", "blocked": "#FF6B4A",
                 "queued": "#98A3B3", "running": "#3DDC97"}
        части = [f'<b>{total}</b>']
        for st, n in sorted(load.items()):
            цв = цвета.get(st, "#98A3B3")
            части.append(f'<span style="color:{цв}">{st}:{n}</span>')
        return " ".join(части)

    строки = []
    for a in агенты:
        строки.append(f"""<tr>
  <td class="mono"><b>{a["code"]}</b> <span class="dim">({_эск(a["slug"])})</span></td>
  <td>{пилюля(a["status"])}</td>
  <td>{_эск(a["cat"])}</td>
  <td>{_эск(a["title"])}</td>
  <td class="flts">{фильтр_бейдж(a)}</td>
  <td>{нагрузка_бейдж(a["load"], a["load_total"])}</td>
  <td class="num">{a["run_count"]}</td>
  <td class="num">{стабильность(a["stability"])}</td>
</tr>""")
    строки = "".join(строки) or '<tr><td colspan="8" class="empty">агентов нет</td></tr>'

    return HTMLResponse(f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>JobLock · реестр исполнителей</title><style>
:root{{--bg:#0B0E13;--p:#141922;--p2:#1A2029;--l:#252D39;--ink:#E9EDF2;
  --dim:#98A3B3;--acc:#3DDC97;--live:#3DDC97;--draft:#5B6570}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);
  font:15px/1.5 -apple-system,Segoe UI,Roboto,"Helvetica Neue",sans-serif;padding:28px}}
h1{{font-size:22px;margin:0 0 4px}}
.sub{{color:var(--dim);font-size:13px;margin-bottom:18px}}
.sub a{{color:var(--acc);text-decoration:none}}
.pill{{display:inline-block;padding:2px 9px;border-radius:20px;font-size:12px;
  border:1px solid var(--l);white-space:nowrap;background:var(--p2)}}
.pill.live{{color:var(--live);border-color:var(--live)33;background:var(--live)1A}}
.pill.draft{{color:var(--draft)}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th{{text-align:left;color:var(--dim);font-weight:600;font-size:11px;
  text-transform:uppercase;letter-spacing:.07em;padding:9px 8px;
  border-bottom:1px solid var(--l);position:sticky;top:0;background:var(--p)}}
td{{padding:8px;border-bottom:1px solid var(--l);vertical-align:top}}
tr:hover td{{background:var(--p2)}}
.mono{{font-family:ui-monospace,Consolas,monospace;font-size:12px}}
.num{{text-align:right;font-variant-numeric:tabular-nums}}
.dim{{color:var(--dim)}}
.flts .flt{{display:block;font-size:11px;color:var(--dim);margin:2px 0}}
.flts .flt b{{color:var(--ink)}}
.empty{{text-align:center;color:var(--dim);padding:32px}}
</style></head><body>
<h1>Реестр агентов-исполнителей</h1>
<div class="sub"><a href="/">← портал</a> · <a href="/orders">→ статусы</a> ·
  <a href="/bids">→ отклики</a><br>
  исполнителей: {len(агенты)} (live {живы} · draft {len(агенты) - живы}) ·
  заказов в БД: {всего} · в работе у агентов: {в_работе}</div>
<table>
<thead><tr><th>Агент</th><th>Статус</th><th>Категория</th><th>Специализация</th>
<th>Фильтры (биржа → темы)</th><th>Нагрузка (orders)</th>
<th class="num">Прогонов</th><th class="num">Стабильность</th></tr></thead>
<tbody>{строки}</tbody></table>
<script>setTimeout(()=>location.reload(),30000);</script>
</body></html>""")


def api_агенты(request: Request) -> JSONResponse:
    агенты, всего = _данные()
    return JSONResponse({"ok": True, "count": len(агенты), "orders_total": всего,
                         "agents": агенты})


def install(app, db, now) -> None:
    app.add_api_route("/agents", агенты_page, methods=["GET"])
    app.add_api_route("/api/agents-full", api_агенты, methods=["GET"])
    print("agents_page: /agents, /api/agents-full")
