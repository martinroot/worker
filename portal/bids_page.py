"""Страница откликов: все заказы, где мы пытались откликнуться.

Читает реестр отзывного контура (reviews/data/registry.db, таблица flow):
время создания/обновления, статус, что с откликом (после чего заказ двигался
или упал). Не трогает MariaDB-портал — это отдельный взгляд на отклики.

  GET /bids            — HTML-страница (вся история откликов)
  GET /api/bids        — те же данные JSON (для удобства)
"""
from __future__ import annotations

import html
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

РЕЕСТР = Path(r"C:\Users\Administrator\browser-automation\reviews\data\registry.db")

# Что считается «попыткой откликнуться»: заказ прошёл классификацию, мы ответили
# или задали вопрос. waiting-account — это ожидание свободного аккаунта, отклика
# ещё не было, поэтому в «активные отклики» не входит (виден в «закрытые»/сводке).
АКТИВНЫЕ = ("bid", "need-info", "assigned", "on-review", "preparing", "new")
ЦВЕТА = {
    "bid": "#FFB02E", "need-info": "#FFB02E", "assigned": "#4FC3F7",
    "on-review": "#3DDC97", "preparing": "#98A3B3",
    "closed": "#5B6570", "failed": "#FF6B4A", "done": "#3DDC97",
}
НАЗВАНИЯ = {
    "bid": "отклик отправлен", "need-info": "нужен ответ", "assigned": "взято",
    "on-review": "на проверке", "preparing": "подготовка",
    "closed": "закрыто", "failed": "сбой", "done": "готово",
}


def _данные(состояние: str = "") -> tuple[list[dict], dict]:
    """[(заказ, aux)], сводка по статусам. aux — время, статус, что произошло."""
    if not РЕЕСТР.exists():
        return [], {"ошибка": f"реестр {РЕЕСТР} не найден"}
    try:
        con = sqlite3.connect(str(РЕЕСТР))
        con.row_factory = sqlite3.Row
        cur = con.cursor()
        условия = "WHERE 1=1"
        args: list = []
        if состояние in ("активные", "закрытые"):
            if состояние == "активные":
                inx = ",".join("?" * len(АКТИВНЫЕ))
                условия += f" AND state IN ({inx})"
                args += list(АКТИВНЫЕ)
            else:
                условия += " AND state NOT IN (" + ",".join("?" * len(АКТИВНЫЕ)) + ")"
                args += list(АКТИВНЫЕ)
        cur.execute(
            f"SELECT number, source, service, state, target, city, count, "
            f"created_at, updated_at, last_error, text, account_id "
            f"FROM flow {условия} ORDER BY updated_at DESC, id DESC LIMIT 400",
            args)
        строки = cur.fetchall()
        con.close()
    except Exception as e:  # noqa: BLE001 — страница открывается даже при сбое
        return [], {"ошибка": str(e)[:200]}

    сводка: dict[str, int] = {}
    заказы = []
    for r in строки:
        st = r["state"] or "—"
        сводка[st] = сводка.get(st, 0) + 1
        заказы.append({
            "number": r["number"], "source": r["source"], "service": r["service"],
            "state": st, "target": r["target"] or "", "city": r["city"] or "",
            "count": r["count"] or 1,
            "created": (r["created_at"] or "")[:19].replace("T", " "),
            "updated": (r["updated_at"] or "")[:19].replace("T", " "),
            "last_error": r["last_error"] or "",
            "text": (r["text"] or "")[:120],
            "account": r["account_id"] or "",
        })
    return заказы, сводка


def _ссылка(з: dict) -> str:
    """Ссылка на заказ на бирже, если знаем источник и target."""
    t = з["target"]
    if not t:
        return ""
    if з["source"] == "workzilla":
        return f"https://client.work-zilla.com/freelancer/{t}"
    if з["source"] == "kwork":
        return f"https://kwork.ru/projects/{t}"
    if з["source"] == "insolvo":
        return f"https://insolvo.com/projects/{t}"
    return ""


def _эск(v) -> str:
    return html.escape("" if v is None else str(v), quote=True)


def страница_откликов(request: Request) -> HTMLResponse:
    фильтр = request.query_params.get("state", "активные")
    заказы, сводка = _данные(фильтр)
    ошибка = сводка.get("ошибка", "")

    def пилюля(st: str) -> str:
        цв = ЦВЕТА.get(st, "#98A3B3")
        name = НАЗВАНИЯ.get(st, st)
        return (f'<span class="pill" style="color:{цв};border-color:{цв}33;'
                f'background:{цв}1A">{name} · {сводка.get(st, 0)}</span>')

    ссылки = "".join(
        f'<a class="src" href="/bids?state={f}">{f}</a>'
        for f in ("активные", "закрытые"))

    def строка(з: dict) -> str:
        url = _ссылка(з)
        заголовок = (f'<a href="{url}" target="_blank">{_эск(з["number"])}</a>'
                     if url else _эск(з["number"]))
        return f"""<tr>
  <td class="mono">{заголовок}</td>
  <td>{_эск(з["source"])}</td>
  <td>{_эск(з["service"])}</td>
  <td>{пилюля(з["state"])}</td>
  <td>{_эск(з["city"])}</td>
  <td class="num">{з["count"]}</td>
  <td class="mono dim">{_эск(з["created"])}</td>
  <td class="mono dim">{_эск(з["updated"])}</td>
  <td class="what">{_эск(з["last_error"] or з["text"] or "—")}</td>
</tr>"""

    строки = "".join(строка(з) for з in заказы) or (
        '<tr><td colspan="9" class="empty">нет заказов с откликами</td></tr>')
    предупреждение = (f'<div class="warn">реестр: {_эск(ошибка)}</div>' if ошибка else "")

    return HTMLResponse(f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>JobLock · отклики</title><style>
:root{{--bg:#0B0E13;--p:#141922;--p2:#1A2029;--l:#252D39;
  --ink:#E9EDF2;--dim:#98A3B3;--acc:#3DDC97;--hot:#FF6B4A;--warn:#FFB02E}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);
  font:15px/1.5 -apple-system,Segoe UI,Roboto,"Helvetica Neue",sans-serif;
  padding:28px}}
h1{{font-size:22px;margin:0 0 4px}}
.sub{{color:var(--dim);font-size:13px;margin-bottom:20px}}
.sub a{{color:var(--acc);text-decoration:none}}
.pill{{display:inline-block;padding:2px 9px;border-radius:20px;font-size:12px;
  background:var(--p2);border:1px solid var(--l);white-space:nowrap}}
.src{{display:inline-block;background:var(--p2);border:1px solid var(--l);
  border-radius:6px;padding:4px 12px;font-size:12px;color:var(--dim);
  text-decoration:none;margin-right:6px}}
.src:hover{{color:var(--acc)}}
.tags{{margin-bottom:18px}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th{{text-align:left;color:var(--dim);font-weight:600;font-size:11px;
  text-transform:uppercase;letter-spacing:.07em;padding:9px 8px;
  border-bottom:1px solid var(--l);position:sticky;top:0;background:var(--p)}}
td{{padding:8px;border-bottom:1px solid var(--l);vertical-align:top}}
tr:hover td{{background:var(--p2)}}
.mono{{font-family:ui-monospace,Consolas,monospace;font-size:12px}}
.num{{text-align:right;font-variant-numeric:tabular-nums}}
.dim{{color:var(--dim)}}
.what{{max-width:480px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.empty{{text-align:center;color:var(--dim);padding:32px}}
.warn{{background:#2A220E;border:1px solid #5B4720;color:var(--warn);
  padding:10px 14px;border-radius:8px;margin-bottom:18px;font-size:13px}}
@media(max-width:900px){{.what{{max-width:220px}}}}
</style></head><body>
<h1>JobLock · отклики</h1>
<div class="sub"><a href="/">← портал</a> · <a href="/dashboard">→ проекты</a> ·
  заказов в выборке: {len(заказы)} · автообновление 30 с</div>
{предупреждение}
<div class="tags">{ссылки}</div>
<div class="tags">{"".join(пилюля(с) for с in dict.fromkeys(з["state"] for з in заказы))}</div>
<table>
<thead><tr><th>Заказ</th><th>Биржа</th><th>Сервис</th><th>Статус</th>
<th>Город</th><th class="num">Кол-во</th><th>Создан</th><th>Обновлён</th><th>Что произошло</th></tr></thead>
<tbody>{строки}</tbody></table>
<script>
setTimeout(()=>location.reload(), 30000);
</script>
</body></html>""")


def api_отклики(request: Request) -> JSONResponse:
    фильтр = request.query_params.get("state", "активные")
    заказы, сводка = _данные(фильтр)
    return JSONResponse({"ok": not сводка.get("ошибка"), "count": len(заказы),
                         "summary": сводка, "orders": заказы})


def install(app, db, now) -> None:  # noqa: ANN001 — сигнатура как у dashboard
    app.add_api_route("/bids", страница_откликов, methods=["GET"])
    app.add_api_route("/api/bids", api_отклики, methods=["GET"])
    print("bids_page: /bids, /api/bids")
