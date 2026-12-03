"""Единая витрина заказов по всем биржам (Workzilla/Kwork/Insolvo).

Сводит две базы в одну таблицу: портал (MySQL orders) и реестр отзывов
(SQLite flow). У каждого заказа ровно один статус — канон из status_machine.
Страница показывает: заказ, биржу, канон, собственный статус каждой системы,
время, что произошло. /api/unified-orders — те же данные JSON.

Маршрут: GET /orders, GET /api/unified-orders
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

HEALTH_FILE = Path("C:/Users/Administrator/browser-automation/marketplace-health.json")


def формат_возраста(seconds: int) -> str:
    age = max(0, int(seconds))
    if age < 60:
        return f"{age} с назад"
    return f"{age // 60} мин {age % 60} с назад"


def heartbeat_text() -> str:
    try:
        data = json.loads(HEALTH_FILE.read_text(encoding="utf-8"))
        ts = data["feeds"]["workzilla"]["last_ok"]
        seen = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        age = int((datetime.now(timezone.utc) - seen).total_seconds())
        return "опрос Workzilla: " + формат_возраста(age)
    except Exception:
        return "опрос Workzilla: нет данных"

import status_machine as SM

EXEC_CHAT = "-1004489232913"

РЕЕСТР = Path(r"C:\Users\Administrator\browser-automation\reviews\data\registry.db")

БИРЖИ = {
    "workzilla": "Workzilla", "kwork": "Kwork", "insolvo": "Insolvo", "fl": "FL.ru",
    "freelance_ru": "Freelance.ru", "profi_ru": "Profi.ru", "manual": "Вручную", "sandbox": "Песочница",
}


def _канон_заказа(статус_портала, статус_реестра, pass2) -> str:
    """Map lifecycle status without disguising duplicates or customer waits as New."""
    raw=str(статус_портала or "").strip().lower()
    if raw=="dispatched":
        return "responded"
    if raw in {"dublicate","duplicate"}:
        return "duplicate"
    if raw in {"needinfo","queued","running","done","failed","blocked","paid"}:
        return SM.нормализовать(raw,"портал")
    if raw:
        mapped={"new":"new","white":"white","black":"black","reject2":"reject2","ready":"ready",
                "ok":"white","junk":"black"}.get(raw,"new")
        verdict=(pass2 or {}).get("verdict") if isinstance(pass2,dict) else None
        if verdict=="ready":return "ready"
        if verdict=="reject":return "reject2"
        return mapped
    if статус_реестра:
        return SM.нормализовать(str(статус_реестра),"реестр")
    return "new"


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
            "url": payload.get("url") or _ссылка_по_бирже(
                r["source"] or "", payload.get("external_id") or ""),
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


def order_details(number: str):
    """Полное описание, статусы и pass2 для страницы заказа."""
    import pymysql
    from decimal import Decimal
    try:
        from app import DB as _DB
        conn=pymysql.connect(**_DB,autocommit=True)
        try:
            cur=conn.cursor()
            cur.execute("SELECT number,source,job,client,amount,status,created,result,payload FROM orders WHERE number=%s LIMIT 1",(number,))
            order=cur.fetchone()
            if not order:
                return JSONResponse({"ok":False,"error":"order not found"},status_code=404)
            try:
                payload=order.get("payload") or "{}"
                payload=payload if isinstance(payload,dict) else json.loads(payload)
            except Exception:payload={}
            source=str(order.get("source") or "")
            external_id=str(payload.get("external_id") or "")
            title=payload.get("title") or order.get("job") or number
            description=payload.get("description") or ""
            url=payload.get("url") or ""
            price=payload.get("price") or order.get("amount")
            project=None
            cur.execute("SELECT id,external_id,source,title,description,project_url,price,status,status_note,replied_at,analysis_json,raw_json FROM market_projects WHERE BINARY order_number=BINARY %s LIMIT 1",(number,))
            project=cur.fetchone()
            if not project and source and external_id:
                cur.execute("SELECT id,external_id,source,title,description,project_url,price,status,status_note,replied_at,analysis_json,raw_json FROM market_projects WHERE source=%s AND external_id=%s ORDER BY id DESC LIMIT 1",(source,external_id))
                project=cur.fetchone()
            project_status=str((project or {}).get("status") or "")
            status_note=str((project or {}).get("status_note") or "")
            replied_at=str((project or {}).get("replied_at") or "")
            if project:
                title=title or project.get("title") or number
                description=description or project.get("description") or ""
                url=url or project.get("project_url") or ""
                price=price or project.get("price")
                source=source or str(project.get("source") or "")
                external_id=external_id or str(project.get("external_id") or "")
            analysis=(project or {}).get("analysis_json") or "{}"
            try:analysis=analysis if isinstance(analysis,dict) else json.loads(analysis)
            except Exception:analysis={}
            pass2=analysis.get("pass2") if isinstance(analysis,dict) else None
            raw=(project or {}).get("raw_json") or "{}"
            try:raw=raw if isinstance(raw,dict) else json.loads(raw)
            except Exception:raw={}
            source_details={k:raw[k] for k in ("category","budget_text","deadline","experience","timezone","posted","visibility","replies","views","skills","tags","requirements") if isinstance(raw,dict) and raw.get(k) not in (None,"")}
            order_status=str(order.get("status") or "")
            kanon=_канон_заказа(order_status,"",pass2)
            if project_status.lower()=="dispatched" or replied_at:
                kanon="responded"
            if isinstance(price,Decimal):price=float(price)
            if isinstance(pass2,dict) and isinstance(pass2.get("cost"),Decimal):pass2["cost"]=float(pass2["cost"])
            return JSONResponse({"ok":True,"number":number,"source":source,"external_id":external_id,
                "title":title,"description":description or "(описания нет)","url":url,"price":price,
                "order_status":order_status,"project_status":project_status,"status_note":status_note,
                "replied_at":replied_at,"created":str(order.get("created") or ""),"result":order.get("result") or "",
                "kanon":kanon,"source_details":source_details,"pass2":pass2})
        finally:conn.close()
    except Exception as exc:
        return JSONResponse({"ok":False,"error":str(exc)[:200]},status_code=500)



def order_detail_page(request: Request, number: str) -> HTMLResponse:
    """Отдельная внутренняя карточка заказа со всеми деталями и действием."""
    response=order_details(number)
    if response.status_code!=200:
        return HTMLResponse("Заказ не найден",status_code=response.status_code)
    try:data=json.loads(response.body.decode("utf-8"))
    except Exception:return HTMLResponse("Не удалось загрузить заказ",status_code=500)
    if not data.get("ok"):
        return HTMLResponse("Заказ не найден",status_code=404)
    import html
    esc=lambda value:html.escape("" if value is None else str(value),quote=True)
    raw_prefix=(request.headers.get("x-forwarded-prefix") or "").rstrip("/")
    base="/portal" if raw_prefix=="/portal" else ""
    pass2=data.get("pass2") or {}
    status=data.get("kanon") or "new"
    labels={"ready":"Готов к отклику","responded":"Откликнулся","new":"Новый","white":"Проверяется","black":"Отклонён","reject2":"Отклонён проходом 2","duplicate":"Дубликат","waiting":"Ждём ответа","active":"В работе","done":"Завершён","closed":"Закрыт","failed":"Ошибка","blocked":"Заблокирован"}
    risks="".join(f"<li>{esc(x)}</li>" for x in pass2.get("risks",[]) if x)
    plan="".join(f"<li>{esc(x)}</li>" for x in pass2.get("plan",[]) if x)
    questions="".join(f"<li>{esc(x)}</li>" for x in pass2.get("questions",[]) if x)
    source_details=data.get("source_details") or {}
    source_labels={"category":"Категория","budget_text":"Гонорар","deadline":"Срок","experience":"Опыт","timezone":"Часовой пояс","posted":"Опубликовано","visibility":"Доступ","replies":"Отклики","views":"Просмотры","skills":"Навыки","tags":"Теги","requirements":"Условия"}
    source_values=[]
    for key,label in source_labels.items():
        value=source_details.get(key)
        if value not in (None,""):
            shown=", ".join(map(str,value)) if isinstance(value,list) else str(value)
            source_values.append(f"<span>{label}: <b>{esc(shown)}</b></span>")
    source_section=(f'<section class="card"><h2>Данные площадки</h2><div class="facts">{"".join(source_values)}</div></section>' if source_values else "")
    marketplace_link=(f'<a class="external" href="{esc(data.get("url"))}" target="_blank" rel="noopener">Открыть заказ на бирже ↗</a>' if data.get("url") else "")
    action=(f'<button id="markResponded" class="btn btn-success" type="button" data-number="{esc(number)}">Откликнулся</button>'
            f'<button id="takeToWork" class="btn btn-success" type="button" data-number="{esc(number)}" '
            f'style="margin-left:10px" title="Профиль Hermes из шаблона → топик в чате заказов → оркестрация и план">▶ Взять в работу</button>'
            f'<span id="markResult" aria-live="polite"></span>'
            if status in ("ready", "white") else
            f'<button id="takeToWork" class="btn btn-success" type="button" data-number="{esc(number)}" '
            f'title="Профиль Hermes из шаблона → топик → оркестрация и план">▶ Взять в работу</button>'
            f'<span id="markResult" aria-live="polite"></span>')
    replied=(f'<div class="notice"><b>Откликнулся</b> · {esc(data.get("replied_at"))}<br>{esc(data.get("status_note"))}</div>' if status=="responded" else "")
    p2_html=""
    if pass2:
        p2_html=f'''<section class="card"><h2>Оценка и план</h2>
<div class="score">{esc(pass2.get("score","—"))}/100 · {esc(pass2.get("verdict",""))}</div>
{f'<p><b>Риски</b></p><ul>{risks}</ul>' if risks else ""}
{f'<p><b>Время:</b> {esc(pass2.get("time"))}</p>' if pass2.get("time") else ""}
{f'<p><b>Оценка стоимости:</b> {esc(pass2.get("cost"))} ₽</p>' if pass2.get("cost") is not None else ""}
{f'<p><b>План</b></p><ol>{plan}</ol>' if plan else ""}
{f'<p><b>Вопросы заказчику</b></p><ul>{questions}</ul>' if questions else ""}</section>'''
    return HTMLResponse(_с_каталогом(f'''<!doctype html><html lang="ru" data-bs-theme="light"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(number)} · JobLock</title>
<style>body{{margin:0;padding:18px;background:#f4f6fa;color:#1a2233;font:15px/1.5 Arial,sans-serif}}main{{max-width:1000px;margin:auto}}a{{color:#2b5fb8}}.back{{display:inline-block;margin-bottom:12px}}h1{{margin:4px 0 14px;font-size:24px}}.facts{{display:flex;flex-wrap:wrap;gap:8px 22px;color:#566176;font-size:13px}}.card{{background:#fff;border:1px solid #e2e7ef;border-radius:10px;padding:16px;margin:12px 0}}h2{{font-size:14px;margin:0 0 10px}}.status{{display:inline-block;border-radius:20px;padding:4px 11px;background:#e6f4f1;color:#087f5b;font-weight:700}}.brief{{white-space:pre-wrap;overflow-wrap:anywhere;max-height:60vh;overflow:auto}}.score{{font-weight:700;color:#087f5b}}.external{{display:inline-block;margin:12px 0}}.notice{{padding:12px;background:#e6f4f1;border:1px solid #a5d8c7;border-radius:8px;margin:12px 0}}.btn{{display:inline-block;margin:10px 0;padding:8px 13px;border:0;border-radius:6px;background:#198754;color:#fff;font-weight:700;cursor:pointer}}.btn:disabled{{opacity:.6;cursor:wait}}#markResult{{margin-left:10px;color:#566176}}@media(max-width:700px){{body{{padding:10px}}}}</style></head><body><main>
<a class="back" href="{base}/orders?state={"ready" if status=="ready" else "all"}">← К ленте заказов</a>
<h1>{esc(data.get("title") or number)}</h1><span class="status">{esc(labels.get(status,status))}</span>
{action}{replied}
<section class="card"><h2>Сведения о заказе</h2><div class="facts"><span>Номер: <b>{esc(number)}</b></span><span>Биржа: <b>{esc(БИРЖИ.get(str(data.get("source") or ""),data.get("source")))}</b></span><span>ID на бирже: <b>{esc(data.get("external_id") or "—")}</b></span><span>Бюджет: <b>{esc(data.get("price") if data.get("price") is not None else "—")} ₽</b></span><span>Создан: <b>{esc(data.get("created") or "—")}</b></span><span>Статус БД: <b>{esc(data.get("project_status") or data.get("order_status") or "—")}</b></span></div>{marketplace_link}</section>
{source_section}
<section class="card"><h2>Полное описание заказа</h2><div class="brief">{esc(data.get("description") or "(описания нет)")}</div></section>
{p2_html}
<script>
const markButton=document.getElementById("markResponded");
if(markButton)markButton.addEventListener("click",async()=>{{
 const out=document.getElementById("markResult");markButton.disabled=true;markButton.textContent="Сохраняю…";
 try{{const response=await fetch({json.dumps(base)}+"/api/orders/"+encodeURIComponent(markButton.dataset.number)+"/responded",{{method:"POST",headers:{{"Content-Type":"application/json"}},body:"{{}}"}});const data=await response.json();if(!response.ok||!data.ok)throw new Error(data.error||("HTTP "+response.status));out.textContent=data.already?"Уже отмечено":"Сохранено";location.reload();}}
 catch(error){{console.error("mark responded failed",error);out.textContent="Не сохранено: "+error.message;markButton.disabled=false;markButton.textContent="Откликнулся";}}
}});
const takeButton=document.getElementById("takeToWork");
if(takeButton)takeButton.addEventListener("click",()=>{{
  if(window.__pickTemplateFor) window.__pickTemplateFor(takeButton.dataset.number, takeButton);
}});
</script></main></body></html>'''))


def _mark_responded(number: str, connection_factory=None) -> tuple[dict, int]:
    """Record the owner's confirmation that an exchange reply was sent."""
    number=str(number or "").strip()
    if not number or len(number)>64:
        return {"ok":False,"error":"invalid order number"},400
    if connection_factory is None:
        from app import db as connection_factory
    conn=None
    try:
        conn=connection_factory()
        conn.begin()
        cur=conn.cursor()
        cur.execute("SELECT number,source,status,payload FROM orders WHERE number=%s LIMIT 1 FOR UPDATE",(number,))
        order=cur.fetchone()
        if not order:
            conn.rollback()
            return {"ok":False,"error":"order not found"},404
        payload=order.get("payload") or "{}"
        try: payload=payload if isinstance(payload,dict) else json.loads(payload)
        except Exception: payload={}
        source=str(order.get("source") or "")
        external_id=str(payload.get("external_id") or "")
        cur.execute("SELECT id,status,replied_at,analysis_json FROM market_projects WHERE BINARY order_number=BINARY %s LIMIT 1 FOR UPDATE",(number,))
        project=cur.fetchone()
        if not project and source and external_id:
            cur.execute("SELECT id,status,replied_at,analysis_json FROM market_projects WHERE source=%s AND external_id=%s ORDER BY id DESC LIMIT 1 FOR UPDATE",(source,external_id))
            project=cur.fetchone()
        if not project:
            conn.rollback()
            return {"ok":False,"error":"market project not found"},404
        order_status=str(order.get("status") or "").lower()
        project_status=str(project.get("status") or "").lower()
        already=order_status=="dispatched" or project_status=="dispatched" or bool(project.get("replied_at"))
        if already and order_status=="dispatched" and project_status=="dispatched" and project.get("replied_at"):
            conn.commit()
            return {"ok":True,"number":number,"status":"dispatched","already":True},200
        analysis=project.get("analysis_json") or "{}"
        try: analysis=analysis if isinstance(analysis,dict) else json.loads(analysis)
        except Exception: analysis={}
        pass2=analysis.get("pass2") if isinstance(analysis,dict) else None
        ready=(order_status=="ready" or project_status=="ready" or (isinstance(pass2,dict) and pass2.get("verdict")=="ready"))
        if not already and (order_status not in {"ready","white","new"} or project_status not in {"ready","white","new"} or not ready):
            conn.rollback()
            return {"ok":False,"error":"only a ready order can be marked responded","status":order_status},409
        cur.execute(
            "UPDATE market_projects SET status='dispatched',status_note=%s,"
            "replied_at=COALESCE(replied_at,NOW()),parser_updated_at=NOW() WHERE id=%s",
            ("Отклик отмечен вручную; ожидаем ответа заказчика",project["id"]),
        )
        cur.execute("UPDATE orders SET status='dispatched' WHERE number=%s",(number,))
        conn.commit()
        return {"ok":True,"number":number,"status":"dispatched","already":already},200
    except Exception:
        if conn is not None:
            try:conn.rollback()
            except Exception:pass
        return {"ok":False,"error":"could not record response"},500
    finally:
        if conn is not None:
            try:conn.close()
            except Exception:pass


def _api_mark_responded(number: str) -> JSONResponse:
    body,status=_mark_responded(number)
    return JSONResponse(body,status_code=status)


def _ссылка_по_бирже(source: str, external: str) -> str:
    """Собрать прямую ссылку на заказ, если карточка пришла без url."""
    if not external:
        return ""
    ext = str(external)
    for префикс in ("WZ-", "FL-", "FR-", "PR-", "IN-"):
        if ext.startswith(префикс):
            ext = ext[len(префикс):]
            break
    if source == "workzilla":
        return f"https://client.work-zilla.com/freelancer/{ext}"
    if source == "kwork":
        return f"https://kwork.ru/projects/{ext}"
    if source == "insolvo":
        return f"https://insolvo.com/projects/{ext}"
    if source == "profi_ru" and ext.isdigit():
        return f"https://profi.ru/backoffice/n.php?o={ext}"
    if source == "freelance_ru":
        return f"https://freelance.ru/task/view/{ext}"
    if source == "fl":
        return f"https://www.fl.ru/projects/{ext}/"
    return ""


def _connect_market():
    """Соединение с БД портала (market_projects)."""
    import pymysql
    return pymysql.connect(host="127.0.0.1", port=3306, user="root",
                           password="", database="joblock", charset="utf8mb4")


def _счётчик_файлов() -> dict[str, int]:
    """Сколько файлов-материалов реально доставлено по каждому заказу.

    Ключ — `order_number` (то, чем лента связана с заказом). Берём
    `files_count` — фактически отправленные в Telegram файлы, а не найденные
    в ТЗ: владелец должен видеть, что дошло.
    """
    try:
        conn = _connect_market()
        try:
            import pymysql
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute(
                "SELECT order_number, files_count AS n FROM market_projects "
                "WHERE order_number<>'' AND files_count>0")
            rows = cur.fetchall()
        finally:
            conn.close()
    except Exception:
        return {}
    out: dict[str, int] = {}
    for r in rows or []:
        number = str(r.get("order_number") or "").strip()
        if not number:
            continue
        try:
            count = int(r.get("n") or 0)
        except Exception:
            count = 0
        out[number] = out.get(number, 0) + count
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

    PASS2: dict = {}
    try:
        c2 = pymysql.connect(host="127.0.0.1", port=3306, user="root",
                             password="", database="joblock", charset="utf8mb4")
        cur2 = c2.cursor()
        cur2.execute(
            "SELECT order_number, JSON_EXTRACT(analysis_json,'$.pass2') "
            "FROM market_projects WHERE order_number<>'' "
            "AND JSON_EXTRACT(analysis_json,'$.pass2.score') IS NOT NULL")
        for _н, _п in cur2.fetchall():
            try:
                PASS2[_н] = json.loads(_п)
            except Exception:
                pass
        c2.close()
    except Exception:
        pass

    # Обе базы → по number. Портал пустой number не создаёт (у реестра тоже).
    номера = list(портал.keys()) + [n for n in реестр.keys() if n not in портал]
    файлы = _счётчик_файлов()
    сводка: dict[str, int] = {}
    for number in sorted(номера):
        п = портал.get(number) or {}
        ф = реестр.get(number) or {}
        pass2 = PASS2.get(number) or {}
        kanon = _канон_заказа(п.get("статус_портала"), ф.get("статус_реестра"), pass2)
        сводка[kanon] = сводка.get(kanon, 0) + 1
        if фильтр not in ("all", "", "active") and kanon != фильтр:
            continue
        заказы.append({
            "number": number, "source": п.get("source") or ф.get("source") or "",
            "files_count": int(файлы.get(str(number)) or 0),
            "url": п.get("url") or ф.get("url") or "",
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
            "pass2": pass2 or None,
        })
    заказы.sort(key=lambda z: (z["created"] or ""), reverse=True)
    return заказы, сводка, {"портал": len(портал), "реестр": len(реестр)}


def страница() -> str:
    """HTML ленты для корня портала (без Query-параметров → active)."""
    from fastapi import Request as _R
    return orders_page(_R(scope={"type": "http", "query_string": b"", "headers": []})).body.decode("utf-8")


def api_orders(request: Request) -> JSONResponse:
    фильтр = request.query_params.get("state", "active")
    заказы, сводка, базы = _данные(фильтр)
    return JSONResponse({"ok": True, "count": len(заказы), "kanon": сводка,
                         "bases": базы, "orders": заказы})


JS_БЛОК = """<script>
const МЕТКИ = {"new":"новый","active":"в работе","waiting":"ждём","done":"сдано","closed":"закрыт","failed":"сбой","blocked":"блок","black":"black list","white":"white list","reject2":"оценка_блек","ready":"оценка_вайт","responded":"откликнулся","duplicate":"дубликат"};
const ЦВЕТА = {"new":"#6b7686","active":"#228be6","waiting":"#e67700","done":"#2f9e44","closed":"#868e96","failed":"#e03131","blocked":"#e03131","black":"#d84a35","white":"#188a52","reject2":"#a2470f","ready":"#12866d","responded":"#0b7285","duplicate":"#5b6570"};
const esc = v => String(v == null ? "" : v).replace(/[&<>"']/g, c => { if (c === "&") return "&amp;"; if (c === "<") return "&lt;"; if (c === ">") return "&gt;"; if (c === '"') return "&quot;"; return "&#39;"; });
async function обновить(){
  try{
    const api = location.pathname.indexOf("/portal/") === 0 ? "/portal" : "";
    const state = new URLSearchParams(location.search).get("state") || "active";
    const d = await (await fetch(api+"/api/unified-orders?state="+state, {cache:"no-store"})).json();
    const tb = document.querySelector("tbody");
    const totals = d.kanon || {};
    const grandTotal = Object.values(totals).reduce((sum, n) => sum + Number(n || 0), 0);
    document.querySelectorAll("a.state-tab").forEach(tab => {
      const key = tab.dataset.state;
      tab.textContent = (tab.dataset.label || key) + " · " + (key === "all" ? grandTotal : Number(totals[key] || 0));
    });
    tb.innerHTML = (d.orders||[]).map(з => {
      const number = esc(з.number);
      const st = з.kanon || "";
      const c = ЦВЕТА[st] || "#98A3B3";
      const detailBase = location.pathname.indexOf("/portal/") === 0 ? "/portal" : "";
      const detailHref = detailBase + "/orders/" + encodeURIComponent(з.number);
      const u = `<a href="${esc(detailHref)}"><span class="mono">${number}</span></a>`;
      const sc = (з.pass2 && з.pass2.score != null)
        ? `<b style="color:${з.pass2.verdict==="ready"?"#12866d":"#a2470f"}">${esc(з.pass2.score)}/100</b>`
        : `<span class="dim">—</span>`;
      const nFiles = Number(з.files_count || 0);
      const fc = nFiles > 0
        ? `<span class="pill" style="color:#12866d;border-color:#12866d33;background:#12866d1A">📎 ${nFiles}</span>`
        : `<span class="dim">—</span>`;
      const runBtn = `<button class="btn btn-sm btn-success run-order-btn" data-number="${number}" title="Взять в работу: профиль из шаблона → топик → оркестрация и план">▶ Взять в работу</button>`;
      return `<tr data-number="${number}"><td>${u}</td><td><span class="src">${esc(з.source||"—")}</span></td>` +
        `<td><span class="pill status-pill" style="color:${c};border-color:${c}33;background:${c}1A">${esc(МЕТКИ[st]||st||"—")}</span></td>` +
        `<td>${sc}</td><td>${fc}</td><td class="num">${esc(з.amount||"—")}</td>` +
        `<td class="mono dim">${esc(з.created||"—")}</td><td class="mono dim">${esc(з.updated||"—")}</td>` +
        `<td class="what">${esc(з.title||"—")}</td><td>${runBtn}</td></tr>`;
    }).join("") || '<tr><td colspan="10" class="empty">заказов нет</td></tr>';
    tb.querySelectorAll(".run-order-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        // Выбор шаблона — вручную, в каталоге. Автоподбор отключён.
        window.__pickTemplateFor(btn.dataset.number, btn);
      });
    });
  } catch(e) { /* тихо */ }
  
setTimeout(обновить, 60000);
}
setTimeout(обновить, 60000);
</script>"""


def _bootstrap_css() -> "HTMLResponse":
    from pathlib import Path as _P
    css = (_P(__file__).parent / "bootstrap-6.0.0-alpha.1.min.css").read_text(encoding="utf-8")
    return HTMLResponse(css, media_type="text/css")


def orders_page(request: Request) -> HTMLResponse:
    фильтр = request.query_params.get("state", "active")
    заказы, сводка, базы = _данные(фильтр)
    base = request.headers.get("x-forwarded-prefix") or ""
    try:
        from portal_nav import render_nav, NAV_CSS
        nav = render_nav("orders")
    except Exception:
        NAV_CSS = ""
        nav = ""

    def эск(v) -> str:
        import html
        return html.escape("" if v is None else str(v), quote=True)

    МЕТКИ_ЛЕНТЫ = {"new": "новый", "black": "black list", "white": "white list",
                   "reject2": "оценка_блек", "ready": "оценка_вайт", "responded": "откликнулся", "duplicate": "дубликат"}
    ЦВЕТА_ЛЕНТЫ = {"new": "#6b7686", "black": "#d84a35", "white": "#188a52",
                   "reject2": "#a2470f", "ready": "#12866d", "responded": "#0b7285", "duplicate": "#5b6570"}

    def канон_пилюля(st: str, счёт: bool = True) -> str:
        метка = МЕТКИ_ЛЕНТЫ.get(st, st) + (f" · {сводка.get(st, 0)}" if счёт else "")
        цвет = ЦВЕТА_ЛЕНТЫ.get(st, "#6b7686")
        return (f'<span class="pill" style="color:{цвет};'
                f'border-color:{цвет}33;background:{цвет}1A">'
                f'{метка}</span>')

    статус_метки = {"all": "все", "black": "black", "white": "white",
                    "reject2": "оценка_блек", "ready": "оценка_вайт", "responded": "откликнулся", "duplicate": "дубликаты"}
    всего_заказов = sum(сводка.values())
    вкладки = "".join(
        f'<a class="btn btn-sm state-tab {"btn-success" if f == фильтр else "btn-outline-secondary"} '
        f'me-1 mb-1" data-state="{f}" data-label="{эск(статус_метки[f])}" href="{base}/orders?state={f}">'
        f'{статус_метки[f]} · {всего_заказов if f == "all" else сводка.get(f, 0)}</a>'
        for f in статус_метки)
    базы_строка = (f"портал: {базы['портал']} · реестр: {базы['реестр']} · "
                   f"в выборке: {len(заказы)} · {heartbeat_text()}")

    def скоринг_ячейка(з: dict) -> str:
        п2 = з.get("pass2") or {}
        sc = п2.get("score")
        if sc is None:
            return '<span class="dim">—</span>'
        цвет = "#12866d" if п2.get("verdict") == "ready" else "#a2470f"
        return f'<b style="color:{цвет};font-size:12.5px">{int(sc)}/100</b>'

    def строка(з: dict) -> str:
        состояние_систем = []
        if з["портал"]:
            состояние_систем.append(f"портал: {з['портал']}")
        if з["реестр"]:
            состояние_систем.append(f"реестр: {з['реестр']}")
        кто = " · ".join(состояние_систем) or "—"
        number=str(з["number"])
        href=f"{base}/orders/{quote(number,safe='')}"
        addr=f'<a class="order-link" href="{эск(href)}">{эск(number)}</a>'
        return f"""<tr data-number="{эск(number)}">
  <td class="mono">{addr}</td>
  <td><span class="src">{эск(БИРЖИ.get(з["source"], з["source"]))}</span></td>
  <td>{канон_пилюля(з["kanon"], счёт=False)}</td>
  <td>{скоринг_ячейка(з)}</td>
  <td class="dim">{эск(кто)}</td>
  <td class="num">{з["amount"] or "—"}</td>
  <td class="mono dim">{эск(з["created"])}</td>
  <td class="mono dim">{эск(з["updated"] or "—")}</td>
  <td class="what">{эск(з["result"] or з["title"] or "—")}</td>
</tr>"""

    строки = "".join(строка(з) for з in заказы) or (
        '<tr><td colspan="9" class="empty">заказов нет</td></tr>')

    head_css = "\n".join([
        '<link rel="stylesheet" href="' + base + '/static/bootstrap.css">',
        "<style>" + NAV_CSS + "</style>",
        "<style>:root{--card:#fff;--fg:#1a2233;--line:#e3e8f0;--acc:#2b5fb8}.navtab{background:#fff;color:#1a2233;border:1px solid #e3e8f0}.navtab.on{background:#2b5fb8;color:#fff;border-color:#2b5fb8}</style>",
        "<style>" + """body{padding:14px;background:#f4f6fa;color:#1a2233}h1{font-size:20px;font-weight:800;margin:10px 0 4px;color:#15203a}.sub{color:#5a6478;font-size:12.5px;margin-bottom:12px}table{width:100%;font-size:13px;background:#fff;border:1px solid #e3e8f0}th{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:#5a6478;font-weight:600}td{padding:7px 8px;vertical-align:middle}.mono{font-family:ui-monospace,Consolas,monospace;font-size:12px}.dim{color:#5a6478}.what{max-width:420px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.order-link{color:#2b5fb8;text-decoration:none;font-family:ui-monospace,Consolas,monospace;font-size:12px}.order-link:hover{color:#1d47a0;text-decoration:underline}@media(max-width:900px){.what{max-width:200px}}""" + "</style>",
    ])
    return HTMLResponse(_с_каталогом(f"""<!doctype html><html lang="ru" data-bs-theme="light"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>JobLock · лента заказов</title>{head_css}</head><body>{nav}<h1>Лента заказов</h1><div class="sub">{эск(базы_строка)} · автообновление 60 с (без перезагрузки)</div><div class="table-responsive"><table class="table table-sm align-middle mb-0"><thead><tr><th>Заказ</th><th>Биржа</th><th>Статус</th><th>Скоринг</th><th>Файлы</th><th class="num">Сумма</th><th>Создан</th><th>Обновлён</th><th>Что произошло</th><th>Действие</th></tr></thead><tbody>{строки}</tbody></table></div>\n""" + JS_БЛОК + "\n</body></html>"))


def _с_каталогом(html: str) -> str:
    """Модалка выбора шаблона + мост. Выбор шаблона — ручной."""
    import templates_catalog
    import templates_catalog_js
    out = html.replace("</body>",
                       templates_catalog.picker_html("ORDER") + "\n</body>", 1)
    return templates_catalog_js.inject(out, templates_catalog.catalog_items())


async def templates_catalog_api() -> JSONResponse:
    """Каталог шаблонов для окна выбора."""
    import templates_catalog
    return JSONResponse({"items": templates_catalog.catalog_items()})


def install(app, db, now) -> None:
    app.add_api_route("/orders", orders_page, methods=["GET"])
    app.add_api_route("/api/templates-catalog", templates_catalog_api, methods=["GET"])
    app.add_api_route("/orders/{number}", order_detail_page, methods=["GET"])
    app.add_api_route("/api/orders/{number}/details", order_details, methods=["GET"])
    async def mark_responded(number: str):
        body,status=_mark_responded(number,connection_factory=db)
        return JSONResponse(body,status_code=status)
    app.add_api_route("/api/orders/{number}/responded", mark_responded, methods=["POST"])

    async def start_order(number: str, request: Request = None):
        """Кнопка «Выполнить»: профиль из шаблона → заказ в топик → план."""
        try:
            body = await request.json()
        except Exception:
            body = {}
        template = str((body or {}).get("template") or "").strip()
        db_conn = db()
        try:
            cur = db_conn.cursor()
            cur.execute(
                "SELECT id, source, external_id, title, description, price, "
                "project_url, order_number, analysis_json, raw_json "
                "FROM market_projects WHERE BINARY order_number=BINARY %s LIMIT 1",
                (number,))
            row = cur.fetchone()
        finally:
            try:
                db_conn.close()
            except Exception:
                pass

        if not row:
            return JSONResponse({"ok": False, "error": "Заказ не найден"}, status_code=404)

        import start_order as starter
        import tg_notify

        evaluation = None
        try:
            analysis = json.loads(row.get("analysis_json") or "{}")
            evaluation = analysis.get("pass2") or None
        except Exception:
            evaluation = None

        order = {
            "id": row.get("id"),
            "source": row.get("source") or "",
            "external_id": row.get("external_id") or "",
            "order_number": row.get("order_number") or number,
            "title": row.get("title") or "",
            "description": row.get("description") or "",
            "price": row.get("price"),
            "project_url": row.get("project_url") or "",
        }

        files = []
        try:
            files = tg_notify._вложения(dict(row))
        except Exception:
            files = []

        # Для форка профиля chat_id — это чат ленты заказов (проверка владельца),
        # а не топик, куда потом уйдёт заказ.
        chat_id, thread_id = _тема_заказа(number)
        if not template:
            # Шаблон не задан явно — подберём по смыслу заказа.
            template = starter.pick_template(
                order.get("title") or "", order.get("description") or "")
        # Оркестрация через userbot @ds_cyber: он создаёт топик и пишет туда,
        # потому что бот не видит сообщений другого бота.
        try:
            import cyberguse_orchestrator as orch
            result = orch.run_sync(
                order, profile_template=template, materials=files)
        except Exception as exc:
            result = {"ok": False,
                      "error": "Оркестратор недоступен: %s" % str(exc)[:150]}
        status = 200 if result.get("ok") else 400
        return JSONResponse(result, status_code=status)

    app.add_api_route("/api/orders/{number}/start", start_order, methods=["POST"])
    app.add_api_route("/static/bootstrap.css", _bootstrap_css, methods=["GET"])
    app.add_api_route("/api/unified-orders", api_orders, methods=["GET"])
    print("orders_page: /orders, /api/unified-orders, /api/orders/{number}/start")


def _тема_заказа(number: str) -> tuple:
    """Чат и топик заказа, если он уже привязан. Иначе чат шлюза без топика."""
    chat = EXEC_CHAT
    try:
        import chat_topics
        chat = chat_topics._chat(None)
    except Exception:
        pass
    # Топик ищем по номеру заказа: в chat_topics он хранится как name.
    try:
        import offer_drafts
        conn = offer_drafts._connect()
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT chat_id, message_thread_id FROM chat_topics "
                "WHERE name LIKE %s ORDER BY id DESC LIMIT 1", ("%" + str(number) + "%",))
            row = cur.fetchone()
        finally:
            conn.close()
        if row and row.get("message_thread_id"):
            return (row.get("chat_id") or chat, row.get("message_thread_id"))
    except Exception:
        pass
    return (chat, None)