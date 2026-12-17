"""
Приём карточек биржи в market_projects — локальный эквивалент Fabra
POST /api/parser/projects для песочницы.

Зачем он нужен. Парсер с PARSER_SINK=fabra сливает карточки в Fabra, а
контур откликов живёт здесь. Чтобы прогнать весь цикл на песочнице (лента ->
очередь -> отклик -> сдача), карточка должна попасть в market_projects.

Формат тот же, что у Fabra: source + external_id идемпотентны, статус
новой карточки — new, вердикт в analysis_json, чтобы очередь в режиме live
её отдала. Повторная загрузка того же ID обновляет цену и описание, но не
создаёт вторую строку.
"""
from __future__ import annotations
import json
from fastapi import Request
from fastapi.responses import JSONResponse

import tg_notify


def install_ingest(app, db, now, parser_guard) -> None:
    """Вешает приём карточек на приложение портала."""

    async def market_ingest(req: Request):
        err = parser_guard(req)
        if err:
            return err
        try:
            body = await req.json()
        except Exception:
            return JSONResponse({"ok": False, "error": "плохой JSON"}, status_code=400)

        # Принимаем и одиночную карточку, и конверт {"projects": [...]}.
        карточки = body.get("projects") if isinstance(body, dict) and "projects" in body else [body]
        if not isinstance(карточки, list):
            return JSONResponse({"ok": False, "error": "projects должен быть списком"}, status_code=400)
        if not карточки:
            return {"ok": True, "count": 0, "projects": []}
        if len(карточки) > 100:
            return JSONResponse({"ok": False, "error": "не больше 100 за раз"}, status_code=400)

        принято: list[dict] = []
        новые: list[dict] = []
        try:
            c = db()
            with c.cursor() as cur:
                for k in карточки:
                    if not isinstance(k, dict):
                        continue
                    source = str(k.get("source") or "").strip()[:64]
                    external = str(k.get("external_id") or k.get("id") or "").strip()[:191]
                    if not source or not external:
                        continue
                    attachments=k.get("attachments") or k.get("attach") or []
                    previous = None
                    is_new = False
                    try:
                        cur.execute("SELECT raw_json FROM market_projects WHERE source=%s AND external_id=%s LIMIT 1",(source,external))
                        previous=cur.fetchone()
                        is_new = previous is None
                        if not attachments and previous:
                            previous_raw=json.loads(previous.get("raw_json") or "{}") if isinstance(previous.get("raw_json"),str) else (previous.get("raw_json") or {})
                            attachments=previous_raw.get("attachments") or []
                    except Exception:
                        pass
                    raw_card=dict(k);raw_card["attachments"]=attachments
                    description=str(k.get("description") or "")
                    if attachments and "📎" not in description:
                        description=(description+"\\n\\nВложения:\\n"+"\\n".join(
                            "📎 %s — %s" % (a.get("name") or "файл",a.get("url") or "") for a in attachments)).strip()
                    вердикт = k.get("analysis") or {"verdict": "yes", "summary": "песочница"}
                    cur.execute(
                        "INSERT INTO market_projects "
                        "(source, external_id, title, description, project_url, client, price, "
                        " currency, source_status, status, status_note, raw_json, "
                        " analysis_json, parser_updated_at) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'new','',%s,%s,NOW()) "
                        "ON DUPLICATE KEY UPDATE "
                        "  title=VALUES(title), description=VALUES(description), project_url=VALUES(project_url), "
                        "  client=VALUES(client), currency=VALUES(currency), price=VALUES(price), "
                        "  source_status=VALUES(source_status), raw_json=VALUES(raw_json), "
                        "  analysis_json=VALUES(analysis_json), parser_updated_at=NOW()",
                        (
                            source, external,
                            str(k.get("title") or "")[:500],
                            description[:6000],
                            str(k.get("url") or k.get("project_url") or "")[:700],
                            str(k.get("client") or "")[:191],
                            float(k.get("price") or 0),
                            str(k.get("currency") or "RUB")[:12],
                            str(k.get("source_status") or "open")[:64],
                            json.dumps(raw_card, ensure_ascii=False),
                            json.dumps(вердикт, ensure_ascii=False),
                        ),
                    )
                    принято.append({"ok": True, "source": source, "external_id": external})
                    if is_new:
                        новые.append(dict(raw_card, source=source, external_id=external))
            c.commit()
            c.close()
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)[:200]}, status_code=500)

        for card in новые:
            try:
                tg_notify.послать_сырую_карточку(card)
            except Exception as exc:
                print("market_ingest: raw tg publish failed:", type(exc).__name__)

        return {"ok": True, "count": len(принято), "projects": принято, "now": now()}

    app.post("/api/parser/projects")(market_ingest)

    # Сводка: сколько карточек в ленте и по сколько откликов.
    async def market_stats(req: Request):
        err = parser_guard(req)
        if err:
            return err
        try:
            c = db()
            with c.cursor() as cur:
                cur.execute("SELECT source, status, COUNT(*) n FROM market_projects GROUP BY source, status")
                сводка: dict[str, dict[str, int]] = {}
                for r in cur.fetchall():
                    сводка.setdefault(r["source"], {})[r["status"]] = r["n"]
                cur.execute("SELECT source, state, COUNT(*) n FROM fabra_bids GROUP BY source, state")
                отклики: dict[str, dict[str, int]] = {}
                for r in cur.fetchall():
                    отклики.setdefault(r["source"], {})[r["state"]] = r["n"]
            c.close()
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)[:200]}, status_code=500)
        return {"ok": True, "projects": сводка, "bids": отклики}

    app.get("/api/parser/stats")(market_stats)
