"""Отдельная страница лога работы сборщиков: /portal/collector

Показывает:
  * статус сборщиков (wz_pull.py, parser.ts) — жив/мёртв;
  * время последнего сбора;
  * таблицу ошибок (все ошибки видны: wz_cache, ленты парсера, marketplace-health);
  * хронологию обработки — последовательность событий по времени.
Только чтение. Ничего не отправляет на биржи.
"""
from __future__ import annotations

import html as _html
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse
from portal_nav import NAV_CSS, render_nav

WZ_DIR = Path(r"C:/Users/Administrator/browser-automation")
CACHE = Path(__file__).with_name("wz_cache.json")
HEALTH = WZ_DIR / "marketplace-health.json"
FEED_LOGS = {
    "workzilla": WZ_DIR / "feed-log.jsonl",
    "kwork": WZ_DIR / "kwork-log.jsonl",
    "insolvo": WZ_DIR / "insolvo-log.jsonl",
    "sandbox": WZ_DIR / "sandbox-log.jsonl",
}

CSS = """
:root{--bg:#0e1116;--card:#161b22;--line:#262c35;--fg:#e6edf3;--mut:#8b949e;
--blue:#3b82f6;--green:#22c55e;--red:#ef4444;--grey:#6b7280;--amber:#f59e0b}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 -apple-system,Segoe UI,Roboto,Arial,sans-serif}
.wrap{max-width:1400px;margin:0 auto;padding:18px}
h1{font-size:20px;margin:0 0 6px;display:flex;gap:10px;align-items:center}
a{color:var(--blue);text-decoration:none}
a:hover{text-decoration:underline}
.pill{display:inline-block;padding:2px 9px;border-radius:999px;font-size:12px;font-weight:600;
white-space:nowrap;border:1px solid var(--line)}
.pill.green{background:rgba(34,197,94,.15);color:#5ee08d;border-color:rgba(34,197,94,.4)}
.pill.red{background:rgba(239,68,68,.15);color:#ff8a8a;border-color:rgba(239,68,68,.4)}
.pill.grey{background:rgba(139,148,158,.14);color:#a9b1ba;border-color:rgba(139,148,158,.35)}
.pill.amber{background:rgba(245,158,11,.15);color:#f7bf55;border-color:rgba(245,158,11,.4)}
table{width:100%;border-collapse:collapse;background:var(--card);
border:1px solid var(--line);border-radius:10px;overflow:hidden;margin-top:10px}
th,td{padding:8px 10px;text-align:left;border-bottom:1px solid var(--line);
vertical-align:top;font-size:13px}
th{color:var(--mut);font-weight:600;font-size:12px;text-transform:uppercase;
letter-spacing:.4px;background:#12171e;position:sticky;top:0}
tr:last-child td{border-bottom:none}
.mut{color:var(--mut);font-size:12.5px}
.empty{padding:26px;text-align:center;color:var(--mut)}
.section{margin-top:22px}
.section h2{font-size:15px;margin:0 0 8px;color:var(--mut)}
.badge{font-size:11.5px;padding:3px 8px;border-radius:6px;border:1px solid var(--line);
background:#10151c;color:#c9d1d9;cursor:pointer}
.badge.active{border-color:var(--blue);color:#fff}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 18px;
margin-top:10px;display:flex;gap:26px;flex-wrap:wrap;align-items:center}
.card .stat{border-right:1px solid var(--line);padding-right:16px}
.card .stat:last-child{border:none}
.card b{display:block;font-size:13px;color:var(--fg)}
.card .mut{margin-top:2px}
.nowrap{white-space:nowrap}
.mono{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:12px}
"""

def _процесс_жив_по_аргументу(argument: str) -> bool:
    try:
        ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*%s*' } | Select-Object -First 1 ProcessId") % argument
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                             capture_output=True, timeout=20).stdout or b""
        return out.strip() != b""
    except Exception:
        return False


def _читать_json(путь: Path, по_умолчанию=None):
    try:
        return json.loads(путь.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return по_умолчанию


def _хвост_файла(путь: Path, n: int = 200) -> list[str]:
    try:
        return путь.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
    except Exception:
        return []


def _возраст(iso: str) -> str:
    if not iso:
        return "—"
    try:
        д = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if д.tzinfo is None:
            from datetime import timezone
            д = д.replace(tzinfo=timezone.utc)
        мин = int((datetime.now(д.tzinfo) - д).total_seconds() // 60)
        if мин < 1:
            return "только что"
        if мин < 60:
            return f"{мин} мин назад"
        ч = мин // 60
        if ч < 24:
            return f"{ч} ч назад"
        return f"{ч // 24} д назад"
    except Exception:
        return iso


def collect() -> dict:
    кэш = _читать_json(CACHE, {}) or {}
    здоровье = _читать_json(HEALTH, {}) or {}
    ленты = здоровье.get("feeds", {}) if isinstance(здоровье, dict) else {}

    # wz_cache записи
    wz = []
    for wid, д in (кэш.items() if isinstance(кэш, dict) else []):
        if not isinstance(д, dict):
            continue
        wz.append({
            "wid": str(wid),
            "title": д.get("title") or "",
            "status": д.get("status") or "",
            "fetched_at": д.get("fetched_at") or "",
            "error": д.get("error") or "",
            "messages": д.get("messages"),
        })
    wz.sort(key=lambda x: x["fetched_at"] or "", reverse=True)

    # ленты парсера
    feed_rows = []
    for имя, д in (ленты.items() if isinstance(ленты, dict) else []):
        if not isinstance(д, dict):
            continue
        feed_rows.append({
            "источник": имя,
            "статус": д.get("status") or "",
            "last_seen": д.get("last_seen") or "",
            "last_ok": д.get("last_ok") or "",
            "cards": д.get("cards"),
            "error": д.get("error") or "",
        })
    feed_rows.sort(key=lambda x: x["источник"] or "")

    # ошибки из логов лент
    ошибки = []
    для_каждого = list(FEED_LOGS.items())
    for источник, путь in для_каждого:
        for с in _хвост_файла(путь, 200):
            с = с.strip()
            if not с:
                continue
            try:
                д = json.loads(с)
            except Exception:
                continue
            вердикт = д.get("вердикт") or ""
            err = д.get("ingest_error") or ""
            # ошибка: ingest_error не пуст, или вердикт преграда/блокировка без ingest_ok
            if err:
                ошибки.append({
                    "время": д.get("ts") or "",
                    "источник": д.get("source") or источник,
                    "id": д.get("id") or "",
                    "событие": "ошибка ingest",
                    "детали": err[:200],
                })
            elif вердикт in ("преграда", "блокировка", "ошибка") and not д.get("ingest_ok"):
                ошибки.append({
                    "время": д.get("ts") or "",
                    "источник": д.get("source") or источник,
                    "id": д.get("id") or "",
                    "событие": "вердикт: " + вердикт,
                    "детали": (д.get("преграда") or "")[:200],
                })

    # ошибки wz_cache
    for з in wz:
        if з["error"]:
            ошибки.append({
                "время": з["fetched_at"],
                "источник": "workzilla",
                "id": з["wid"],
                "событие": "ошибка опроса статуса",
                "детали": з["error"][:200],
            })

    # ошибки лент (marketplace-health)
    for ф in feed_rows:
        if ф["статус"] == "error" or ф["error"]:
            ошибки.append({
                "время": ф["last_seen"] or "",
                "источник": "лента " + ф["источник"],
                "id": "",
                "событие": "лента не отвечает",
                "детали": (ф["error"] or "")[:200],
            })

    ошибки.sort(key=lambda x: x["время"] or "", reverse=True)

    # хронология (последовательность обработки)
    хронология = []
    for з in wz:
        хронология.append({
            "время": з["fetched_at"],
            "источник": "workzilla",
            "id": з["wid"],
            "событие": "статус опрошен",
            "детали": (з["title"] or "")[:120] + (" | " + з["status"] if з["status"] else ""),
        })
    для_каждого = list(FEED_LOGS.items())
    for источник, путь in для_каждого:
        for с in _хвост_файла(путь, 300):
            с = с.strip()
            if not с:
                continue
            try:
                д = json.loads(с)
            except Exception:
                continue
            хронология.append({
                "время": д.get("ts") or "",
                "источник": д.get("source") or источник,
                "id": д.get("id") or "",
                "событие": "карточка получена · " + (д.get("вердикт") or "—"),
                "детали": (д.get("title") or "")[:120],
            })
    хронология.sort(key=lambda x: x["время"] or "", reverse=True)
    хронология = хронология[:200]

    return {
        "wz_pull_alive": _процесс_жив_по_аргументу("wz_pull.py"),
        "parser_alive": _процесс_жив_по_аргументу("parser.ts"),
        "wz_entries": len(wz),
        "wz": wz[:40],
        "feeds": feed_rows,
        "errors": ошибки[:100],
        "timeline": хронология,
        "собран_в": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def status_pill(жив: bool) -> str:
    return '<span class="pill %s">%s</span>' % (
        "green" if жив else "red",
        "работает" if жив else "стоп",
    )


def page() -> HTMLResponse:
    д = collect()

    # карточки статуса
    карточки = (
        '<div class="card">'
        '<div class="stat"><b>Сборщик Workzilla (wz_pull.py)</b>'
        '<span class="mut">opрос статусов заданий</span>'
        + status_pill(д["wz_pull_alive"]) + '</div>'
        '<div class="stat"><b>Парсер бирж (parser.ts)</b>'
        '<span class="mut">сбор лент → /api/ingest</span>'
        + status_pill(д["parser_alive"]) + '</div>'
        '<div class="stat"><b>Записей в wz_cache</b>'
        '<span class="mut">последние опрошенные задания</span>'
        f'<span class="pill grey">{д["wz_entries"]}</span></div>'
        '<div class="stat"><b>Последний сбор</b>'
        f'<span class="mut">{д["собран_в"]}</span></div>'
        '</div>'
    )

    # таблица ошибок
    err_rows = ""
    for е in д["errors"]:
        cls = "red" if "ошибка" in (е["событие"] or "") else "amber"
        err_rows += (
            "<tr>"
            f"<td class='mut mono nowrap'>{_возраст(е['время'])}</td>"
            f"<td class='mono'>{_html.escape(е['источник'] or '')}</td>"
            f"<td class='mono'>{_html.escape(е['id'] or '')}</td>"
            f"<td>{_html.escape(е['событие'] or '')}</td>"
            f"<td class='mut'>{_html.escape(е['детали'] or '')}</td>"
            "</tr>"
        )
    if not err_rows:
        err_rows = '<tr><td colspan="5" class="empty">Ошибок не обнаружено</td></tr>'
    ошибки_html = (
        '<div class="section"><h2>Ошибки</h2>'
        '<table><thead><tr><th>Время</th><th>Источник</th><th>ID</th><th>Событие</th><th>Детали</th></tr></thead>'
        f"<tbody>{err_rows}</tbody></table></div>"
    )

    # хронология
    tl_rows = ""
    for с in д["timeline"]:
        cls = "green" if "получена" in (с["событие"] or "") else "grey"
        tl_rows += (
            "<tr>"
            f"<td class='mut mono nowrap'>{_возраст(с['время'])}</td>"
            f"<td class='mono'>{_html.escape(с['источник'] or '')}</td>"
            f"<td class='mono'>{_html.escape(с['id'] or '')}</td>"
            f"<td><span class='pill {cls}'>{_html.escape(с['событие'] or '')}</span></td>"
            f"<td class='mut'>{_html.escape(с['детали'] or '')}</td>"
            "</tr>"
        )
    if not tl_rows:
        tl_rows = '<tr><td colspan="5" class="empty">Нет событий</td></tr>'
    хронология_html = (
        '<div class="section"><h2>Хронология обработки (последние события)</h2>'
        '<table><thead><tr><th>Время</th><th>Источник</th><th>ID</th><th>Событие</th><th>Детали</th></tr></thead>'
        f"<tbody>{tl_rows}</tbody></table></div>"
    )

    # ленты
    feed_rows_html = ""
    for ф in д["feeds"]:
        цвет = "green" if ф["статус"] == "ok" else ("red" if ф["статус"] == "error" else "grey")
        feed_rows_html += (
            "<tr>"
            f"<td>{_html.escape(ф['источник'])}</td>"
            f"<td><span class='pill {цвет}'>{_html.escape(ф['статус'])}</span></td>"
            f"<td class='mut'>{_возраст(ф['last_seen'])}</td>"
            f"<td class='mut'>{_возраст(ф['last_ok'])}</td>"
            f"<td class='num'>{ф['cards'] if ф['cards'] is not None else '—'}</td>"
            f"<td class='mut'>{_html.escape(ф['error'] or '—')}</td>"
            "</tr>"
        )
    if not feed_rows_html:
        feed_rows_html = '<tr><td colspan="6" class="empty">Нет данных о лентах</td></tr>'
    ленты_html = (
        '<div class="section"><h2>Ленты парсера</h2>'
        '<table><thead><tr><th>Источник</th><th>Статус</th><th>Последняя проверка</th><th>Последний OK</th><th>Карточки</th><th>Ошибка</th></tr></thead>'
        f"<tbody>{feed_rows_html}</tbody></table></div>"
    )

    wz_rows = ""
    for з in д["wz"]:
        wz_rows += (
            "<tr>"
            f"<td class='mono nowrap'>{_html.escape(з['wid'])}</td>"
            f"<td class='mut'>{_html.escape(з['title'] or '')}</td>"
            f"<td><span class='pill grey'>{_html.escape(з['status'] or '—')}</span></td>"
            f"<td class='mut'>{_возраст(з['fetched_at'])}</td>"
            f"<td class='mut num'>{з['messages'] if з['messages'] is not None else '—'}</td>"
            f"<td class='mut'>{_html.escape(з['error'] or '—')}</td>"
            "</tr>"
        )
    if not wz_rows:
        wz_rows = '<tr><td colspan="6" class="empty">Нет записей</td></tr>'
    wz_html = (
        '<div class="section"><h2>Последние опрошенные задания Workzilla</h2>'
        '<table><thead><tr><th>ID задания</th><th>Заголовок</th><th>Статус</th><th>Опрошено</th><th>Сообщений</th><th>Ошибка</th></tr></thead>'
        f"<tbody>{wz_rows}</tbody></table></div>"
    )

    html = (
        "<!doctype html><html lang=\"ru\"><head><meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">\n"
        "<title>JobLock · Лог сборщиков</title><style>" + CSS + NAV_CSS + "</style></head>\n"
        "<body><div class=\"wrap\">\n"
        + render_nav("log") + "\n"
        "<h1>Лог сборщиков</h1>\n"
        + режим_шапка() + "\n"
        + журнал_html() + "\n"
        + карточки + "\n"
        + ошибки_html + "\n"
        + хронология_html + "\n"
        + ленты_html + "\n"
        + wz_html + "\n"
        f"<p class=\"mut\" style=\"margin-top:18px\">обновлено {д['собран_в']} · автообновление 30 с</p>\n"
        "</div>\n"
        "<script>\n"
        "const apiPrefix = location.pathname.startsWith('/portal/') ? '/portal' : '';\n"
        "async function tick(){\n"
        "  try{\n"
        "    const r = await fetch(apiPrefix+'/api/collector-log',{cache:'no-store'});\n"
        "    if(!r.ok) throw new Error('HTTP '+r.status);\n"
        "    const д = await r.json();\n"
        "    // перерисовываем только карточки статуса\n"
        "    document.querySelector('.card').innerHTML = `\n"
        "      <div class=\"stat\"><b>Сборщик Workzilla (wz_pull.py)</b>\n"
        "      <span class=\"mut\">опрос статусов заданий</span>\n"
        "      ${statusPill(д.wz_pull_alive)}</div>\n"
        "      <div class=\"stat\"><b>Парсер бирж (parser.ts)</b>\n"
        "      <span class=\"mut\">сбор лент → /api/ingest</span>\n"
        "      ${statusPill(д.parser_alive)}</div>\n"
        "      <div class=\"stat\"><b>Записей в wz_cache</b>\n"
        "      <span class=\"mut\">последние опрошенные задания</span>\n"
        "      <span class=\"pill grey\">${д.wz_entries}</span></div>\n"
        "      <div class=\"stat\"><b>Последний сбор</b>\n"
        "      <span class=\"mut\">${д.собран_в}</span></div>\n"
        "    `;\n"
        "  }catch(e){\n"
        "    console.log('collector tick failed', e);\n"
        "  }\n"
        "}\n"
        "function statusPill(жив){\n"
        "  return '<span class=\"pill '+(жив?'green':'red')+'\">'+(жив?'работает':'стоп')+'</span>';\n"
        "}\n"
        "tick(); setInterval(tick, 30000);\n"
        "</script>\n"
        "</body></html>"
    )
    return HTMLResponse(html)


def api_collector_log(req: Request):
    from collector_log import собирать
    from fastapi.responses import JSONResponse
    return JSONResponse({"ok": True, **собирать()})


def install(application) -> None:
    application.get("/collector")(page)
    application.get("/api/collector-log")(api_collector_log)
    print("collector_page: /collector, /api/collector-log")

def режим_шапка() -> str:
    """Жирная строка текущего режима (владелец: «выводи жирно текущий режим»)."""
    import json as _json
    from pathlib import Path as _P
    цвета = {"search": "#4FC3F7", "chat": "#FFB02E", "execute": "#3DDC97"}
    подписи = {"search": "ПОИСК ЗАКАЗОВ", "chat": "ОБЩЕНИЕ С ЗАКАЗЧИКАМИ",
               "execute": "ИСПОЛНЕНИЕ ЗАКАЗА"}
    try:
        ст = _json.loads(_P(__file__).with_name("cycle_state.json").read_text(encoding="utf-8"))
    except Exception:
        ст = {}
    режим = str(ст.get("режим") or "?")
    метка = подписи.get(режим, режим.upper())
    цвет = цвета.get(режим, "#98A3B3")
    доп = f" · фокус {ст['фокус']}" if ст.get("фокус") else ""
    обновлено = ст.get("обновлено") or ""
    return (f'<div style="margin:10px 0 4px;font-size:20px;font-weight:800;'
            f'color:{цвет};letter-spacing:.5px">&#9679; РЕЖИМ: {метка}{доп}</div>'
            f'<div style="color:#7a8494;font-size:12px;margin-bottom:8px">'
            f'обновлено {обновлено} &middot; поиск раз в 60 с &middot; общение раз в 300 с &middot; '
            f'исполнение — только фокус</div>')


def журнал_html() -> str:
    """Последовательный журнал цикла: события и переключения (триггеры)."""
    import html as _html
    import json as _json
    from pathlib import Path as _P
    try:
        строки = _P(__file__).with_name("cycle_journal.jsonl").read_text(encoding="utf-8").splitlines()
    except Exception:
        return ""
    recs = []
    for с in строки[-40:]:
        try:
            recs.append(_json.loads(с))
        except Exception:
            continue
    if not recs:
        return ""
    rows = []
    for r in reversed(recs):
        ev = _html.escape(str(r.get("event") or ""))
        det = _html.escape(str(r.get("detail") or ""))[:160]
        тр = _html.escape(str(r.get("триггер") or ""))
        стиль = 'style="color:#FFB02E;font-weight:700"' if "переключ" in ev else ""
        rows.append(f"<li><b>{_html.escape(r.get('ts',''))}</b> "
                    f"<span {стиль}>[{ev}]</span> {det}"
                    + (f" <i>(триггер: {тр})</i>" if тр else "") + "</li>")
    return ('<div style="margin:14px 0"><b>Журнал цикла (последовательно)</b>'
            '<ul style="font-size:13px;line-height:1.55">' + "".join(rows) + "</ul></div>")



