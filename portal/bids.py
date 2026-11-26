"""
Контур откликов: локальная копия эндпоинтов Fabra.

Вырезано из /var/www/fabra/srv/portal/app.py (строки 6500-6720) и перенесено
в локальный портал JobLock, чтобы гонять полный цикл без обращения к Fabra:
очередь -> гейты -> заполнение формы -> отчёт о факте отправки.

Токен: заголовок x-fabra-parser-token.

Правило жёсткое: сервер не подтверждает отправку сам. Он записывает то, что
исполнитель реально увидел на странице. Иначе получится ровно то, что было
с доставкой — запись «доставлено» при нуле отправленных файлов.

Режим отклика: off — не откликаемся вовсе, test — проходим всю цепочку, но
форму не отправляем, live — настоящие отклики. Отлаживать контур нужно в
test: видно каждый шаг, заказчики не видят ничего, репутация аккаунта не
тратится на эксперимент.
"""
from __future__ import annotations
import os
import json as _json
import datetime
from fastapi import Request
from fastapi.responses import JSONResponse

BID_MODE = (os.environ.get("FABRA_BID_MODE") or "test").strip().lower()
if BID_MODE not in ("off", "test", "live"):
    BID_MODE = "test"


def effective_mode() -> str:
    """Действующий глобальный предохранитель, прочитанный в рантайме.

    17.11: владелец выставил Live у Workzilla в UI, а BID_MODE остался
    `test`, потому что брался из env один раз при импорте. Настройка портала
    теперь главнее env, поэтому переключение работает без рестарта.
    """
    try:
        import response_settings
        return response_settings.global_mode()
    except Exception:
        return BID_MODE


def current_mode() -> str:
    """Алиас для вызывающих: то же значение, что показывается в UI."""
    return effective_mode()

# app/db/now передаёт app.py при импорте: bids.py сам ничего не знает про портал,
# иначе получился бы циклический импорт.
app = None
db = None
now = None


def install(application, db_fn, now_fn) -> None:
    """Вешает эндпоинты на приложение портала.

    Маршруты регистрируются здесь, а не декораторами: bids.py импортируется
    из app.py в самом конце, когда приложение уже собрано. Декоратор на
    уровне модуля выполнился бы до того, как мы получили app.
    """
    global app, db, now
    app, db, now = application, db_fn, now_fn
    application.get("/api/win/bids")(win_bids)
    application.post("/api/win/bid-sent")(win_bid_sent)
    application.post("/api/win/bid-failed")(win_bid_failed)
    application.get("/api/win/bids/state")(win_bids_state)
    _bid_init()


def _токен() -> str:
    """Токен парсера: сначала окружение, иначе .env рядом с этим файлом.

    Раньше токен приходил только из окружения, и портал, поднятый вручную,
    отдавал 500 «FABRA_PARSER_TOKEN не настроен». Файл .env лежит рядом
    с кодом, поэтому читаем его сами — токен не должен зависеть от того,
    кто и как запускает процесс.
    """
    т = (os.environ.get("FABRA_PARSER_TOKEN") or "").strip()
    if т:
        return т
    путь = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    try:
        with open(путь, encoding="utf-8", errors="ignore") as f:
            for строка in f:
                строка = строка.strip()
                if строка.startswith("FABRA_PARSER_TOKEN"):
                    return строка.split("=", 1)[1].strip().strip("\"'")
    except OSError:
        pass
    return ""


def _parser_guard(req: Request):
    """Токен обязателен: контур откликов пишет в БД и двигает статусы.

    Проверка здесь своя, не Fabra-шная: локальный портал доверяет только
    x-fabra-parser-token, и пустой токен не считается совпадением.
    """
    ожидаемый = _токен()
    пришло = str(req.headers.get("x-fabra-parser-token") or "").strip()
    if not ожидаемый:
        return JSONResponse({"ok": False, "error": "FABRA_PARSER_TOKEN не настроен"}, status_code=500)
    if пришло != ожидаемый:
        return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)
    return None


def now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _bid_init() -> None:
    """Таблица очереди откликов. Идемпотентно: CREATE IF NOT EXISTS."""
    try:
        c = db()
        with c.cursor() as cur:
            cur.execute(
                "CREATE TABLE IF NOT EXISTS fabra_bids ("
                " id BIGINT AUTO_INCREMENT PRIMARY KEY,"
                " project_id BIGINT, source VARCHAR(32), external_id VARCHAR(64),"
                " order_number VARCHAR(64), price DECIMAL(14,2),"
                " title VARCHAR(300), state VARCHAR(24),"
                " reply TEXT, note VARCHAR(600),"
                " created_at DATETIME DEFAULT CURRENT_TIMESTAMP,"
                " sent_at DATETIME NULL, decided_at DATETIME NULL,"
                " updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,"
                " UNIQUE KEY uq_bid (source, external_id),"
                " INDEX ix_state (state))"
                " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
                " COLLATE=utf8mb4_0900_ai_ci"
            )
        c.commit()
        c.close()
    except Exception:
        pass


def _project_url(source: str, external_id: str) -> str:
    """Ссылка на задание. Для песочницы — её собственный маршрут."""
    if source == "profi_ru":
        task_id = str(external_id).removeprefix("PR-")
        return f"https://profi.ru/backoffice/n.php?o={task_id}" if task_id.isdigit() else ""
    if source == "freelance_ru":
        task_id = str(external_id).removeprefix("FR-")
        return f"https://freelance.ru/task/view/{task_id}"
    if source == "workzilla":
        return f"https://client.work-zilla.com/freelancer/{external_id}"
    if source == "kwork":
        return f"https://kwork.ru/projects/{external_id}"
    if source == "insolvo":
        return f"https://client.insolvo.com/freelancer/{external_id}"
    if source == "sandbox":
        return f"http://127.0.0.1:8788/order/{external_id}"
    return f"https://kwork.ru/projects/{external_id}"


async def win_bids(req: Request, limit: int = 5, min_price: int = 500):
    """Очередь откликов: что откликнуться."""
    err = _parser_guard(req)
    if err:
        return err
    _bid_init()
    lim = max(1, min(int(limit or 5), 30))
    floor = float(min_price or 0)

    rows = []
    try:
        c = db()
        with c.cursor() as cur:
            # Берём проекты, прошедшие отбор, и не откликавшиеся ещё.
            # В test снимаем требование вердикта: иначе очередь пуста, пока
            # модель-агент не проставила analysis_json.
            cur.execute(
                "SELECT p.id, p.source, p.external_id, p.price, p.title,"
                "       p.analysis_json AS aj "
                "  FROM market_projects p "
                " WHERE p.status IN ('awaiting_customer','received','new') "
                "   AND p.external_id IS NOT NULL AND p.external_id<>'' "
                "   AND p.price >= %s "
                "   AND (LOCATE(%s, p.analysis_json) > 0"
                "        OR %s = 'test') "
                "   AND NOT EXISTS ("
                "     SELECT 1 FROM fabra_bids b"
                "      WHERE b.source=p.source AND b.external_id=p.external_id)"
                " ORDER BY p.price DESC LIMIT %s",
                (floor, '"verdict": "yes"', BID_MODE, lim),
            )
            rows = cur.fetchall()
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)[:200]}, status_code=500)

    out = []
    for r in rows:
        try:
            aj = _json.loads(r.get("aj") or "{}")
            summary = str(aj.get("summary") or "")[:400]
        except Exception:
            summary = ""
        out.append(
            {
                "project_id": r["id"],
                "source": r["source"],
                "external_id": r["external_id"],
                "price": float(r["price"] or 0),
                "title": str(r["title"] or "")[:300],
                "summary": summary,
                "url": _project_url(r["source"], r["external_id"]),
            }
        )
    return {"ok": True, "count": len(out), "bids": out, "mode": BID_MODE, "now": now()}


async def win_bid_sent(req: Request):
    """Исполнитель доложил: отклик отправлен. Только по факту."""
    err = _parser_guard(req)
    if err:
        return err
    _bid_init()
    b = await req.json()
    src = str(b.get("source") or "")[:32]
    ext = str(b.get("external_id") or "")[:64]
    pid = b.get("project_id")
    reply = str(b.get("reply") or "")[:2000]
    if not src or not ext:
        return JSONResponse({"ok": False, "error": "source и external_id обязательны"}, status_code=400)
    note = str(b.get("note") or "")[:600]
    if BID_MODE == "test":
        # Проверочный режим: цепочка пройдена, наружу ничего не ушло.
        note = "[test] " + note

    try:
        c = db()
        with c.cursor() as cur:
            cur.execute(
                "INSERT INTO fabra_bids "
                "(project_id,source,external_id,price,title,state,reply,note,sent_at,updated_at) "
                "VALUES (%s,%s,%s,%s,%s,'sent',%s,%s,NOW(),NOW()) "
                "ON DUPLICATE KEY UPDATE state='sent',reply=VALUES(reply),"
                " note=VALUES(note),sent_at=NOW(),updated_at=NOW()",
                (pid, src, ext, float(b.get("price") or 0), str(b.get("title") or "")[:300], reply, note),
            )
            cur.execute(
                "UPDATE market_projects SET status='dispatched',"
                " status_note=%s, parser_updated_at=NOW() "
                " WHERE id=%s AND status IN ('awaiting_customer','received','new')",
                ("отклик отправлен на биржу, ждём решения заказчика", pid),
            )
        c.commit()
        c.close()
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)[:200]}, status_code=500)

    return {"ok": True, "state": "sent"}


async def win_bid_failed(req: Request):
    """Отклик не отправился. Это тоже результат, и он полезен."""
    err = _parser_guard(req)
    if err:
        return err
    _bid_init()
    b = await req.json()
    src = str(b.get("source") or "")[:32]
    ext = str(b.get("external_id") or "")[:64]
    pid = b.get("project_id")
    why = str(b.get("reason") or b.get("error") or "")[:400]
    if not src or not ext:
        return JSONResponse({"ok": False, "error": "source и external_id обязательны"}, status_code=400)
    try:
        c = db()
        with c.cursor() as cur:
            cur.execute(
                "INSERT INTO fabra_bids "
                "(project_id,source,external_id,price,title,state,note,updated_at) "
                "VALUES (%s,%s,%s,%s,%s,'failed',%s,NOW()) "
                "ON DUPLICATE KEY UPDATE state='failed',note=VALUES(note),updated_at=NOW()",
                (pid, src, ext, float(b.get("price") or 0), str(b.get("title") or "")[:300], why),
            )
        c.commit()
        c.close()
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)[:200]}, status_code=500)
    return {"ok": True, "state": "failed", "reason": why}


async def win_bids_state(req: Request):
    """Сводка по откликам: сколько ждут, сколько приняли."""
    err = _parser_guard(req)
    if err:
        return err
    _bid_init()
    by: dict[str, int] = {}
    recent: list = []
    try:
        c = db()
        with c.cursor() as cur:
            cur.execute("SELECT state, COUNT(*) n FROM fabra_bids GROUP BY state")
            for r in cur.fetchall():
                by[str(r["state"])] = int(r["n"])
            cur.execute(
                "SELECT source, external_id, state, sent_at, decided_at, note"
                " FROM fabra_bids ORDER BY id DESC LIMIT 20"
            )
            recent = cur.fetchall()
    except Exception:
        recent = []
    return {"ok": True, "by_state": by, "recent": recent, "mode": BID_MODE, "now": now()}

