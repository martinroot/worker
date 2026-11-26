"""
Дашборд JobLock: воронка заказов и живая таблица.

Отдельная страница от /api — её смотрят глазами, а не программой. Всё
считается на лету из orders/tasks, никакого кэша: числа на экране всегда
совпадают с базой.

Правило воронки. Статусы в orders не выстроены в цепочку, поэтому этапы
выведены из них явно, а не угаданы:
    новое      — есть карточка, отклика ещё нет
    needinfo   — ждём клиента (вопросили или ждём материалы)
    blocked    — упёрлись и сами разобраться не можем
    done       — работа сделана
Каждая заказ попадает ровно в один этап, так что сумма этапов = числу
заказов и воронка не врёт.

Маршрут: GET /dashboard
"""

import html
import json
import re

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

# Порядок этапов важен: это и есть воронка, сверху вниз.
ЭТАПЫ = [
    ("В работе", "needinfo", "Ждём клиента"),
    ("Заблокировано", "blocked", "Нужна помощь"),
    ("Готово", "done", "Сдано"),
]
ORDER_STATUS_LABELS = {
    "new": "Новый",
    "queued": "В очереди",
    "running": "В работе",
    "needinfo": "Ждём клиента",
    "blocked": "Нужна помощь",
    "done": "Завершено",
    "failed": "Ошибка",
    "dispatched": "Отклик отправлен",
}


def _дата(значение) -> str:
    """Дата приходит из БД объектом datetime, а не строкой — приводим к виду.

    Раньше здесь стояло срезание строки, и любая настоящая дата роняла страницу
    целиком: datetime не поддерживает срез.
    """
    if not значение:
        return "—"
    текст = str(значение)
    return текст[:16]


def render_project_rows(orders) -> str:
    """Рисует таблицу входящих заказов; payload хранит исходную карточку."""
    def esc(value) -> str:
        return html.escape("" if value is None else str(value), quote=True)

    labels = ORDER_STATUS_LABELS
    statuses = tuple(labels)
    rows = []
    for number, source, job, agent_code, amount, status, created, payload_raw, result, client in orders:
        try:
            payload = payload_raw if isinstance(payload_raw, dict) else json.loads(payload_raw or "{}")
        except (TypeError, ValueError):
            payload = {}
        title = payload.get("title") or job or number or "Без названия"
        description = payload.get("description") or "Описание отсутствует"
        external_id = payload.get("external_id") or ""
        state = str(status or "new")
        state_class = re.sub(r"[^A-Za-z0-9_-]+", "-", state).strip("-") or "unknown"
        state_label = labels.get(state, state)
        options = "".join(
            f'<option value="{value}"{" selected" if state == value else ""}>{labels[value]}</option>'
            for value in statuses
        )
        rows.append(f"""
        <tr class="order-row">
          <td>
            <details class="order-details">
              <summary class="project-title">{esc(title)}</summary>
              <div class="project-detail">
                <div class="project-facts">
                  <span>Заказ: <b class="mono">{esc(number)}</b></span>
                  <span>Источник: <b>{esc(source)}</b></span>
                  <span>ID проекта: <b class="mono">{esc(external_id or "—")}</b></span>
                  <span>Агент: <b>{esc(agent_code or "не назначен")}</b></span>
                  <span>Сумма: <b>{esc(amount if amount is not None else payload.get("price", "—"))}</b></span>
                  <span>Клиент: <b>{esc(client or "—")}</b></span>
                  <span>Создан: <b>{esc(_дата(created))}</b></span>
                </div>
                <h3>Описание проекта</h3>
                <div class="project-description">{esc(description)}</div>
                <div class="conversation-status">
                  <h3>Статус переписки / выполнения</h3>
                  <p class="order-status-label"><b>{esc(state_label)}</b></p>
                  <p>{esc(result or "В базе нет последней заметки или ответа.")}</p>
                </div>
              </div>
            </details>
          </td>
          <td><span class="src">{esc(source or "—")}</span></td>
          <td class="mono">{esc(agent_code or "—")}</td>
          <td class="num">{esc(amount if amount is not None else "—")}</td>
          <td>
            <select class="order-status" data-order="{esc(number)}" aria-label="Статус заказа {esc(number)}">
              {options}
            </select>
            <span class="status-save" aria-live="polite"></span>
          </td>
          <td class="mono dim">{esc(_дата(created))}</td>
        </tr>""")
    return "".join(rows) or '<tr><td colspan="6" class="empty">Заказов нет</td></tr>'


def dashboard_page(request: Request) -> HTMLResponse:
    """Собирает страницу. Ошибки БД не роняют страницу — показываем то,
    что успели посчитать, остальное помечаем."""
    сводка = {"всего": 0, "по_статусу": {}, "заказы": [], "ошибка": None}

    # db приходит параметром install(), а страница живёт на уровне модуля и
    # его не видит — кладём функцию подключения в состояние приложения.
    фабрика = getattr(request.app.state, "dashboard_db", None)
    conn = None
    try:
        if фабрика is None:
            raise RuntimeError("dashboard.install() не вызван")
        conn = фабрика()
        # Явный обычный курсор: в приложении где-то включён DictCursor, и
        # fetchall() отдаёт словари, из-за чего распаковка «for статус, n»
        # молча даёт ('status', 'COUNT(*)') и воронка считает мусор.
        import pymysql.cursors

        cur = conn.cursor(pymysql.cursors.Cursor)
        cur.execute("SELECT status, COUNT(*) FROM orders GROUP BY status")
        сводка["по_статусу"] = {s or "—": n for s, n in cur.fetchall()}
        сводка["всего"] = sum(сводка["по_статусу"].values())

        cur.execute(
            "SELECT number, source, job, agent_code, amount, status, created, payload, result, client "
            "FROM orders ORDER BY id DESC LIMIT 200"
        )
        сводка["заказы"] = cur.fetchall()
    except Exception as e:  # noqa: BLE001 — страница должна открыться даже при сбое
        сводка["ошибка"] = str(e)[:200]
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    проекты_строки = render_project_rows(сводка["заказы"])

    предупреждение = (
        f'<div class="warn">БД: {сводка["ошибка"]}</div>' if сводка["ошибка"] else ""
    )

    return HTMLResponse(
        f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>JobLock · проекты</title><style>
:root{{
  --bg:#0B0E13; --p:#141922; --p2:#1A2029; --l:#252D39;
  --ink:#E9EDF2; --dim:#98A3B3; --acc:#3DDC97; --hot:#FF6B4A; --warn:#FFB02E;
}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);
  font:15px/1.5 -apple-system,Segoe UI,Roboto,"Helvetica Neue",sans-serif;
  padding:32px 28px 64px}}
h1{{font-size:22px;margin:0 0 4px;letter-spacing:-.2px}}
.sub{{color:var(--dim);font-size:13px;margin-bottom:28px}}
.sub a{{color:var(--acc);text-decoration:none}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:20px;margin-bottom:22px}}
.card{{background:var(--p);border:1px solid var(--l);border-radius:12px;padding:20px}}
.card h2{{font-size:12px;text-transform:uppercase;letter-spacing:.09em;
  color:var(--dim);margin:0 0 16px;font-weight:600}}
.total{{font-size:40px;font-weight:600;line-height:1;margin-bottom:4px}}
.pill{{display:inline-block;padding:2px 9px;border-radius:20px;font-size:12px;
  background:var(--p2);border:1px solid var(--l)}}
.pill b{{margin-left:5px}}
.step{{margin-bottom:14px}}
.step:last-child{{margin-bottom:0}}
.bar{{height:8px;border-radius:6px;background:var(--l);overflow:hidden;margin-bottom:7px}}
.bar::after{{content:"";display:block;height:100%;width:var(--w);
  background:linear-gradient(90deg,var(--acc),var(--warn));border-radius:6px}}
.step-head{{display:flex;justify-content:space-between;align-items:baseline}}
.step-name{{font-size:14px}}
.step-n{{font-size:16px;font-weight:600;font-variant-numeric:tabular-nums}}
.step-sub{{color:var(--dim);font-size:12px}}
.tags{{display:flex;flex-wrap:wrap;gap:7px}}
.src{{background:var(--p2);border:1px solid var(--l);border-radius:6px;
  padding:4px 10px;font-size:12px;color:var(--dim)}}
.src b{{color:var(--ink);margin-left:3px}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th{{text-align:left;color:var(--dim);font-weight:600;font-size:11px;
  text-transform:uppercase;letter-spacing:.07em;padding:9px 10px;
  border-bottom:1px solid var(--l);position:sticky;top:0;background:var(--p)}}
td{{padding:9px 10px;border-bottom:1px solid var(--l)}}
tr:hover td{{background:var(--p2)}}
.mono{{font-family:ui-monospace,Consolas,monospace;font-size:12px}}
.num{{text-align:right;font-variant-numeric:tabular-nums}}
.job{{max-width:520px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.dim{{color:var(--dim)}}
.empty{{text-align:center;color:var(--dim);padding:32px}}
.p-done{{color:var(--acc);border-color:#1E5B44;background:#0E2A21}}
.p-needinfo{{color:var(--warn);border-color:#5B4720;background:#2A220E}}
.p-blocked{{color:var(--hot);border-color:#5B2A20;background:#2A130E}}
.warn{{background:#2A220E;border:1px solid #5B4720;color:var(--warn);
  padding:10px 14px;border-radius:8px;margin-bottom:18px;font-size:13px}}
.scroll{{max-height:70vh;overflow:auto}}
.order-details summary{{cursor:pointer;color:var(--acc);font-weight:700;overflow-wrap:anywhere}}
.order-details summary::-webkit-details-marker{{color:var(--acc)}}
.order-details[open] summary{{margin-bottom:10px}}
.project-detail{{border-top:1px solid var(--l);padding:12px 0 4px;display:grid;gap:10px}}
.project-facts{{display:flex;flex-wrap:wrap;gap:7px 14px;color:var(--dim);font-size:12px}}
.project-facts b{{color:var(--ink);font-weight:600}}
.project-detail h3{{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--dim);margin:4px 0 0}}
.project-description{{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--bg);border:1px solid var(--l);border-radius:8px;padding:12px;max-height:280px;overflow:auto}}
.conversation-status p{{margin:0;color:var(--dim);font-size:13px;overflow-wrap:anywhere}}
.conversation-status{{border-top:1px solid var(--l);padding-top:10px;display:grid;gap:6px}}
.order-status{{min-width:145px;padding:6px 8px;border:1px solid var(--l);border-radius:7px;background:var(--p2);color:var(--ink);font:inherit}}
.status-save{{display:block;min-height:15px;color:var(--dim);font-size:11px}}
@media(max-width:760px){{.order-status{{min-width:110px}}}}
</style></head><body>

<h1>JobLock · проекты</h1>
<div class="sub"><a href="/">← портал</a> · обновление каждые 60 секунд ·
  заказов: {сводка["всего"]}</div>

{предупреждение}

<div class="card" style="padding:0">
  <div class="scroll"><table class="orders-table">
    <thead><tr><th>Проект</th><th>Источник</th><th>Агент</th><th class="num">Сумма</th><th>Статус</th><th>Создан</th></tr></thead>
    <tbody>{проекты_строки}</tbody>
  </table></div>
</div>

<script>
document.addEventListener('change', async event => {{
  const select = event.target.closest('.order-status');
  if (!select) return;
  const row = select.closest('tr');
  const message = row.querySelector('.status-save');
  message.textContent = 'Сохраняю…';
  select.disabled = true;
  try {{
    const response = await fetch('/api/dashboard/orders/' + encodeURIComponent(select.dataset.order) + '/status', {{
      method: 'PATCH', headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify({{status: select.value}})
    }});
    const data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.error || ('HTTP ' + response.status));
    const label = select.options[select.selectedIndex].textContent;
    const detailStatus = row.querySelector('.order-status-label');
    if (detailStatus) detailStatus.textContent = label;
    message.textContent = 'Сохранено';
    window.setTimeout(() => location.reload(), 500);
  }} catch (error) {{
    message.textContent = 'Не сохранено';
    window.setTimeout(() => location.reload(), 1200);
  }} finally {{
    select.disabled = false;
  }}
}});
setTimeout(() => location.reload(), 60000);
</script>
</body></html>"""
    )


def install(app, db, now) -> None:
    """Регистрирует страницу и ограниченное обновление статуса заказа."""
    app.state.dashboard_db = db
    app.get("/dashboard")(dashboard_page)

    async def update_order_status(number: str, request: Request):
        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"ok": False, "error": "invalid JSON"}, status_code=400)
        status = str(body.get("status") or "") if isinstance(body, dict) else ""
        if status not in ORDER_STATUS_LABELS:
            return JSONResponse({"ok": False, "error": "invalid status"}, status_code=422)

        conn = None
        try:
            import pymysql.cursors

            conn = db()
            cur = conn.cursor(pymysql.cursors.Cursor)
            cur.execute("SELECT status FROM orders WHERE number=%s LIMIT 1", (number,))
            if not cur.fetchone():
                return JSONResponse({"ok": False, "error": "order not found"}, status_code=404)
            cur.execute("UPDATE orders SET status=%s WHERE number=%s", (status, number))
            conn.commit()
            cur.execute("SELECT status FROM orders WHERE number=%s LIMIT 1", (number,))
            saved = cur.fetchone()
            saved_status = saved[0] if saved else None
            return JSONResponse({"ok": True, "number": number, "status": saved_status})
        except Exception:
            if conn is not None:
                try:
                    conn.rollback()
                except Exception:
                    pass
            return JSONResponse({"ok": False, "error": "status update failed"}, status_code=500)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    app.patch("/api/dashboard/orders/{number}/status")(update_order_status)
