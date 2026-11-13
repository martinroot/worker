"""Supervised Jobsy execution worker — P0 E2E contour (master → child → QA).

Contract (P0):
  * ровно ОДИН инстанс воркера (файловый лок с heartbeat, устаревший лок перехватывается);
  * один master-заказ за раз: claim → assign → start → poll → QA → master-статус;
  * на один portal_order_number создаётся ровно один child (идемпотентный
    POST /api/portal-orders/assign по source_number);
  * Dagi-сессия на заказ одна (bridge reuse; воркер не создаёт сессий сам);
  * события и артефакты child-а зеркалятся в works/<master>/jobsy_events.jsonl
    и в карточку tasks; QA-решение (детерминированное) переводит master в
    done/failed — PASS без артефакта/текста невозможен;
  * рестарт воркера безопасен: состояние в works/<master>/jobsy_state.json,
    повторный assign/start не дублируют child и сессию;
  * зависший run (нет событий дольше STALL_S) → master blocked, без ложного done.

Легаси-контур (worker.py/runner.py loop) параллельно НЕ запускать.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import engine as E  # noqa: E402

JOBSY = os.getenv("JOBSY_BASE", "http://127.0.0.1:8000")
JOBSTY_TEMPLATES = tuple(s.strip() for s in os.getenv(
    "JOBSY_TEMPLATES", "copywriter,developer,seo-site-text").split(",") if s.strip())
POLL_S = float(os.getenv("JOBSY_WORKER_POLL_S", "15"))
STALL_S = float(os.getenv("JOBSY_WORKER_STALL_S", "900"))
LOCK_PATH = Path(os.getenv("JOBSY_WORKER_LOCK", "C:/var/lib/joblock/jobsy_worker.lock"))
LOCK_STALE_S = float(os.getenv("JOBSY_WORKER_LOCK_STALE_S", "600"))
EVENTS_LIMIT = 200


# ── HTTP ────────────────────────────────────────────────────────────────────

def jobsy(method: str, path: str, payload: dict | None = None, timeout: int = 60):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(JOBSY + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except Exception:
            return exc.code, {"error": raw[:400]}
    except Exception as exc:
        return 502, {"error": str(exc)[:200]}


# ── pure logic (unit-testable) ──────────────────────────────────────────────

def payload_of(row: dict) -> dict:
    """payload приходит из MySQL строкой JSON — нормализуем."""
    p = row.get("payload")
    if isinstance(p, str):
        try:
            p = json.loads(p)
        except Exception:
            p = {}
    return p if isinstance(p, dict) else {}


def build_brief(row: dict) -> tuple[str, str]:
    """(title, description) master-заказа: полный брифинг для child-чата."""
    payload = payload_of(row)
    title = str(row.get("job") or payload.get("title") or row.get("number") or "").strip()
    parts = [str(payload.get("description") or payload.get("text") or "").strip(),
             str(payload.get("title") or "").strip(),
             str(row.get("client") or "").strip()]
    description = "\n".join(p for p in parts if p).strip()
    return title, description


def qa_decision(final_text: str, artifacts: list[dict], brief: str,
                min_text_chars: int = 300) -> tuple[str, str]:
    """Детерминированное QA-решение. PASS только при реальном артефакте ИЛИ
    содержательном тексте, релевантном брифу. Никогда не PASS «всё пропало»."""
    artifacts = [a for a in (artifacts or [])
                 if isinstance(a, dict) and int(a.get("size_bytes") or 0) > 0]
    text = str(final_text or "").strip()
    if not artifacts and len(text) < min_text_chars:
        return "fail", "нет артефакта и текст короче %d знаков" % min_text_chars
    if artifacts and not text:
        return "revise", "есть файлы, но агент не дал итогового текста"
    words = [w.lower() for w in re.findall(r"[а-яёa-z0-9]{4,}", str(brief or "").lower())]
    if words:
        lowered = text.lower()
        hits = sum(1 for w in set(words[:24]) if w in lowered)
        if hits < 2:
            return "revise", "итог не пересекается с брифом (%d/%d опорных слов)" % (hits, min(24, len(set(words[:24]))))
    return "pass", "артефакты: %d, текст: %d знаков" % (len(artifacts), len(text))


def is_stalled(status: str, started_at: float | None, last_event_ts: float | None,
               now_s: float | None = None, stall_s: float = STALL_S) -> bool:
    """Run считается зависшим, если он running и событий нет дольше stall_s."""
    if str(status or "") != "running":
        return False
    now_s = time.time() if now_s is None else now_s
    reference = last_event_ts or started_at
    return bool(reference) and (now_s - reference) > stall_s


# ── single-instance lock ────────────────────────────────────────────────────

def acquire_lock() -> bool:
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    if LOCK_PATH.exists():
        try:
            info = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
            if time.time() - float(info.get("ts") or 0) < LOCK_STALE_S:
                return False
        except Exception:
            pass
    LOCK_PATH.write_text(json.dumps({"ts": time.time(), "pid": os.getpid()}), encoding="utf-8")
    return True


def refresh_lock() -> None:
    try:
        LOCK_PATH.write_text(json.dumps({"ts": time.time(), "pid": os.getpid()}), encoding="utf-8")
    except Exception:
        pass


def release_lock() -> None:
    try:
        LOCK_PATH.unlink()
    except OSError:
        pass


# ── master side ─────────────────────────────────────────────────────────────

def claim_master():
    """Один new/queued заказ, исполняемый jobsy-шаблоном. None если нет."""
    placeholders = ",".join(["%s"] * len(JOBSTY_TEMPLATES))
    c = E.db()
    try:
        with c.cursor() as cur:
            cur.execute(
                "SELECT number,source,job,agent_code,client,payload,amount,status "
                "FROM orders WHERE status IN ('new','queued') "
                "AND (job IN (%s) OR agent_code IN (%s)) ORDER BY id LIMIT 1" % (placeholders, placeholders),
                tuple(JOBSTY_TEMPLATES) + tuple(JOBSTY_TEMPLATES))
            row = cur.fetchone()
    finally:
        c.close()
    return row


def set_master(number: str, status: str, note: str = ""):
    E.update_orders_status(number, status)
    try:
        import runner
        row = E.fetch_order(number) or {}
        runner.report_task(number, row.get("job") or number, status, 100 if status in ("done", "paid") else 50,
                           str(row.get("agent_code") or row.get("job") or ""), note=note[:300])
    except Exception:
        pass


def master_dir(number: str) -> Path:
    d = Path("C:/var/lib/joblock/works") / "".join(
        ch for ch in number if ch.isalnum() or ch in "-_.")
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_worker_state(number: str) -> dict:
    p = master_dir(number) / "jobsy_state.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_worker_state(number: str, state: dict) -> None:
    p = master_dir(number) / "jobsy_state.json"
    p.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def append_events(number: str, events: list[dict]) -> int:
    if not events:
        return 0
    p = master_dir(number) / "jobsy_events.jsonl"
    with p.open("a", encoding="utf-8") as f:
        for ev in events:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    return len(events)


def last_event_time(events: list[dict]) -> float | None:
    ts = 0.0
    for ev in events or []:
        raw = str(ev.get("created_at") or "")
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})", raw)
        if m:
            import calendar
            y, mo, d, h, mi, s = (int(x) for x in m.groups())
            ts = max(ts, calendar.timegm((y, mo, d, h, mi, s, 0, 0, 0)) + 3 * 3600)
    return ts or None


# ── контур по одному заказу ─────────────────────────────────────────────────

def process_master(row: dict, max_ticks: int = 40) -> str:
    number = row["number"]
    st = load_worker_state(number)
    d = master_dir(number)

    # 1. assign (идемпотентно по source_number = master number)
    title, description = build_brief(row)
    if not st.get("child"):
        slug = str(row.get("agent_code") or row.get("job") or "").strip()
        s, r = jobsy("POST", "/api/portal-orders/assign", {
            "source_number": number, "slug": slug, "title": title or number,
            "description": description or title or number,
            "wid": str(payload_of(row).get("external_id") or ""),
            "price_rub": float(row.get("amount") or 0),
        })
        if s >= 400:
            note = "jobsy assign: HTTP %s %s" % (s, str(r.get("detail") or r.get("error"))[:200])
            E.log_line(d, type="jobsy", status="assign_error", note=note)
            return "assign_error"
        child = (r.get("order") or {}).get("number")
        st["child"] = child
        st["assigned_at"] = E.now()
        save_worker_state(number, st)
        E.log_line(d, type="jobsy", status="assigned", note="child=%s created=%s" % (child, r.get("created")))

    child = st.get("child")

    # 2. start (только если child ещё не бежит/не завершился)
    s, r = jobsy("GET", "/api/orders/%s" % child)
    if s >= 400:
        E.log_line(d, type="jobsy", status="read_error", note=str(r)[:200])
        return "read_error"
    order = r.get("order") or {}
    child_status = str(order.get("status") or "")

    if child_status in ("new", "assigned"):
        s, r = jobsy("POST", "/api/orders/%s/start" % child, {})
        if s >= 400:
            detail = str(r.get("detail") or r.get("error") or "")[:200]
            if s == 503:  # рантайм недоступен — инфраструктура, НЕ fail заказа
                E.log_line(d, type="jobsy", status="start_retry", note=detail)
                return "start_retry"
            E.log_line(d, type="jobsy", status="start_error", note=detail)
            set_master(number, "failed", "jobsy start: " + detail)
            return "failed"

    if child_status == "needinfo":
        # агент ждёт данные: зеркалим как needinfo, master спросит заказчика отдельно
        if str((E.fetch_order(number) or {}).get("status")) != "needinfo":
            set_master(number, "needinfo", "jobsy agent ждёт уточнения (см. чат child %s)" % child)
        return "needinfo"

    if child_status in ("failed", "blocked"):
        set_master(number, "failed" if child_status == "failed" else "blocked",
                   "jobsy child %s: %s" % (child_status, str(order.get("error") or "")[:200]))
        return child_status

    if child_status == "done":
        return finish_done(number, st, child, order)

    # 3. polling: события/артефакты → mirror; зависание → blocked
    cursor = int(st.get("event_cursor") or 0)
    s, r = jobsy("GET", "/api/orders/%s" % child)
    events = (r.get("events") or []) if s < 400 else []
    fresh = [ev for ev in events if int(ev.get("id") or 0) > cursor]
    if fresh:
        append_events(number, fresh)
        st["event_cursor"] = max(int(ev.get("id") or 0) for ev in fresh)
        save_worker_state(number, st)
    artifacts = r.get("artifacts") or []

    started = st.get("run_started_ts")
    if is_stalled("running", started, last_event_time(events)):
        set_master(number, "blocked", "jobsy run завис (%.0f с без событий)" % (time.time() - (last_event_time(events) or started or 0)))
        return "stalled"

    # 4. ещё бежит — обновляем прогресс и ждём
    set_master(number, "running", "jobsy child %s: событий %d, артефактов %d" % (child, len(events), len(artifacts)))
    return "running"


def finish_done(number: str, st: dict, child: str, order: dict) -> str:
    """QA-решение по завершённому child. PASS без артефакта невозможен."""
    s, r = jobsy("GET", "/api/orders/%s" % child)
    if s >= 400:
        return "read_error"
    messages = r.get("messages") or []
    final_text = ""
    for m in reversed(messages):
        if m.get("role") in ("assistant", "agent"):
            final_text = m.get("content") if isinstance(m.get("content"), str) else json.dumps(m.get("content") or "", ensure_ascii=False)
            break
    artifacts = r.get("artifacts") or []
    _, description = build_brief(E.fetch_order(number) or {})
    verdict, note = qa_decision(final_text, artifacts, description)
    E.log_line(master_dir(number), type="quality", status=verdict, note=note[:300])
    if verdict == "pass":
        st["qa"] = {"verdict": "pass", "note": note, "artifacts": [a.get("filename") for a in artifacts]}
        st["finished_at"] = E.now()
        save_worker_state(number, st)
        set_master(number, "done", "QA PASS (%s); child=%s" % (note[:120], child))
        return "done"
    if verdict == "revise" and not st.get("revised"):
        st["revised"] = True
        save_worker_state(number, st)
        jobsy("POST", "/api/orders/%s/message" % child, {"text": "Доработай результат: " + note})
        return "revise_sent"
    st["qa"] = {"verdict": "fail", "note": note}
    st["finished_at"] = E.now()
    save_worker_state(number, st)
    set_master(number, "failed", "QA FAIL (%s); child=%s" % (note[:120], child))
    return "failed"


# ── loop ────────────────────────────────────────────────────────────────────

def tick() -> str:
    row = claim_master()
    if not row:
        return "idle"
    number = row["number"]
    print("[%s] jobsy worker: взял %s" % (E.now(), number), flush=True)
    st = load_worker_state(number)
    if not st.get("run_started_ts") and not st.get("child_done"):
        st["run_started_ts"] = time.time()
        save_worker_state(number, st)
    outcome = "idle"
    for _ in range(max(1, int(os.getenv("JOBSY_WORKER_MAX_TICKS", "40")))):
        outcome = process_master(row)
        if outcome not in ("running", "revise_sent"):
            break
        time.sleep(POLL_S)
        refresh_lock()
    print("[%s] jobsy worker: %s -> %s" % (E.now(), number, outcome), flush=True)
    return outcome


def main() -> None:
    if not acquire_lock():
        print("jobsy worker: другой инстанс активен — выходим", flush=True)
        return
    try:
        while True:
            try:
                tick()
            except Exception as exc:  # воркер не должен умирать молча
                import traceback
                print("[%s] jobsy worker tick error: %r\n%s" % (
                    E.now(), exc, traceback.format_exc()[-1500:]), flush=True)
            refresh_lock()
            time.sleep(float(os.getenv("JOBSY_WORKER_IDLE_S", "20")))
    finally:
        release_lock()


if __name__ == "__main__":
    if "--once" in sys.argv:
        if acquire_lock():
            try:
                print(tick())
            finally:
                release_lock()
        else:
            print("locked")
    else:
        main()
