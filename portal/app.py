"""
JobLock Portal — туду-дашборд и точка входа агентского слоя (Python).
Работает поверх php-портала (nginx :8080 проксирует /portal/ сюда).

Фаза 1: канбан-дашборд задач с прогресс-барами. Далее сюда же встанет
раннер агентов и шлюз бирж. JSON API под /api/tasks.
Привязка 127.0.0.1 — только локально, наружу не смотрим.
"""
from __future__ import annotations
import os, json, datetime, asyncio, time
import uvicorn
from fastapi import FastAPI, Request, Body
from fastapi.responses import HTMLResponse, JSONResponse
import pymysql
import mll2
import mll2_page
import mll_reply
import reply_test_page
DB = dict(host='127.0.0.1', user='pma', password='WhoviQuayb4',
          database='joblock', charset='utf8mb4', cursorclass=pymysql.cursors.DictCursor)
PORT = 8701




app = FastAPI(title="JobLock Portal", docs_url=None, redoc_url=None)

# ── Журнал ошибок: 500-е раньше пропадали — stderr у launch_portal.bat не
# перенаправлен. Любое необработанное исключение пишем в portal_errors.log.
ОШИБКИ_ПОРТАЛА = os.path.join(os.path.dirname(os.path.abspath(__file__)), "portal_errors.log")


@app.middleware("http")
async def _журнал_ошибок(request, call_next):
    try:
        ответ = await call_next(request)
        # Единая тема для ВСЕХ страниц — локальные стили не должны делить
        # портал на светлую/тёмную темы. Инъекция только в HTML-ответы.
        if getattr(ответ, 'headers', {}).get('content-type', '').startswith('text/html'):
            import portal_theme
            chunks = []
            async for chunk in ответ.body_iterator:
                if isinstance(chunk, (bytes, bytearray)):
                    chunks.append(chunk)
            body = b''.join(chunks)
            from starlette.responses import HTMLResponse as _HTML
            headers = {k: v for k, v in ответ.headers.items()
                       if k.lower() not in ('content-length', 'content-type')}
            new = portal_theme.inject(body.decode('utf-8', errors='replace'))
            ответ = _HTML(new, status_code=ответ.status_code, headers=headers)
        return ответ
    except Exception:
        import traceback as _tb
        with open(ОШИБКИ_ПОРТАЛА, "a", encoding="utf-8") as _ф:
            _ф.write("=== %s %s ===\n" % (
                datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                request.url.path))
            _ф.write(_tb.format_exc() + "\n")
        return JSONResponse({"ok": False,
                             "ошибка": "internal error — см. portal_errors.log"},
                            status_code=500)



def clean(rows):
    """Datetime → iso-строки, чтобы json.dumps не падал (created/updated)."""
    out = []
    for r in rows:
        d = dict(r)
        for k, v in d.items():
            if isinstance(v, (datetime.datetime, datetime.date)):

                d[k] = v.isoformat(timespec='seconds')
        out.append(d)
    return out


def db():
    c = pymysql.connect(**DB)
    c.autocommit(True)
    return c


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


@app.get('/')
def index(request: Request):
    """Лента заказов (единая база market_projects) — основной экран."""
    import orders_page
    return orders_page.orders_page(request)


@app.get('/templates')
def templates_catalog_page():
    """Каталог шаблонов Jobsy — самостоятельная страница."""
    import templates_page
    return HTMLResponse(templates_page.page())


@app.get('/skills')
def skills_page(request: Request):
    """Автономная внешняя база скиллов с группировкой по тегам."""
    import skills_page as ui
    return ui.page(request)


@app.get('/skills/api/get')
def skills_api_get(request: Request):
    import skills_page as ui
    return ui.api_get(request)


@app.get('/execution')
def execution_page():
    """Создание заказа, назначение агента и чат — самостоятельная страница."""
    import execution_page as execution_ui
    return HTMLResponse(execution_ui.page())


@app.get('/log')
def log_page():
    """Реалтайм-лог работы центра: статус шагов + объединённая лента."""
    import live_log
    return HTMLResponse(live_log.страница())


@app.get('/log_v2')
def log_v2_page():
    """Операторский интерфейс нового диспетчера: реальные записи и isolated DEBUG runs."""
    import log_v2_phases as log_v2
    return HTMLResponse(log_v2.page())


@app.get('/api/log/system')
def api_log_system(req: Request):
    """Unified system timeline: read-only legacy logs plus dispatcher events."""
    try:
        import system_log
        limit = int(req.query_params.get('limit', '500'))
        result = system_log.collect_system_events([], limit=limit)
        return JSONResponse(result)
    except (ValueError, TypeError) as exc:
        return JSONResponse({'ok': False, 'error': str(exc)}, status_code=400)
    except Exception as exc:
        print(f'System log read failed: {type(exc).__name__}', flush=True)
        return JSONResponse({'ok': False, 'error': 'Could not read unified system log'}, status_code=500)


def _new_contour_state(dispatcher=None):
    if dispatcher is None:
        from isolated_control import get_control
        dispatcher = get_control().dispatcher()
    paused = dispatcher.store.is_paused()
    live = [r for r in dispatcher.store.list() if r.get('mode') == 'live']
    return {
        'ok': True, 'running': not paused, 'paused': paused,
        'queued_live': sum(r.get('status') in {'queued', 'retry'} for r in live),
        'running_live': sum(r.get('status') == 'running' for r in live),
        'blocked_live': sum(r.get('status') in {'waiting', 'needs_review'} for r in live),
    }


@app.get('/api/log/system/state')
def api_log_system_state():
    try:
        return JSONResponse(_new_contour_state())
    except Exception as exc:
        print(f'New contour state read failed: {type(exc).__name__}', flush=True)
        return JSONResponse({'ok': False, 'error': 'Could not read new contour state'}, status_code=500)


@app.post('/api/log/system/contour')
async def api_log_system_contour(req: Request):
    try:
        body = await req.json()
        if not isinstance(body, dict) or type(body.get('running')) is not bool:
            return JSONResponse({'ok': False, 'error': 'running must be boolean'}, status_code=400)
        if body.get('confirm') is not True:
            return JSONResponse({'ok': False, 'error': 'explicit confirmation required'}, status_code=409)
        from isolated_control import get_control
        dispatcher = get_control().dispatcher()
        if (not dispatcher.store.is_paused()) != body['running']:
            dispatcher.pause(not body['running'])
        state = _new_contour_state(dispatcher)
        if state['running'] is not body['running']:
            return JSONResponse({'ok': False, 'error': 'new contour state did not verify'}, status_code=500)
        return JSONResponse(state)
    except Exception as exc:
        print(f'New contour toggle failed: {type(exc).__name__}', flush=True)
        return JSONResponse({'ok': False, 'error': 'Could not change new contour state'}, status_code=500)


@app.get('/api/log/live')
def api_log_live():
    """Снимок реалтайма для /log (поллинг каждые 3 с)."""
    import live_log
    д = live_log.собрать()
    try:
        настр = _настройки_чтение()
        д["авто"] = {"вкл": bool(настр.get("авто")),
                     "последний": настр.get("авто_последний")}
        д["пауза"] = _пауза_прочитать()
        д["режимы"] = _режимы_прочитать()
    except Exception:
        д["авто"] = {"вкл": False, "последний": None}
    return JSONResponse(д)


@app.get('/api/log/isolated/orders')
def api_log_isolated_orders():
    try:
        from isolated_control import get_control
        return JSONResponse({'ok': True, 'orders': get_control().list_orders()})
    except Exception as exc:
        print(f'Isolated order list failed: {type(exc).__name__}', flush=True)
        return JSONResponse({'ok': False, 'error': 'Could not list eligible orders'}, status_code=500)


@app.get('/api/log/isolated/summary')
def api_log_isolated_summary():
    try:
        from isolated_control import get_control
        return JSONResponse({'ok': True, 'summary': get_control().summary()})
    except Exception as exc:
        print(f'Isolated summary failed: {type(exc).__name__}', flush=True)
        return JSONResponse({'ok': False, 'error': 'Could not read dispatcher snapshot'}, status_code=500)


@app.get('/api/log/isolated/records')
def api_log_isolated_records(req: Request):
    try:
        from isolated_control import get_control
        q = req.query_params
        limit = min(100, max(1, int(q.get('limit', '50'))))
        offset = max(0, int(q.get('offset', '0')))
        records = get_control().list_records(q.get('system',''), q.get('kind',''), q.get('status',''), offset, limit)
        return JSONResponse({'ok': True, 'records': records, 'limit': limit, 'offset': offset})
    except (ValueError, TypeError) as exc:
        return JSONResponse({'ok': False, 'error': str(exc)}, status_code=400)
    except Exception as exc:
        print(f'Isolated record list failed: {type(exc).__name__}', flush=True)
        return JSONResponse({'ok': False, 'error': 'Could not list dispatcher records'}, status_code=500)


@app.post('/api/log/isolated/sync')
async def api_log_isolated_sync():
    try:
        from isolated_control import get_control
        result = await asyncio.to_thread(get_control().sync_snapshot)
        return JSONResponse({'ok': True, 'result': result, 'summary': get_control().summary()})
    except Exception as exc:
        print(f'Legacy snapshot sync failed: {type(exc).__name__}', flush=True)
        return JSONResponse({'ok': False, 'error': 'Read-only source sync failed'}, status_code=500)


@app.get('/api/log/isolated/stages')
def api_log_isolated_stages(req: Request):
    from isolated_control import get_control
    q = req.query_params
    stages = get_control().stages(q.get('system',''), q.get('kind',''), q.get('key',''))
    return JSONResponse({'ok': True, 'stages': stages, 'mode': 'manual_live'})


@app.post('/api/log/isolated/mode')
async def api_log_isolated_mode(req: Request):
    try:
        body = await req.json()
        from isolated_control import get_control
        result = await asyncio.to_thread(get_control().switch_mode, body.get('mode'), body.get('target',''),
                                         confirm=body.get('confirm') is True)
        return JSONResponse({'ok': True, 'mode': result})
    except ValueError as exc:
        return JSONResponse({'ok': False, 'error': str(exc)}, status_code=409)
    except Exception as exc:
        print(f'Phase mode switch failed: {type(exc).__name__}', flush=True)
        return JSONResponse({'ok': False, 'error': 'Could not switch live phase'}, status_code=500)


@app.get('/api/log/isolated/runs')
def api_log_isolated_runs():
    try:
        from isolated_control import get_control
        return JSONResponse({'ok': True, 'runs': get_control().runs()})
    except Exception as exc:
        print(f'Isolated run list failed: {type(exc).__name__}', flush=True)
        return JSONResponse({'ok': False, 'error': 'Could not list isolated runs'}, status_code=500)


@app.post('/api/log/isolated/runs')
async def api_log_isolated_start(req: Request):
    try:
        body = await req.json()
        from isolated_control import get_control
        if body.get('system') is not None:
            run = get_control().start_record(body.get('system'), body.get('kind'), body.get('key'),
                                             body.get('stage'), req.headers.get('Idempotency-Key'))
        else:
            run = get_control().start(body.get('target'), body.get('stage'), req.headers.get('Idempotency-Key'))
        initial = run.get('initial_input', {})
        return JSONResponse({'ok': True, 'run': {'id': run['id'], 'order_id': run['order_id'],
            'mode': run['mode'], 'status': run['status'], 'stage': run['scenario']['steps'][0]['id'],
            'system': initial.get('system'), 'kind': initial.get('kind'), 'key': initial.get('key'),
            'target': initial.get('target')}})
    except ValueError as exc:
        return JSONResponse({'ok': False, 'error': str(exc)}, status_code=409)
    except Exception as exc:
        print(f'Isolated run start failed: {type(exc).__name__}', flush=True)
        return JSONResponse({'ok': False, 'error': 'Could not start isolated DEBUG run'}, status_code=500)


@app.post('/api/log/isolated/runs/{run_id}/step')
async def api_log_isolated_step(run_id: str, req: Request):
    try:
        from isolated_control import get_control
        result = await asyncio.to_thread(get_control().step, run_id, req.headers.get('Idempotency-Key'))
        return JSONResponse({'ok': True, 'result': result,
                             'trace': get_control().trace(run_id)})
    except ValueError as exc:
        return JSONResponse({'ok': False, 'error': str(exc)}, status_code=409)
    except Exception as exc:
        print(f'Isolated step failed: {type(exc).__name__}', flush=True)
        return JSONResponse({'ok': False, 'error': 'Isolated stage failed; inspect the run trace'}, status_code=500)


@app.get('/api/log/isolated/runs/{run_id}')
def api_log_isolated_trace(run_id: str):
    try:
        from isolated_control import get_control
        return JSONResponse({'ok': True, 'trace': get_control().trace(run_id)})
    except ValueError as exc:
        return JSONResponse({'ok': False, 'error': str(exc)}, status_code=404)
    except Exception as exc:
        print(f'Isolated trace read failed: {type(exc).__name__}', flush=True)
        return JSONResponse({'ok': False, 'error': 'Could not read isolated run trace'}, status_code=500)


# ── MLL: анализ лога, постановка задач агенту ──────────────────────────
import urllib.request as _ури

НАСТРОЙКИ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mll_settings.json")
ПАУЗА_ФАЙЛ = r"C:\Users\Administrator\browser-automation\reviews\data\pause.json"
РЕЖИМЫ_ФАЙЛ = r"C:\Users\Administrator\browser-automation\reviews\data\modes_allowed.json"


def _пауза_прочитать() -> bool:
    try:
        return bool(json.load(open(ПАУЗА_ФАЙЛ, encoding="utf-8")).get("вкл"))
    except Exception:
        return False


def _режимы_прочитать() -> dict:
    try:
        return json.load(open(РЕЖИМЫ_ФАЙЛ, encoding="utf-8"))
    except Exception:
        return {"search": True, "chat": True, "execute": True, "submit": True}


@app.post("/api/log/pause")
async def api_log_pause(req: Request):
    """Кнопка «Пауза»: контур не трогает браузеры вовсе (шаги пропускаются)."""
    тело = await req.json()
    вкл = bool(тело.get("вкл"))
    with open(ПАУЗА_ФАЙЛ, "w", encoding="utf-8") as f:
        json.dump({"вкл": вкл}, f, ensure_ascii=False)
    return JSONResponse({"ok": True, "пауза": вкл})


@app.post("/api/log/режимы")
@app.post("/api/log/modes")
async def api_log_modes(req: Request):
    """Галочки доступных режимов (отладка): выключенные не выбираются."""
    тело = await req.json()
    д = _режимы_прочитать()
    for ключ in ("search", "chat", "execute", "submit"):
        if ключ in тело:
            д[ключ] = bool(тело[ключ])
    if not any(д.values()):
        д["search"] = True   # хотя бы поиск всегда доступен, иначе полный стоп
    with open(РЕЖИМЫ_ФАЙЛ, "w", encoding="utf-8") as f:
        json.dump(д, f, ensure_ascii=False, indent=1)
    return JSONResponse({"ok": True, "режимы": д})
СПИСОК_MLL = [
    "anthropic/claude-opus-5.5",
    "openai/gpt-6-astra",
    "moonshotai/kimi-k3",
    "openai/gpt-5.6-sol",
    "anthropic/claude-opus-5",
    "z-ai/glm-5.3",
    "deepseek/deepseek-v4.1-flash",
    "anthropic/claude-fable-5.1",
    "z-ai/glm-5.3-flash",
    "anthropic/claude-sonnet-5.5",
]


def _настройки_чтение() -> dict:
    try:
        with open(НАСТРОЙКИ, encoding="utf-8") as f:
            д = json.load(f)
    except Exception:
        д = {}
    if д.get("модель") not in СПИСОК_MLL:
        д["модель"] = СПИСОК_MLL[0]
    return д


def _настройки_запись(д: dict) -> dict:
    с = _настройки_чтение()
    if д.get("модель") in СПИСОК_MLL:
        с["модель"] = д["модель"]
    if "key" in д:
        с["key"] = str(д.get("key") or "").strip()
    if "авто" in д:
        с["авто"] = bool(д["авто"])
    if "авто_последний" in д:
        с["авто_последний"] = д["авто_последний"]
    for служ in ("цены", "цены_обновлены"):
        if служ in д:
            с[служ] = д[служ]
    try:
        with open(НАСТРОЙКИ, "w", encoding="utf-8") as f:
            json.dump(с, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    return с


def _ключ_ор() -> str:
    """Ключ OpenRouter — из hermes .env (настройки portal приоритетнее не нужны)."""
    for путь in (os.path.expandvars(r"%LOCALAPPDATA%\hermes\.env"),
                 os.path.expandvars(r"%USERPROFILE%\AppData\Local\hermes\.env")):
        try:
            for стр in open(путь, encoding="utf-8", errors="replace"):
                if стр.startswith("OPENROUTER_API_KEY="):
                    return стр.split("=", 1)[1].strip()
        except Exception:
            continue
    return ""




def _цены_моделей(принудительно: bool = False) -> dict:
    """Прайс OpenRouter: {модель: {"in": $ за 1M, "out": $ за 1M}}.
    Источник — GET /api/v1/models (pricing за токен -> умножаем на 1e6).
    Кэш в mll_settings.json (обновляем в сутки или по принудительному
    запросу), чтобы каждый GET настроек не дёргал OpenRouter."""
    с = _настройки_чтение()
    кэш = с.get("цены") or {}
    возраст_ч = с.get("цены_обновлены") or 0
    if (not принудительно) and кэш and (time.time() - возраст_ч) < 24 * 3600:
        return кэш
    ключ = _ключ_ор()
    if not ключ:
        return кэш
    try:
        r = _ури.Request("https://openrouter.ai/api/v1/models",
                         headers={"Authorization": "Bearer " + ключ})
        дан = json.loads(_ури.urlopen(r, timeout=40).read().decode("utf-8"))
        прайс = {}
        for m in дан.get("data", []):
            if m.get("id") in СПИСОК_MLL:
                pr = m.get("pricing") or {}
                прайс[m["id"]] = {
                    "in": round(float(pr.get("prompt") or 0) * 1_000_000, 4),
                    "out": round(float(pr.get("completion") or 0) * 1_000_000, 4),
                }
        if прайс:
            с["цены"] = прайс
            с["цены_обновлены"] = time.time()
            _настройки_запись({"цены": прайс, "цены_обновлены": с["цены_обновлены"]})
            return прайс
    except Exception:
        pass
    return кэш


@app.get("/api/log/settings")
def api_log_settings():
    с = _настройки_чтение()
    return JSONResponse({"модель": с.get("модель"), "модели": СПИСОК_MLL,
                         "key_задан": bool(с.get("key")),
                         "цены": _цены_моделей(),
                         "авто": bool(с.get("авто")),
                         "авто_последний": с.get("авто_последний")})


@app.post("/api/log/settings")
async def api_log_settings_save(req: Request):
    тело = await req.json()
    с = _настройки_запись(тело)
    return JSONResponse({"ok": True, "модель": с.get("модель"),
                         "key_задан": bool(с.get("key"))})


@app.get("/api/log/download")
def api_log_download():
    """Лог: последние 300 записей одной строкой на событие (скачивание)."""
    import live_log
    д = live_log.собрать()
    лента = д.get("лента", [])[:300]
    г = д.get("глобальный", {})
    ф = г.get("фаза", {})
    шапка = [
        "JobLock · лог /portal/log · скачан %s" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "фаза: %s/4 %s (в фазе %s с) | инструмент: %s"
        % (ф.get("номер"), ф.get("текущий_режим"), ф.get("в_фазе_с"),
           (ф.get("инструмент") or "—")[:160]),
        "ожидания: %s" % ("; ".join(ф.get("ожидания") or []) or "—"),
        "записей: %d" % len(лента),
        "-" * 100,
        "время | РЕЖИМ | ID заказа | статус заказа | шаг | событие",
    ]
    строки = шапка[:]
    for e in лента:
        строки.append("%s | %-9s | %-9s | %-22s | %-14s | %s" % (
            e.get("время", ""), e.get("режим") or "—",
            e.get("заказ") or "—", (e.get("статус_заказа") or "")[:22],
            (e.get("шаг") or "")[:14], (e.get("событие") or "")))
    тело = "\n".join(строки)
    имя = "joblock-log-%s.txt" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    from fastapi.responses import Response
    return Response(content=тело, media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="%s"' % имя})


def _промт_анализа(снимок: dict) -> str:
    """Промт MLL: анализ лога + текущее время (для оценки простоя)."""
    лента = снимок.get("лента", [])[:300]
    г = снимок.get("глобальный", {})
    ф = г.get("фаза", {})
    сейчас = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    буфер = [
        "Ты — аналитик НЕПРЕРЫВНОГО автоматизированного конвейера заказов "
        "(Workzilla: отклики → переписка → исполнение → публикация → сдача).",
        "ТЕКУЩЕЕ ВРЕМЯ: %s (местное, UTC+3). Используй его, чтобы оценить "
        "время простоя: смотри на разрывы времени между событиями лога и на "
        "строки ожиданий." % сейчас,
        "",
        "ГЛОБАЛЬНОЕ СОСТОЯНИЕ:",
        "- фаза: %s/4 %s, в фазе %s с" % (ф.get("номер"), ф.get("текущий_режим"),
                                          ф.get("в_фазе_с")),
        "- инструмент сейчас: %s" % ((ф.get("инструмент") or "—")[:300]),
        "- ожидания: %s" % ("; ".join(ф.get("ожидания") or []) or "—"),
        "- очередь: %s" % ("; ".join(
            "%s(%s)" % (o.get("заказ"), o.get("подпись"))
            for o in (г.get("очередь") or [])[:8]) or "пусто"),
        "- шаги центра: %s" % ("; ".join(
            "%s=%s" % (s.get("имя"), (s.get("код") or "ok"))
            for s in (г.get("шаги") or [])[:10])),
        "",
        "ЛОГ (новые сверху, %d записей, формат: время | режим | заказ | шаг | событие):"
        % len(лента),
    ]
    for e in лента:
        буфер.append("%s | %-8s | %-9s | %-12s | %s" % (
            e.get("время", ""), e.get("режим") or "—", e.get("заказ") or "—",
            (e.get("шаг") or "")[:12], (e.get("событие") or "")[:220]))
    буфер += [
        "",
        "АНАЛИЗ:",
        "1. Простои: где и сколько система стояла (по разрывам времени и ожиданиям); "
        "какие ожидания законные (HOLD с датой), а какие — зависание.",
        "2. Блокеры: сбои, ошибки, зацикливания, режимы, которые не переключаются, "
        "заказы, которые не двигаются, кривые процессы.",
        "3. Непрерывность: идёт ли конвейер без пауз больше 2 минут.",
        "",
        "ОТВЕТ — строго JSON, без markdown и пояснений вокруг:",
        '{"task": false, "рекомендации": ["..."]}',
        "— если процесс непрерывен, блокеров и простоев сверх ожиданий НЕТ.",
        'Иначе: {"task": "<ровно ОДНА задача агенту, одна строка, с глагола: что починить>", '
        '"блокер": "<короткий диагноз одним предложением>", '
        '"рекомендации": ["<что ещё улучшить>"]}.',
        "task — ровно ОДНА задача на итеративную доработку, максимум 250 знаков.",
    ]
    return "\n".join(буфер)


@app.post("/api/log/analyze")
async def api_log_analyze(req: Request):
    """MLL: анализ текущего лога. task:false — всё хорошо; иначе ровно одна задача."""
    import live_log
    тело = {}
    try:
        тело = await req.json()
    except Exception:
        pass
    с = _настройки_чтение()
    модель = тело.get("модель") or с.get("модель") or СПИСОК_MLL[0]

    # ВАЖНО: сбор промта и вызов модели — в отдельном потоке (иначе
    # блокирующий urlopen встаёт на event loop и весь портал замирает
    # до конца анализа: поллинг /api/log/live перестаёт отвечать).
    def _работа() -> dict:
        снимок = live_log.собрать()
        промт = _промт_анализа(снимок)
        ключ = _ключ_ор()
        if not ключ:
            raise RuntimeError("нет OPENROUTER_API_KEY")
        # Провайдер ИНОГДА возвращает content: null (особенно на повторных
        # быстрых запросах) — ретраим до 3 раз, прежде чем отдавать ошибку.
        for попытка in range(3):
            результат = _запрос_модели(ключ, модель, промт)
            if результат.get("текст"):
                return результат
            time.sleep(1.5)
        return результат

    def _запрос_модели(ключ: str, модель: str, промт: str) -> dict:
        зап = json.dumps({
            "model": модель,
            "temperature": 0,
            # glm-5.3 — reasoning-модель: её thinking сначала занимает
            # место, и при малом лимите контент-JSON не успевает появиться
            # (finish=length, content:null). 6000 — мыслит успевает,
            # цена потолок ~1 цент.
            "max_tokens": 6000,
            "messages": [
                {"role": "system",
                 "content": "Ты отвечаешь ТОЛЬКО валидным JSON по требованиям пользователя."},
                {"role": "user", "content": промт},
            ],
        }).encode("utf-8")
        r = _ури.Request(
            "https://openrouter.ai/api/v1/chat/completions",
            data=зап,
            headers={"Authorization": "Bearer " + ключ,
                     "Content-Type": "application/json"},
            method="POST")
        ответ = _ури.urlopen(r, timeout=120).read().decode("utf-8")
        дан = json.loads(ответ)
        usage = дан.get("usage") or {}
        ч = (дан.get("choices") or [{}])[0]
        текст = (ч.get("message") or {}).get("content") or ""
        if not текст:
            # диагностика пустых ответов: finish_reason и сырые поля
            try:
                with open(ОШИБКИ_ПОРТАЛА, "a", encoding="utf-8") as _ж:
                    _ж.write("=== %s пустой content | модель %s | finish=%r | error=%s ===\n%s\n" % (
                        datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        модель, ч.get("finish_reason"),
                        json.dumps(дан.get("error"))[:300], ответ[:700]))
            except Exception:
                pass
        return {"текст": текст,
                "in": int(usage.get("prompt_tokens") or 0),
                "out": int(usage.get("completion_tokens") or 0),
                "cost_провайдера": usage.get("cost")}

    try:
        рез_пров = await asyncio.get_event_loop().run_in_executor(None, _работа)
        текст = рез_пров.get("текст") or ""
    except Exception as e:
        return JSONResponse({"ok": False, "ошибка": str(e)[:300],
                             "модель": модель}, status_code=502)
    if not текст.strip():
        # провайдер иногда возвращает content: null (обрыв/фильтр) — раньше
        # это падало в 500 с «Internal S...» в UI; теперь — понятная ошибка,
        # сырой ответ пишем в журнал для диагностики.
        try:
            с_ж = _настройки_чтение()
        except Exception:
            с_ж = {}
        try:
            with open(ОШИБКИ_ПОРТАЛА, "a", encoding="utf-8") as _ф:
                _ф.write("=== %s /api/log/analyze: пустой content модели %s ===\n" % (
                    datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), модель))
        except Exception:
            pass
        return JSONResponse({"ok": False, "модель": модель,
                             "ошибка": "модель вернула пустой ответ (content: null) — повторите анализ"},
                            status_code=502)
    чист = текст.strip()
    if чист.startswith("```"):
        чист = чист.strip("`")
        if чист.startswith("json"):
            чист = чист[4:]
    i, j = чист.find("{"), чист.rfind("}")
    рез, разбор_ошибки = None, None
    if i >= 0 and j > i:
        try:
            рез = json.loads(чист[i:j + 1])
        except Exception as e:
            разбор_ошибки = str(e)[:120]
    if рез is None:
        рез = {"task": False, "ошибка_разбора": разбор_ошибки or "не найден JSON",
               "сырой_вывод": текст[:600]}
    задача = рез.get("task")
    if isinstance(задача, str):
        задача = задача.strip()[:250]
    elif задача is not False:
        задача = False
    # СТОИМОСТЬ ВЫЗОВА: токены из usage провайдера; цена — по прайсу
    # модели (in/out за 1M), либо cost провайдера, если он его вернул.
    токены_in = рез_пров.get("in") or 0
    токены_out = рез_пров.get("out") or 0
    прайс = (_цены_моделей() or {}).get(модель) or {}
    цена_за_1m_в = прайс.get("in")
    цена_за_1m_о = прайс.get("out")
    usd = рез_пров.get("cost_провайдера")
    if not isinstance(usd, (int, float)):
        usd = None
    if usd is None and цена_за_1m_в is not None and цена_за_1m_о is not None:
        usd = (токены_in / 1_000_000 * float(цена_за_1m_в)
               + токены_out / 1_000_000 * float(цена_за_1m_о))
    return JSONResponse({
        "ok": True,
        "модель": модель,
        "время_анализа": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "task": задача,
        "блокер": рез.get("блокер", ""),
        "рекомендации": рез.get("рекомендации") or [],
        "сырой": (рез.get("сырой_вывод") or ""),
        "usage": {
            "in": токены_in,
            "out": токены_out,
            "usd": (round(usd, 6) if isinstance(usd, (int, float)) else None),
            "in_usd_за_1m": цена_за_1m_в,
            "out_usd_за_1m": цена_за_1m_о,
        },
    })


@app.post("/api/log/task")
async def api_log_task(req: Request):
    """MLL → TASK: поставить ровно одну задачу агенту по API.

    Канал 1 — трекер task_queue.php (если задан X-Ingest-Key в настройках).
    Канал 2 — /api/tasks этого портала (работает всегда)."""
    тело = await req.json()
    текст = str(тело.get("текст") or "").strip()[:250]
    if not текст:
        return JSONResponse({"ok": False, "ошибка": "пустая задача"}, status_code=400)
    с = _настройки_чтение()
    ключ = тело.get("key") or с.get("key") or os.environ.get("X_INGEST_KEY", "")
    ошибка_трекера = ""

    # HTTP — в отдельном потоке: вызов САМОГО СЕБЯ (канал «портал») из
    # event loop блокируется — луп не успевает обработать внутренний
    # запрос и роут падал в 502 с таймаутом.
    def _поставить() -> dict:
        ошибка_трекера = ""
        # Трекер принимает наш IP (195.63.128.99) БЕЗ ключа — просто POST
        # с телом (24.10, обновлённый контракт); ключ добавляем, если задан.
        заголовки = {"Content-Type": "application/json"}
        if ключ:
            заголовки["X-Ingest-Key"] = ключ
        try:
            зап = json.dumps({"project_ref": "WINTASK", "title": текст,
                              "prio": 2, "source": "mll-log"}).encode("utf-8")
            r = _ури.Request(
                "http://5.144.179.170:8080/api/task_queue.php", data=зап,
                headers=заголовки, method="POST")
            отв = json.loads(_ури.urlopen(r, timeout=30).read().decode("utf-8"))
            return {"ok": bool(отв.get("ok")), "канал": "трекер",
                    "task_id": отв.get("task_id"),
                    "dup": отв.get("dup", False)}
        except Exception as e:
            ошибка_трекера = str(e)[:200]
        r2 = _ури.Request(
            "http://127.0.0.1:%d/api/tasks" % PORT,
            data=json.dumps({"title": текст, "status": "todo",
                             "note": "MLL-анализ лога"}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        отв2 = json.loads(_ури.urlopen(r2, timeout=20).read().decode("utf-8"))
        return {"ok": True, "канал": "портал", "task_id": отв2.get("id"),
                "заметка": "трекер недоступен: " + ошибка_трекера}

    try:
        рез = await asyncio.get_event_loop().run_in_executor(None, _поставить)
        return JSONResponse(рез)
    except Exception as e:
        return JSONResponse({"ok": False, "ошибка": "оба канала недоступны: %s | %s"
                             % (ошибка_трекера, str(e)[:160])}, status_code=502)



# ── АВТО-MML: раз в 15 минут анализ лога + автопостановка задачи ──────
# (владелец: «галочка — агент каждые 15 минут анализирует и отправляет
#  задачи по логу на исправление»). Галочка живёт в mll_settings.авто,
#  результат каждого прогона — в настройках (авто_последний), его же
#  показывает лента /portal/log.
АВТО_ИНТЕРВАЛ_С = 15 * 60


async def _авто_анализ(модель: str) -> dict:
    """Один прогон анализа (та же логика, что у кнопки, но из цикла)."""
    import live_log
    снимок = live_log.собрать()
    промт = _промт_анализа(снимок)
    ключ = _ключ_ор()
    if not ключ:
        return {"ok": False, "ошибка": "нет OPENROUTER_API_KEY"}

    def _запрос() -> dict:
        зап = json.dumps({
            "model": модель, "temperature": 0, "max_tokens": 6000,
            "messages": [
                {"role": "system",
                 "content": "Ты отвечаешь ТОЛЬКО валидным JSON по требованиям пользователя."},
                {"role": "user", "content": промт}]}).encode("utf-8")
        r = _ури.Request(
            "https://openrouter.ai/api/v1/chat/completions", data=зап,
            headers={"Authorization": "Bearer " + ключ,
                     "Content-Type": "application/json"}, method="POST")
        дан = json.loads(_ури.urlopen(r, timeout=120).read().decode())
        ч = (дан.get("choices") or [{}])[0]
        usage = дан.get("usage") or {}
        return {"текст": (ч.get("message") or {}).get("content") or "",
                "in": int(usage.get("prompt_tokens") or 0),
                "out": int(usage.get("completion_tokens") or 0),
                "cost_провайдера": usage.get("cost")}

    результат = None
    for _ in range(3):                      # ретрай пустого content
        результат = await asyncio.get_event_loop().run_in_executor(None, _запрос)
        if результат.get("текст"):
            break
        await asyncio.sleep(1.5)
    текст = (результат or {}).get("текст") or ""
    if not текст.strip():
        return {"ok": False, "ошибка": "модель вернула пустой ответ"}
    чист = текст.strip()
    if чист.startswith("```"):
        чист = чист.strip("`")
        if чист.startswith("json"):
            чист = чист[4:]
    i, j = чист.find("{"), чист.rfind("}")
    рез = None
    if i >= 0 and j > i:
        try:
            рез = json.loads(чист[i:j + 1])
        except Exception:
            рез = None
    if рез is None:
        return {"ok": False, "ошибка": "JSON не разобран", "сырой": текст[:400]}
    задача = рез.get("task")
    задача = задача.strip()[:250] if isinstance(задача, str) else False
    прайс = (_цены_моделей() or {}).get(модель) or {}
    usd = (результат or {}).get("cost_провайдера")
    if not isinstance(usd, (int, float)) and прайс:
        usd = (результат["in"] / 1e6 * float(прайс.get("in") or 0)
               + результат["out"] / 1e6 * float(прайс.get("out") or 0))
    return {"ok": True, "модель": модель, "task": задача,
            "блокер": рез.get("блокер", ""),
            "рекомендации": рез.get("рекомендации") or [],
            "usage": {"in": (результат or {}).get("in", 0),
                      "out": (результат or {}).get("out", 0),
                      "usd": round(usd, 6) if isinstance(usd, (int, float)) else None}}


def _авто_постановка(текст: str) -> dict:
    """Трекер без ключа (IP-trust), при отказе — /api/tasks портала."""
    try:
        заголовки = {"Content-Type": "application/json"}
        ключ = (_настройки_чтение() or {}).get("key") or ""
        if ключ:
            заголовки["X-Ingest-Key"] = ключ
        зап = json.dumps({"project_ref": "WINTASK", "title": текст,
                          "prio": 2, "source": "mll-log"}).encode("utf-8")
        r = _ури.Request("http://5.144.179.170:8080/api/task_queue.php",
                         data=зап, headers=заголовки, method="POST")
        отв = json.loads(_ури.urlopen(r, timeout=30).read().decode("utf-8"))
        return {"ok": bool(отв.get("ok")), "канал": "трекер",
                "task_id": отв.get("task_id"), "dup": отв.get("dup", False)}
    except Exception as e:
        return {"ok": False, "ошибка": str(e)[:200]}


async def _авто_шаг() -> dict:
    """Один тик: при включённой галочке — анализ, при задаче — постановка."""
    с = _настройки_чтение()
    итог = {"время": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    if not с.get("авто"):
        итог["статус"] = "выключено"
        return итог
    анализ = await _авто_анализ(с.get("модель") or СПИСОК_MLL[0])
    итог["анализ_ok"] = bool(анализ.get("ok"))
    if not анализ.get("ok"):
        итог["статус"] = "анализ: " + str(анализ.get("ошибка"))[:120]
    elif isinstance(анализ.get("task"), str):
        пост = await asyncio.get_event_loop().run_in_executor(
            None, lambda: _авто_постановка(анализ["task"]))
        итог["статус"] = ("задача поставлена (%s id %s)" % (
            пост.get("канал"), пост.get("task_id")) if пост.get("ok")
            and not пост.get("dup") else
            ("дубль — не создавалась" if пост.get("dup")
             else "постановка: " + str(пост.get("ошибка"))[:100]))
        итог["task"] = анализ["task"]
        итог["task_id"] = пост.get("task_id")
        итог["канал"] = пост.get("канал")
        итог["блокер"] = анализ.get("блокер", "")
    else:
        итог["статус"] = "task: false — процесс непрерывен, ставить нечего"
    итог["usage"] = анализ.get("usage")
    итог["модель"] = анализ.get("модель")
    с["авто_последний"] = итог
    _настройки_запись({"авто_последний": итог})
    return итог


REFRESH_INTERVAL_S = 3 * 60


def _шаг_актуализации():
    """Один проход актуализации статусов живых заказов (см. refresh_all.py)."""
    try:
        import refresh_all
        return refresh_all.главная()
    except Exception as exc:
        print(f'Refresh step failed: {type(exc).__name__}', flush=True)
        return None


@app.on_event("startup")
async def _последовательный_цикл():
    """Единый последовательный цикл (search/chat/execute) в daemon-потоке."""
    import fast_feed
    if not fast_feed.legacy_enabled():
        return
    import threading

    def _крутить():
        import cycle
        cycle.main()

    threading.Thread(target=_крутить, daemon=True, name="cycle").start()


@app.on_event("startup")
async def _цикл_актуализации():
    """ПРИОСТАНОВЛЕН (тест поиска): bun-спавны на каждый заказ моргали вкладками.
    Запуск вручную: python refresh_all.py"""
    return  # отключено — вкладки важнее живых цен на этапе теста
    async def _крутить():
        while True:
            await asyncio.sleep(REFRESH_INTERVAL_S)
            await asyncio.to_thread(_шаг_актуализации)
    asyncio.create_task(_крутить())


@app.on_event("startup")
async def _авто_цикл_MML():
    """Фоновый цикл: каждые 15 минут, пока стоит галочка «авто»."""
    import fast_feed
    if not fast_feed.legacy_enabled():
        return
    async def _крутить():
        while True:
            await asyncio.sleep(АВТО_ИНТЕРВАЛ_С)
            try:
                await _авто_шаг()
            except Exception:
                pass
    asyncio.create_task(_крутить())



def _ascii_console_text(text) -> str:
    """Avoid UnicodeEncodeError in Scheduled Task consoles using legacy code pages."""
    return str(text).encode("ascii", "backslashreplace").decode("ascii")


def _mll1_sleep_seconds(result: dict, interval_min: int) -> int:
    """Drain pass1 batches without interval delays; sleep only after an empty queue."""
    try:
        processed=int(result.get("оценено") or 0)
    except (TypeError,ValueError):
        processed=0
    # Было: max(1, interval)*60. Теперь пустая очередь проверяется каждые 10 с —
    # иначе свежая публикация ждёт до минуты только из-за сна цикла.
    return 0 if processed > 0 else min(10, max(1, int(interval_min or 1)) * 60)


@app.on_event("startup")
async def _mll_цикл():
    """MLL-фильтр: пакетная оценка новых заказов по расписанию из настроек."""
    import fast_feed
    if not fast_feed.legacy_enabled():
        return
    import threading

    def _крутить():
        import time as _t
        import mll_filter
        while True:
            try:
                м = mll_filter.настройки()
                r = mll_filter.прогон()
                if r.get("оценено"):
                    print(_ascii_console_text("mll pass1: evaluated %s, junk %s" % (
                        r["оценено"], r["junk"])), flush=True)
                else:
                    _t.sleep(_mll1_sleep_seconds(r, int(м.get("интервал_мин") or 15)))
            except Exception as _e:
                try:
                    mll_filter.лог_запись({"тип": "ошибка_цикла", "error": _ascii_console_text(_e)[:200]})
                except Exception:
                    pass
                _t.sleep(120)

    threading.Thread(target=_крутить, daemon=True, name="mll-filter").start()

@app.on_event("startup")
async def _mll2_цикл():
    """Фоновый проход 2: оценивает white list пакетами до исчерпания,
    затем спит интервал (настройка mll2, по умолчанию 5 мин)."""
    import fast_feed
    if not fast_feed.legacy_enabled():
        return
    import threading, time as _t

    def _крутить():
        while True:
            try:
                r = mll2.прогон()
                if r.get("оценено"):
                    print("mll2: scored %s ready %s cost $%s" % (
                        r["оценено"], r.get("ready"), r.get("cost_usd")))
                    continue  # есть ещё white — не спим, сливаем очередь
            except Exception as e:
                print(_ascii_console_text("mll2 loop error: %s" % e), flush=True)
            _t.sleep(min(10, int(mll2.настройки().get("интервал", 5)) * 60))

    threading.Thread(target=_крутить, daemon=True, name="mll2-pass2").start()

@app.on_event("startup")
def _детали_цикл():
    """Этап 2: полное ТЗ + файлы только для white/ready (после блэклиста).

    Парсер (этап 1) больше не открывает страницы заказов — иначе биржа видит
    десятки переходов в минуту на «отзывы за деньги» и грозит баном.
    """
    import fast_feed
    if not fast_feed.legacy_enabled():
        return
    import threading
    import time as _t
    import enrich_details

    def _крутить():
        _t.sleep(40)  # даём порталу и коннекторам подняться
        while True:
            try:
                r = enrich_details.sweep()
                if r.get("enriched"):
                    print("details: enriched %s, attachments %s" % (
                        r["enriched"], r["attachments"]))
                # Досылка файлов тем заказам, чья карточка ушла раньше деталей.
                rf = enrich_details.sweep_ready_files()
                if rf.get("sent"):
                    print("files: sent %s" % rf["sent"])
            except Exception as e:
                print("details loop error: %s" % str(e)[:180], flush=True)
            _t.sleep(10)  # было 60: детали должны поспеть за publications в 60-секундное окно

    threading.Thread(target=_крутить, daemon=True, name="order-details").start()




@app.get('/mll')
async def mll2_str():
    return HTMLResponse(mll2_page.страница())


@app.get('/reply-test')
async def reply_test_str():
    return HTMLResponse(reply_test_page.страница())


@app.post('/api/reply-test/run')
async def reply_test_run(body: dict = Body(...)):
    model = str(body.get('model') or '').strip()
    prompt = str(body.get('prompt') or '').strip()
    task = str(body.get('task') or '').strip()
    if not task or not prompt:
        return JSONResponse({"ok": False, "error": "Нужны задание и промпт"}, status_code=400)
    try:
        return JSONResponse(mll_reply.generate_reply_with(
            task, model=model, prompt=prompt))
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)[:400]}, status_code=400)


@app.post('/api/reply-test/fix-prompt')
async def reply_test_fix_prompt(body: dict = Body(...)):
    import prompt_fixer
    prompt = str(body.get('prompt') or '').strip()
    notes = str(body.get('notes') or '').strip()
    model = str(body.get('model') or '').strip()
    if not prompt or not notes:
        return JSONResponse({"ok": False, "error": "Нужны промпт и замечания"}, status_code=400)
    try:
        return JSONResponse(prompt_fixer.fix_prompt(prompt, notes, model))
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)[:400]}, status_code=400)


@app.post('/api/mll2/db/reset')
async def db_reset_funnel(body: dict = Body(...)):
    """Полная очистка воронки с JSON-бэкапом. Без доп. проверок."""
    import db_reset
    try:
        result = db_reset.reset_funnel()
        return JSONResponse(result)
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)[:400]}, status_code=500)


@app.get('/api/mll2/score-settings')
async def mll2_get_score_prompt():
    return JSONResponse({"ok": True, "prompt": mll2.score_prompt()})


@app.post('/api/mll2/score-settings')
async def mll2_post_score_prompt(body: dict = Body(...)):
    prompt = str(body.get('prompt') or '').strip()
    if len(prompt) < 30:
        return JSONResponse({"ok": False, "error": "Промпт слишком короткий"}, status_code=400)
    try:
        return JSONResponse(mll2.сохранить_оценку_промпт(prompt))
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)[:300]}, status_code=400)


@app.get('/api/mll2/settings')
async def mll2_get_settings():
    return JSONResponse({"настройки": mll2.настройки()})


@app.post('/api/mll2/settings')
async def mll2_post_settings(body: dict = Body(...)):
    try:
        return JSONResponse({"ok": True, "настройки": mll2.сохранить_настройки(body)})
    except ValueError as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


@app.get('/api/mll2/reply-settings')
async def mll2_get_reply_settings():
    reply = mll_reply.settings()
    return JSONResponse({"ok": True, "prompt": reply["prompt"], "model": reply["model"]})


@app.post('/api/mll2/reply-settings')
async def mll2_post_reply_settings(body: dict = Body(...)):
    try:
        prompt = mll_reply.save_prompt(body.get("prompt"))
        model = mll_reply.save_model(body["model"]) if body.get("model") else mll_reply.settings()["model"]
        return JSONResponse({"ok": True, "prompt": prompt, "model": model})
    except ValueError as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


@app.post('/api/mll2/run')
async def mll2_run():
    try:
        r = await asyncio.to_thread(mll2.прогон)
        return JSONResponse(r)
    except Exception as e:
        log.exception("mll2 run")
        return JSONResponse({"ok": False, "ошибка": str(e)}, status_code=500)


@app.get('/api/mll2/results')
async def mll2_results():
    return JSONResponse({"results": mll2.результаты()})


@app.get('/api/mll2/log')
async def mll2_log():
    return JSONResponse({"log": mll2.читать_лог()})

@app.on_event("startup")
def _tg_бот_цикл():
    """Командный бот (presets/use/orders/order/send) - long polling."""
    import threading
    import tg_bot

    def _крутить():
        try:
            tg_bot.цикл()
        except Exception as _e:
            print("tg bot fatal:", str(_e)[:200])

    threading.Thread(target=_крутить, daemon=True, name="tg-bot").start()


@app.on_event("startup")
def _автотемы_цикл():
    """Фоновое автосоздание топиков — только по флагу JOBLOCK_AUTO_TOPICS.

    По умолчанию ВЫКЛЮЧЕНО (владелец, 18.11): топики создаёт бот по команде,
    пока не появится подтверждение заказов. Флаг оставлен как рубильник.
    """
    import os
    import threading
    import time
    import auto_topic

    if not auto_topic.enabled():
        print("auto-topic: disabled (JOBLOCK_AUTO_TOPICS not set)")
        return

    def _крутить():
        time.sleep(45)
        while True:
            try:
                auto_topic.sweep_ready_orders()
            except Exception as _e:
                print("auto-topic error:", str(_e)[:200])
            time.sleep(300)

    threading.Thread(target=_крутить, daemon=True, name="auto-topic").start()


@app.get('/api/echo-headers')
async def echo_headers(request: Request):
    return JSONResponse({'h': {k.lower(): v for k, v in request.headers.items()}})

@app.get('/api/markets')
def api_markets():
    """Единый интерфейс бирж: активные площадки и одинаковый поток оформления."""
    import marketplace_adapter as ma
    return {
        "active": ma.active_markets(),
        "flow": ma.flow_steps(),
        "markets": [
            {"id": s, "name": ma.marketplace_name(s),
             "project_url": ma.unify({"source": s, "external_id": "0"})["url"],
             "apply_url": ma.unify({"source": s, "external_id": "0"})["apply_url"]}
            for s in ma.active_markets()
        ],
    }


@app.get('/api/orders')
def api_orders():
    """Текущие заказы: registry.db (read-only) + кэш живых статусов Workzilla."""
    import orders_view
    try:
        return JSONResponse(orders_view.собрать())
    except Exception as e:
        return JSONResponse({'error': str(e)[:300], 'orders': [], 'counters': {}, 'count': 0}, 500)


@app.get('/api/orders/{target}/context')
def api_order_context(target: str):
    """Full cached Workzilla brief, fetched on demand for chat assignment."""
    import orders_view
    try:
        return JSONResponse(orders_view.контекст_заказа(target))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        return JSONResponse({'error': str(exc)[:250]}, 500)


@app.get('/api/bot')
def api_bot():
    """Реал-тайм состояние бота: режим, что делает, заказ, вкладки."""
    import orders_view
    try:
        return JSONResponse(orders_view.состояние_бота())
    except Exception as e:
        return JSONResponse({'ошибка': str(e)[:200]}, 500)


@app.get('/api/worker/status')
def api_worker_public_status():
    """Public, read-only and redacted status for the Worker.Skin product portal."""
    try:
        import worker_status
        return JSONResponse(worker_status.public_status(), headers={"Cache-Control": "no-store"})
    except Exception as exc:
        print(f'Worker public status unavailable: {type(exc).__name__}', flush=True)
        return JSONResponse({"error": "public status unavailable"}, status_code=503,
                            headers={"Cache-Control": "no-store"})


@app.post('/api/tabs/cleanup')
def api_tabs_cleanup():
    """Закрыть лишние вкладки Workzilla (оставить только вкладку фокус-заказа)."""
    import tabs_cleanup
    try:
        return JSONResponse(tabs_cleanup.главная())
    except Exception as e:
        return JSONResponse({'ошибка': str(e)[:250]}, 500)


@app.get('/api/orders/{target}/log')
def api_order_log(target: str, fmt: str = 'json'):
    """Лог заказа степ-бай-степ: шаги, события биржи, отправки, файлы.

    fmt=json — структура для страницы; fmt=md — файл для скачивания/LLM.
    """
    import orders_view
    from fastapi.responses import Response
    try:
        д = orders_view.лог_заказа(target)
    except Exception as e:
        return JSONResponse({'error': str(e)[:300]}, 500)
    if fmt == 'md':
        текст = orders_view.лог_в_текст(д)
        return Response(текст, media_type='text/markdown; charset=utf-8', headers={
            'Content-Disposition': f'attachment; filename="log-{target}.md"'})
    return JSONResponse(д)


def парсить_wintask(текст: str) -> dict:
    """Парсит протокол WINTASK: 'TASK|N|текст...' → {'номер': N, 'текст': ...}.

    Текст может содержать '|'; берём всё после второго разделителя.
    ValueError — если протокол не соблюдён (не TASK, не число, пустой текст).
    """
    т = (текст or '').strip()
    части = т.split('|', 2)
    if len(части) < 3 or части[0].strip() != 'TASK':
        raise ValueError('протокол WINTASK: ожидается TASK|N|текст')
    номер = части[1].strip()
    if not номер.isdigit():
        raise ValueError('протокол WINTASK: номер задачи должен быть числом')
    тело = части[2].strip()
    if not тело:
        raise ValueError('протокол WINTASK: пустой текст задачи')
    return {'номер': номер, 'текст': тело}


@app.post('/api/wintask')
async def wintask_ingest(req: Request):
    """Единая точка входа WINTASK-сообщений: TASK|N|текст → задача tasks.

    Писатель состояния — только портал: сообщение из чата превращается в
    задачу проекта WINTASK, дальнейшие стадии ведёт портал.
    """
    b = await req.json()
    сырой = str(b.get('текст') or '')
    try:
        п = парсить_wintask(сырой)
    except ValueError as exc:
        return JSONResponse({'ok': False, 'error': str(exc)}, status_code=400)
    note = 'WINTASK|%s|источник: чат WINTASK' % п['номер']
    if b.get('источник'):
        note += ' (%s)' % b['источник']
    c = db()
    with c.cursor() as cur:
        cur.execute(
            "INSERT INTO tasks (title,status,progress,cat,priority,note) "
            "VALUES (%s,'todo',0,%s,2,%s)",
            (п['текст'], 'wintask', note))
        tid = cur.lastrowid
    c.close()
    return JSONResponse({'ok': True, 'id': tid, 'номер': п['номер']})


@app.get('/api/tasks')
def tasks(status: str = '', agent: str = ''):
    sql = "SELECT * FROM tasks WHERE 1=1"
    args = []
    if status:
        sql += " AND status=%s"; args.append(status)
    if agent:
        sql += " AND agent_code=%s"; args.append(agent)
    sql += " ORDER BY priority, id DESC"
    c = db()
    with c.cursor() as cur:
        cur.execute(sql, args)
        rows = cur.fetchall()
    c.close()
    return JSONResponse({'ok': True, 'count': len(rows), 'tasks': clean(rows)})


@app.post('/api/tasks')
async def create(req: Request):
    b = await req.json()
    title = (b.get('title') or '').strip()
    if not title:
        return JSONResponse({'ok': False, 'error': 'title обязателен'}, 400)
    c = db()
    with c.cursor() as cur:
        cur.execute(
            "INSERT INTO tasks (title,status,progress,cat,agent_code,agent_slug,order_number,priority,note) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (title, b.get('status','todo'), int(b.get('progress',0)),
             b.get('cat',''), b.get('agent_code',''), b.get('agent_slug',''),
             b.get('order_number',''), int(b.get('priority',3)), b.get('note','')))
        tid = cur.lastrowid
    c.close()
    return JSONResponse({'ok': True, 'id': tid})


@app.patch('/api/tasks/{tid}')
async def update(tid: int, req: Request):
    b = await req.json()
    allowed = {'status','progress','cat','agent_code','agent_slug','order_number','priority','note','title'}
    sets, args = [], []
    for k, v in b.items():
        if k not in allowed:
            continue
        sets.append(f"{k}=%s")
        args.append(int(v) if k in ('progress','priority') else v)
    if not sets:
        return JSONResponse({'ok': False, 'error': 'нет полей'}, 400)
    args.append(tid)
    c = db()
    with c.cursor() as cur:
        cur.execute(f"UPDATE tasks SET {','.join(sets)} WHERE id=%s", args)
        n = cur.rowcount
    c.close()
    return JSONResponse({'ok': True, 'changed': n})


@app.delete('/api/tasks/{tid}')
def delete(tid: int):
    c = db()
    with c.cursor() as cur:
        cur.execute("DELETE FROM tasks WHERE id=%s", (tid,))
        n = cur.rowcount
    c.close()
    return JSONResponse({'ok': True, 'changed': n})


@app.post('/api/ingest')
async def ingest_card(req: Request):
    """Приём карточки с биржи: подбор агента + создание заказа."""
    import ingest as ING
    b = await req.json()
    card = {
        'source': b.get('source', 'manual'),
        'external_id': b.get('external_id') or b.get('id') or '',
        'title': b.get('title', ''),
        'description': b.get('description', ''),
        'price': b.get('price'),
        'client': b.get('client', ''),
        'url': b.get('url') or b.get('project_url') or '',
        'attachments': b.get('attachments') or [],
        'currency': b.get('currency') or 'RUB',
        'slug': b.get('agent') or b.get('slug', ''),  # можно явно задать агента
    }
    for key in ('category','budget_text','deadline','experience','timezone','posted',
                'visibility','replies','views','tags','skills','location','requirements','customer_profile'):
        if key in b:
            card[key]=b[key]
    if b.get('customer_activity') in {'reviewing_prices'}:
        card['customer_activity'] = b['customer_activity']
    r = ING.ingest(card)
    if isinstance(r, dict) and r.get("new"):
        import feed_quality
        ok, reason = feed_quality.оценка(card)
        if not ok:
            try:
                c = db()
                with c.cursor() as cur:
                    cur.execute(
                        "UPDATE market_projects SET status='black', status_note=%s "
                        "WHERE source=%s AND external_id=%s",
                        ("quality: " + reason, card["source"], card["external_id"]))
                c.commit()
                c.close()
            except Exception:
                pass
            return JSONResponse({"ok": True, "new": True, "published": False, "quality": reason})
        try:
            import tg_notify
            tg_notify.послать_сырую_карточку(card)
        except Exception as exc:
            print("ingest: raw tg publish failed:", type(exc).__name__)
    return JSONResponse(r)


@app.get('/api/stats')
def stats():
    c = db()
    with c.cursor() as cur:
        cur.execute("SELECT status, COUNT(*) n FROM tasks GROUP BY status")
        rows = {r['status']: r['n'] for r in cur.fetchall()}
    c.close()
    return JSONResponse({'ok': True, 'stats': rows})


@app.get('/api/agents')
def agents():
    """Агенты с уровнем стабильности — для панели прогресса."""
    import stability as S, decimal
    c = db()
    with c.cursor() as cur:
        cur.execute("""SELECT code,slug,cat,status,price,run_count,orders_ok,orders_fail,
                              orders_need,stability FROM agents ORDER BY cat,id""")
        rows = cur.fetchall()
    c.close()
    out = []
    for r in rows:
        d = dict(r)
        for k, v in list(d.items()):
            if isinstance(v, (datetime.datetime, datetime.date)):
                d[k] = v.isoformat(timespec='seconds')
            elif isinstance(v, decimal.Decimal):
                d[k] = float(v)
        d['level'] = S.level(d['code'])
        out.append(d)
    return JSONResponse({'ok': True, 'count': len(out), 'agents': out})


DASH = """<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>JobLock · Портал</title><style>
:root{--bg:#0B0E13;--p:#141922;--p2:#1A2029;--l:#252D39;--ink:#E9EDF2;--dim:#98A3B3;
--acc:#3DDC97;--hot:#FF6B4A;--warn:#FFB020;--blu:#4A9DFF}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui}
header{position:sticky;top:0;background:var(--p);border-bottom:1px solid var(--l);padding:14px 20px}
h1{font-size:17px;margin:0}
.wrap{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.pill{background:var(--p2);border:1px solid var(--l);color:var(--dim);border-radius:99px;padding:5px 12px;font-size:13px}
form.nf{display:flex;gap:8px;align-items:center}
input{padding:9px 12px;border-radius:9px;border:1px solid var(--l);background:var(--p2);color:var(--ink);font:inherit;min-width:320px}
select{padding:9px;border-radius:9px;border:1px solid var(--l);background:var(--p2);color:var(--ink)}
button{border:0;border-radius:9px;background:var(--acc);color:#04220F;font-weight:700;padding:9px 16px;cursor:pointer}
.board{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:16px;padding:18px}
.col{background:var(--p);border:1px solid var(--l);border-radius:12px;display:flex;flex-direction:column}
.col h2{font-size:13px;text-transform:uppercase;color:var(--dim);margin:0;padding:9px 12px;
background:var(--p2);border-radius:12px 12px 0 0;display:flex;justify-content:space-between;align-items:center}
.col h2 .n{background:#0000;color:var(--acc);font-weight:800}
.card{background:var(--p2);border:1px solid var(--l);border-radius:10px;margin:7px;padding:10px 11px;position:relative}
.card .t{font-size:13.5px;font-weight:600;line-height:1.25}
.card .m{display:flex;gap:6px;margin-top:7px;font-size:11.5px;color:var(--dim)}
.bar{height:6px;border-radius:3px;background:#2A3240;overflow:hidden;margin-top:8px}
.bar i{display:block;height:100%;width:0;background:var(--acc)}
.card.doing{border-color:var(--blu)}
.card.done{opacity:.75;border-color:var(--acc)}
.card.failed{border-color:var(--hot)}
.card.blocked{border-color:var(--warn)}
.card .ph{border:0;border-radius:7px;background:var(--l);color:var(--dim);padding:7px 11px;font-size:11.5px}
.tag{background:var(--l);color:var(--dim);border-radius:99px;padding:1px 8px;font-size:10.5px}
.cat{color:var(--blu)}
.ag{margin:22px 0 6px;padding:0 20px}
.ag h3{font-size:14px;text-transform:uppercase;color:var(--dim);margin:4px 0 10px}
.agrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:10px}
.acard{background:var(--p2);border:1px solid var(--l);border-radius:10px;padding:9px 11px}
.acard .an{font-size:12.5px;font-weight:600}
.acard .al{font-size:10.5px;color:var(--dim);margin-left:6px}
.acard .ascore{height:6px;border-radius:3px;background:#2A3240;margin-top:7px}
.acard .ascore i{display:block;height:100%;width:0;background:var(--acc)}
.acard .am{font-size:10.5px;color:var(--dim);margin-top:3px}
.lv-probe{color:var(--warn)}.lv-learning{color:var(--hot)}.lv-stable{color:var(--acc)}
@media(max-width:900px){.board{grid-template-columns:1fr}}
</style></head><body>
<header><div class="wrap">
  <h1>JobLock · Портал</h1>
  <span class="pill" id="clock"></span>
  <span class="pill" id="tot">задач: —</span>
  <form class="nf" id="nf">
    <input id="nt" placeholder="Новая задача… (Enter)" autocomplete="off">
    <select id="ns"><option value="todo">todo</option><option value="doing">doing</option>
      <option value="done">done</option><option value="blocked">blocked</option></select>
    <button type="submit">＋</button>
  </form>
</div></header>
<div class="board" id="board"></div>
<div class="ag" id="agents"></div>
<script>
const COLS=[["todo","задачи"],["doing","в работе"],["blocked","ждёт"],["done","готово"],["failed","сбой"]];
const ST=Object.fromEntries(COLS.map(c=>[c[0],c[1]]));
async function j(u,o){const r=await fetch(u,{headers:{'Content-Type':'application/json'},
  ...(o?{method:o.m,body:JSON.stringify(o.b)}:{})});return r.json()}
function card(t){const p=t.progress||0;return `<div class="card ${t.status}">
 <div class="t">${esc(t.title)}</div>
 ${t.agent_slug?`<div class="m"><span class="cat">${esc(t.agent_slug)}</span>${t.order_number?`<span>#${esc(t.order_number)}</span>`:''}</div>`:''}
 ${t.note?`<div class="m">${esc(t.note)}</div>`:''}
 <div class="bar"><i style="width:${p}%"></i></div>
 <div class="m">${p}%</div>
 <select class="ph" onchange="setStat(${t.id},this.value)">
   ${Object.entries(ST).map(([k,v])=>`<option value="${k}" ${t.status===k?'selected':''}>${v}</option>`).join('')}
 </select>
 <button style="background:var(--l);color:var(--dim)" onclick="del(${t.id})">✕</button>
</div>`}
function esc(s){return (s||'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))}
async function del(id){await j('/portal/api/tasks/'+id,{m:'DELETE',b:{}});load()}
async function setStat(id,st){await j('/portal/api/tasks/'+id,{m:'PATCH',b:{status:st}});load()}
async function load(){
 const d=await j('/portal/api/tasks');
 const ag=await j('/portal/api/agents');
 document.getElementById('tot').textContent='задач: '+(d.count||0);
 const by=COLS.map(([k])=>[k,d.tasks.filter(t=>t.status===k)]);
 document.getElementById('board').innerHTML=by.map(([k,list])=>`<div class="col">
   <h2>${ST[k]} <span class="n">${list.length}</span></h2>
   ${list.map(card).join('')}</div>`).join('');
 document.getElementById('agents').innerHTML='<h3>Агенты · стабильность</h3><div class="agrid">'+(ag.agents||[]).map(a=>`
  <div class="acard">
   <span class="an">${esc(a.slug)}</span>
   <span class="al lv-${a.level}">${a.level} · ${Math.round((a.stability||0)*100)}%</span>
   <div class="ascore"><i style="width:${Math.round((a.stability||0)*100)}%"></i></div>
   <div class="am">rc=${a.run_count} ✓${a.orders_ok} ✗${a.orders_fail} ?${a.orders_need}</div>
  </div>`).join('')+'</div>';
}
document.getElementById('nf').onsubmit=e=>{e.preventDefault();
  const t=document.getElementById('nt').value.trim();
  if(t){j('/portal/api/tasks',{title:t,status:document.getElementById('ns').value}).then(load)}
  document.getElementById('nt').value='';return false};
setInterval(()=>{document.getElementById('clock').textContent=new Date().toLocaleString('ru-RU')},1000);
load();setInterval(load,5000);
</script></body></html>"""

# Контур откликов (/api/win/bids и соседние). Подключаем в самом конце: модулю
# нужны готовые db() и now(), а по декораторам маршруты завелись бы раньше.
try:
    import bids
    bids.install(app, db, now)
    print("bids: /api/win/bids, /api/win/bid-sent, /api/win/bid-failed, /api/win/bids/state")
except Exception as _bids_error:
    bids = None
    print(f"bids: не подключён — {_bids_error}")

# Приём карточек нужен bids._parser_guard, поэтому подключаем после него.
try:
    import market_ingest
    market_ingest.install_ingest(app, db, now, bids._parser_guard)
    print("market_ingest: /api/parser/projects, /api/parser/stats")
except Exception as _mi_error:
    print(f"market_ingest: не подключён — {_mi_error}")

# Воронка для глазами, а не для программы.
try:
    import dashboard
    dashboard.install(app, db, now)
    print("dashboard: /dashboard")
except Exception as _dash_error:
    print(f"dashboard: не подключён — {_dash_error}")

# Страница лога сборщиков: /collector
try:
    import collector_page
    collector_page.install(app)

    # Песочница убрана: её заменил раздел «Профили» (/profiles).
    # import sandbox_page
    # sandbox_page.install(app)

    import settings_page
    settings_page.install(app)
    print("collector_page: /collector, /api/collector-log")
except Exception as _cp_error:
    print(f"collector_page: не подключён — {_cp_error}")

# Прокси к Jobsy API (шаблоны, заказы, исполнение) — фронтенд портала ходит
# через :8701, чтобы не было CORS к :8000.
import httpx

JOBSY_BASE = "http://127.0.0.1:8000"


def _jobsy_path(path: str) -> str:
    return path if path.startswith("/") else "/" + path


def jobsy_proxy_url(full_path: str, query: str = "") -> str:
    url = JOBSY_BASE + _jobsy_path(full_path)
    return url + ("?" + query if query else "")


@app.api_route("/jobsy/{full_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
async def jobsy_proxy(full_path: str, request: Request):
    """Проксирует все запросы /jobsy/* на jobsy бэкенд :8000."""
    url = jobsy_proxy_url(full_path, request.url.query)
    body = await request.body() if request.method in ("POST", "PUT", "PATCH") else None
    headers = {k: v for k, v in request.headers.items() if k.lower() not in ("host", "content-length")}
    async with httpx.AsyncClient(timeout=30) as client:
        try:
            resp = await client.request(request.method, url, content=body, headers=headers)
        except httpx.RequestError as exc:
            return JSONResponse({"ok": False, "error": "jobsy недоступен: %s" % str(exc)[:200]}, status_code=502)
    return JSONResponse(content=resp.json() if resp.headers.get("content-type", "").startswith("application/json") else resp.text,
                          status_code=resp.status_code)

# Страница откликов: история попыток откликнуться (время, статус, что случилось).
try:
    import bids_page
    bids_page.install(app, db, now)
    print("bids_page: /bids")
except Exception as _bp_error:
    print(f"bids_page: не подключён — {_bp_error}")

# Единая машина статусов: все заказы всех бирж, сведённые к одному канону.
try:
    import orders_page
    orders_page.install(app, db, now)
    print("orders_page: /orders")
except Exception as _op_error:
    print(f"orders_page: не подключён — {_op_error}")

# Профили-шаблоны: MD / скиллы / агенты / портфолио / заказы / итерации.
try:
    import profiles_page
    profiles_page.install(app, db, now)
except Exception as _pp_error:
    print(f"profiles_page: не подключён — {_pp_error}")

# Реестр агентов-исполнителей: биржа, фильтры, нагрузка.
try:
    import agents_page
    agents_page.install(app, db, now)
    print("agents_page: /agents")
except Exception as _ap_error:
    print(f"agents_page: не подключён — {_ap_error}")


if __name__ == '__main__':
    os.makedirs('C:/var/lib/joblock/works', exist_ok=True)
    uvicorn.run(app, host='0.0.0.0', port=PORT, log_level='info')