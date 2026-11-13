"""Единая витрина заказов по всем биржам (Workzilla/Kwork/Insolvo).

Сводит две базы в одну таблицу: портал (MySQL orders) и реестр отзывов
(SQLite flow). У каждого заказа ровно один статус — канон из status_machine.
Страница показывает: заказ, биржу, канон, собственный статус каждой системы,
время, что произошло. /api/unified-orders — те же данные JSON.

Маршрут: GET /orders, GET /api/unified-orders
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

import status_machine as SM

РЕЕСТР = Path(r"C:\Users\Administrator\browser-automation\reviews\data\registry.db")

БИРЖИ = {
    "workzilla": "WZ", "kwork": "KW", "insolvo": "IN",
    "manual": "MAN", "sandbox": "SB",
}


def _заказы_портала(cur, лимит: int) -> dict[str, dict]:
    """orders (MySQL): все заказы, по number."""
    cur.execute(
        "SELECT number, source, job, agent_code, amount, status, created, "
        "payload, result FROM orders ORDER BY created DESC LIMIT %s",
        (лимит,))
    out: dict[str, dict] = {}
    for r in cur.fetchall():
        try:
            payload = json.loads(r["payload"] or "{}")
        except Exception:
            payload = {}
        out[str(r["number"])] = {
            "number": r["number"], "source": r["source"] or "",
            "title": payload.get("title") or r["job"] or r["number"],
            "amount": float(r["amount"]) if r["amount"] is not None else "",
            "статус_портала": r["status"] or "",
            "created": str(r["created"] or "")[:16],
            "result": r["result"] or "", "agent": r["agent_code"] or "",
        }
    return out


def _заказы_реестра() -> dict[str, dict]:
    """flow (SQLite): отзывные заказы, ключ — number (WO-/KW-/IN-...)."""
    if not РЕЕСТР.exists():
        return {}
    try:
        con = sqlite3.connect(str(РЕЕСТР))
        con.row_factory = sqlite3.Row
        cur = con.cursor()
        cur.execute("SELECT number, source, service, state, target, city, count, "
                    "created_at, updated_at, last_error, text, account_id "
                    "FROM flow")
        rows = cur.fetchall()
        con.close()
    except Exception:
        return {}
    out: dict[str, dict] = {}
    for r in rows:
        out[str(r["number"])] = {
            "number": r["number"], "source": r["source"] or "",
            "title": (r["service"] or ""), "city": r["city"] or "",
            "count": r["count"] or 1, "статус_реестра": r["state"] or "",
            "created": str(r["created_at"] or "")[:16],
            "updated": str(r["updated_at"] or "")[:16],
            "result": r["last_error"] or "", "target": r["target"] or "",
            "account": r["account_id"] or "",
        }
    return out


def _данные(фильтр: str = "active") -> tuple[list[dict], dict, dict]:
    """Сводка по канону + строки заказов, сведённые к единому статусу."""
    import pymysql

    заказы: list[dict] = []
    try:
        pc = pymysql.connect(host="127.0.0.1", port=3306, user="root",
                             password="", database="joblock", charset="utf8mb4")
        cur = pc.cursor(pymysql.cursors.DictCursor)
        портал = _заказы_портала(cur, 4000)
        pc.close()
    except Exception:
        портал = {}
    реестр = _заказы_реестра()

    # Обе базы → по number. Портал пустой number не создаёт (у реестра тоже).
    номера = list(портал.keys()) + [n for n in реестр.keys() if n not in портал]
    сводка: dict[str, int] = {}
    for number in sorted(номера):
        п = портал.get(number) or {}
        ф = реестр.get(number) or {}
        kanon = SM.слить(п.get("статус_портала"), ф.get("статус_реестра"))
        if фильтр not in ("all", "active", "") and kanon != фильтр:
            continue
        if фильтр == "active" and kanon in ("closed", "failed"):
            continue
        сводка[kanon] = сводка.get(kanon, 0) + 1
        заказы.append({
            "number": number, "source": п.get("source") or ф.get("source") or "",
            "title": п.get("title") or ф.get("title") or "",
            "kanon": kanon,
            "портал": п.get("статус_портала") or "",
            "реестр": ф.get("статус_реестра") or "",
            "amount": п.get("amount") or "",
            "created": п.get("created") or ф.get("created") or "",
            "updated": ф.get("updated") or "",
            "result": п.get("result") or ф.get("result") or "",
            "agent": п.get("agent") or "",
            "target": ф.get("target") or "",
            "city": ф.get("city") or "",
            "count": ф.get("count") or 1,
        })
    заказы.sort(key=lambda z: (z["created"] or ""), reverse=True)
    return заказы, сводка, {"портал": len(портал), "реестр": len(реестр)}


def страница() -> str:
    """HTML ленты для корня портала (без Query-параметров → active)."""
    from fastapi import Request as _R
    return orders_page(_R(scope={"type": "http", "query_string": b""})).body.decode("utf-8")


def api_orders(request: Request) -> JSONResponse:
    фильтр = request.query_params.get("state", "active")
    заказы, сводка, базы = _данные(фильтр)
    return JSONResponse({"ok": True, "count": len(заказы), "kanon": сводка,
                         "bases": базы, "orders": заказы})


def orders_page(request: Request) -> HTMLResponse:
    фильтр = request.query_params.get("state", "active")
    заказы, сводка, базы = _данные(фильтр)

    def эск(v) -> str:
        import html
        return html.escape("" if v is None else str(v), quote=True)

    def канон_пилюля(st: str) -> str:
        return (f'<span class="pill" style="color:{SM.цвет(st)};'
                f'border-color:{SM.цвет(st)}33;background:{SM.цвет(st)}1A">'
                f'{SM.метка(st)} · {сводка.get(st, 0)}</span>')

    статус_метки = {"all": "все", "new": "новые", "active": "в работе",
                    "waiting": "ждём", "done": "сдано", "failed": "сбой",
                    "blocked": "блок", "closed": "закрыто"}
    вкладки = "".join(
        f'<a class="src" href="/orders?state={f}"'
        f'{" style=" + chr(34) + "font-weight:700" + chr(34) if f == фильтр else ""}>'
        f'{статус_метки[f]} ({сводка.get(f, 0) if f != "all" else len(заказы)})</a>'
        for f in статус_метки)
    базы_строка = (f"портал: {базы['портал']} · реестр: {базы['реестр']} · "
                   f"в выборке: {len(заказы)}")

    def строка(з: dict) -> str:
        состояние_систем = []
        if з["портал"]:
            состояние_систем.append(f"портал: {з['портал']}")
        if з["реестр"]:
            состояние_систем.append(f"реестр: {з['реестр']}")
        кто = " · ".join(состояние_систем) or "—"
        addr = ""
        if з["target"]:
            bid = з["target"]
            if з["source"] == "workzilla":
                addr = f'<a href="https://client.work-zilla.com/freelancer/{bid}" target="_blank">#'
            elif з["source"] == "kwork":
                addr = f'<a href="https://kwork.ru/projects/{bid}" target="_blank">#'
            elif з["source"] == "insolvo":
                addr = f'<a href="https://insolvo.com/projects/{bid}" target="_blank">#'
            addr = (f'{addr}<span class="mono">{bid}</span></a> '
                    if addr else "")
        return f"""<tr>
  <td class="mono">{addr or эск(з["number"])}</td>
  <td><span class="src">{эск(БИРЖИ.get(з["source"], з["source"]))}</span></td>
  <td>{канон_пилюля(з["kanon"])}</td>
  <td class="dim">{эск(кто)}</td>
  <td class="num">{з["amount"] or "—"}</td>
  <td class="mono dim">{эск(з["created"])}</td>
  <td class="mono dim">{эск(з["updated"] or "—")}</td>
  <td class="what">{эск(з["result"] or з["title"] or "—")}</td>
</tr>"""

    строки = "".join(строка(з) for з in заказы) or (
        '<tr><td colspan="8" class="empty">заказов нет</td></tr>')

    return HTMLResponse(f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>JobLock · единые статусы</title><style>
:root{{--bg:#0B0E13;--p:#141922;--p2:#1A2029;--l:#252D39;--ink:#E9EDF2;
  --dim:#98A3B3;--acc:#3DDC97}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);
  font:15px/1.5 -apple-system,Segoe UI,Roboto,"Helvetica Neue",sans-serif;padding:28px}}
h1{{font-size:22px;margin:0 0 4px}}
.sub{{color:var(--dim);font-size:13px;margin-bottom:18px}}
.sub a{{color:var(--acc);text-decoration:none}}
.pill{{display:inline-block;padding:2px 9px;border-radius:20px;font-size:12px;
  background:var(--p2);border:1px solid var(--l);white-space:nowrap}}
.src{{display:inline-block;background:var(--p2);border:1px solid var(--l);
  border-radius:6px;padding:3px 10px;font-size:12px;color:var(--dim)}}
.tags{{margin-bottom:16px}}
.tags .src{{margin-right:6px;text-decoration:none}}
.tags .src:hover{{color:var(--acc)}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th{{text-align:left;color:var(--dim);font-weight:600;font-size:11px;
  text-transform:uppercase;letter-spacing:.07em;padding:9px 8px;
  border-bottom:1px solid var(--l);position:sticky;top:0;background:var(--p)}}
td{{padding:8px;border-bottom:1px solid var(--l);vertical-align:top}}
tr:hover td{{background:var(--p2)}}
.mono{{font-family:ui-monospace,Consolas,monospace;font-size:12px}}
.num{{text-align:right;font-variant-numeric:tabular-nums}}
.dim{{color:var(--dim)}}
.what{{max-width:420px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.empty{{text-align:center;color:var(--dim);padding:32px}}
@media(max-width:900px){{.what{{max-width:200px}}}}
</style></head><body>
<h1>JobLock · единые статусы заказов</h1>
<div class="sub"><a href="/">← портал</a> · <a href="/bids">→ отклики</a> ·
  <a href="/dashboard">→ проекты</a> · {эск(базы_строка)} · автообновление 30 с</div>
<div class="tags">{вкладки} {"".join(канон_пилюля(k) for k in SM.КЛЮЧИ if сводка.get(k))}</div>
<table>
<thead><tr><th>Заказ</th><th>Биржа</th><th>Статус</th><th>Системы</th>
<th class="num">Сумма</th><th>Создан</th><th>Обновлён</th><th>Что произошло</th></tr></thead>
<tbody>{строки}</tbody></table>
<script>setTimeout(()=>location.reload(),30000);</script>
</body></html>""")


def install(app, db, now) -> None:
    app.add_api_route("/orders", orders_page, methods=["GET"])
    app.add_api_route("/api/unified-orders", api_orders, methods=["GET"])
    print("orders_page: /orders, /api/unified-orders")
