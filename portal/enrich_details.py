"""Этап 2: детали заказа (полное ТЗ + вложения) только для прошедших блэклист.

Владелец (18.11): «детали заказа перенесём во 2-й этап, после первичного
блэк-листа, потому что 90% там "отзывы" по ключам — уберём спамность на
бирже, иначе нас забанят».

Зачем: парсер открывал страницу КАЖДОГО заказа, чтобы забрать полное ТЗ и
файлы. 90% карточек — «отзывы за деньги», страница им не нужна, а биржа
видит десятки переходов в минуту и считает это спамом.

Портрет:
  1) `parser.ts` (этап 1) — только лента: id, заголовок, цена, короткое
     описание. Никаких переходов на страницу заказа.
  2) `mll_filter.py` (этап 1.5) — вердикт junk → `black`.
  3) `enrich_details.py` (этап 2) — берёт ТОЛЬКО `white`/`ready`, открывает
     страницу и доливает полное ТЗ + файлы.

Идемпотентно: повторный вызов не тронет уже обогащённые записи и не откроет
страницу дважды (кэш в `analysis_json.details`).
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
BROWSER_AUTOMATION = Path(r"C:\Users\Administrator\browser-automation")
#: Сколько заказов обогащать за один проход (щадим биржу).
BATCH = int(os.environ.get("DETAIL_BATCH") or 5)
#: Сколько деталей уже обогащено за прогон — счётчик для лога.
MARKER = "details"


def _connect():
    import pymysql
    import copy
    from app import DB
    cfg = copy.copy(DB)
    cfg.setdefault("cursorclass", pymysql.cursors.DictCursor)
    return pymysql.connect(**cfg, autocommit=True)


def already_enriched(analysis_json: Any) -> bool:
    """Запись уже обогащена деталями И файлы реально сохранены?

    17.11: раньше хватало любой отметки `details`, и заказ с недоступными
    файлами (пустой `path`) считался готовым — владелец видел «файлы»,
    которых нет, а повторная попытка уже не запускалась.
    """
    try:
        data = json.loads(analysis_json or "{}")
    except Exception:
        return False
    details = data.get("details") if isinstance(data, dict) else None
    if not isinstance(details, dict):
        return False
    if details.get("closed"):
        return True
    if not (details.get("full_description") or "").strip():
        return False
    attachments = details.get("attachments")
    if not isinstance(attachments, list):
        return False
    # Файлы, которые обещаны, но не сохранены — повод попробовать снова.
    for item in attachments:
        if isinstance(item, dict) and not (item.get("path") or "").strip():
            return False
    return True


def pending_orders(limit: int = BATCH) -> list[dict]:
    """Готовые заказы без деталей: белые/ready, ещё не обогащённые.

    `black`/`dublicate` сюда не попадают — именно это убирает спам переходов.
    """
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT id, source, external_id, title, description, price, "
            "project_url, raw_json, analysis_json "
            "FROM market_projects "
            "WHERE status IN ('white','ready') "
            "AND external_id REGEXP '^[0-9]{4,}$' "
            "ORDER BY id DESC LIMIT %s", (int(limit) * 4,))
        rows = list(cur.fetchall())
    finally:
        conn.close()
    out = []
    for row in rows:
        if already_enriched(row.get("analysis_json")):
            continue
        out.append(dict(row))
        if len(out) >= int(limit):
            break
    return out


def mark_details(order_id: int, *, full_description: str, attachments: list[dict],
                 url: str, closed: bool = False) -> None:
    """Запоминает, что детали сняты: повторный проход страницу не откроет.

    Если файл обещан, но не сохранён (`path` пуст), запись НЕ фиксируется —
    иначе бот рапортует «файлы есть», а на диске их нет, и повторная попытка
    уже никогда не случится.
    """
    if not closed and not (full_description or "").strip():
        return
    if not closed and any(isinstance(a, dict) and not (a.get("path") or "").strip()
                          for a in attachments):
        return
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT analysis_json FROM market_projects WHERE id=%s", (order_id,))
        row = cur.fetchone()
        if not row:
            return
        try:
            data = json.loads(row.get("analysis_json") or "{}")
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        data["details"] = {
            "fetched_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
            "url": url,
            "full_description": (full_description or "")[:6000],
            "attachments": attachments[:12],
            "closed": bool(closed),
        }
        cur.execute("UPDATE market_projects SET analysis_json=%s WHERE id=%s",
                    (json.dumps(data, ensure_ascii=False), order_id))
    finally:
        conn.close()


def enrich(order: dict) -> dict:
    """Снимает детали одного заказа через коннектор биржи.

    Коннектор живёт в browser-automation; дергаем его как отдельный процесс,
    чтобы не тащить playwright в портал.
    """
    url = str(order.get("project_url") or "")
    source = str(order.get("source") or "")
    external = str(order.get("external_id") or "")
    if not url or not source or not external:
        return {"ok": False, "error": "нет url/source/external_id"}

    env = dict(os.environ)
    result = subprocess.run(
        ["bun", "wz-detail.ts", source, external, url],
        cwd=str(BROWSER_AUTOMATION), capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=180, env=env)
    if result.returncode != 0:
        return {"ok": False, "error": (result.stderr or result.stdout or "")[:200]}
    try:
        data = json.loads((result.stdout or "{}").strip().splitlines()[-1])
    except Exception:
        return {"ok": False, "error": "коннектор вернул не JSON"}
    if not data.get("ok"):
        return {"ok": False, "error": data.get("error") or "коннектор не снял детали"}
    closed = bool(data.get("closed"))
    mark_details(order["id"],
                 full_description=data.get("full_description") or "",
                 attachments=data.get("attachments") or [],
                 url=url, closed=closed)
    return {"ok": True, "id": order["id"], "external_id": external,
            "closed": closed,
            "attachments": len(data.get("attachments") or []),
            "description_len": len(data.get("full_description") or "")}


def sweep(limit: int = BATCH) -> dict:
    """Проход этапа 2: детали только для прошедших блэклист.

    После обогащения сразу доставляем файлы в Telegram: карточка к этому
    моменту обычно уже в чате, и без отдельной досылки файл не дошёл бы.
    """
    orders = pending_orders(limit)
    done = 0
    failed = 0
    files = 0
    for order in orders:
        try:
            result = enrich(order)
        except Exception as exc:
            result = {"ok": False, "error": str(exc)[:120]}
        if result.get("ok"):
            done += 1
            files += int(result.get("attachments") or 0)
            _доставить_файлы_после_обогащения(order)
        else:
            failed += 1
    return {"ok": True, "scanned": len(orders), "enriched": done,
            "failed": failed, "attachments": files}


def _доставить_файлы_после_обогащения(order: dict) -> None:
    """Отправляет файлы обогащённого заказа в чат (идемпотентно).

    Ошибки не должны ломать этап 2: детали уже сохранены, а файлы можно
    дослать следующим проходом — для этого есть отметка `files_sent_at`.
    """
    try:
        import tg_notify
        conn = _connect()
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT id, source, external_id, title, price, project_url, "
                "raw_json, analysis_json FROM market_projects WHERE id=%s",
                (int(order["id"]),))
            row = cur.fetchone()
        finally:
            conn.close()
        if not row:
            return
        tg_notify.ensure_files_column()
        result = tg_notify.доставить_файлы(dict(row))
        if result.get("sent"):
            print("files sent: %s -> %s" % (row.get("external_id"), result["sent"]))
    except Exception as exc:
        print("files delivery error:", str(exc)[:160])


def sweep_ready_files() -> dict:
    """Досылка файлов по УЖЕ готовым заказам, где файлы не отправлены.

    Нужно для заказов, чья карточка ушла раньше, чем этап 2 нашёл файлы.
    """
    import tg_notify
    conn = _connect()
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT id, source, external_id, title, price, project_url, "
            "raw_json, analysis_json FROM market_projects "
            "WHERE status IN ('white','ready') "
            "AND files_sent_at IS NULL "
            "AND JSON_LENGTH(JSON_EXTRACT(analysis_json,'$.details.attachments')) > 0 "
            "ORDER BY id LIMIT %s", (int(BATCH) * 2,))
        rows = list(cur.fetchall())
    finally:
        conn.close()
    sent = 0
    failed = 0
    for row in rows:
        try:
            tg_notify.ensure_files_column()
            result = tg_notify.доставить_файлы(dict(row))
            sent += int(result.get("sent") or 0)
            failed += int(result.get("failed") or 0)
        except Exception:
            failed += 1
    return {"ok": True, "scanned": len(rows), "sent": sent, "failed": failed}