# -*- coding: utf-8 -*-
"""Учёт вкладок видимого Chrome через CDP HTTP (без playwright/bun).

Роль вкладки — параметр tab=<роль> в её URL. Разрешено держать:
  monitor=1  (вкладка мониторинга ленты)
  scraper-tab=1 (постоянная вкладка-скрейпер)
  вкладки самих бирж (work-zilla/kwork/insolvo/fl.ru/fabra) — работа Мартина.
Всё остальное лишнее — закрывается.
"""
from __future__ import annotations

import json
import re
import urllib.request
from urllib.parse import urlsplit

CDP = "http://127.0.0.1:9222"

РАЗРЕШЁННЫЕ_РОЛИ = ("tab=monitor", "tab=scraper", "scraper-tab=1", "monitor=1")
РАЗРЕШЁННЫЕ_ДОМЕНЫ = ("work-zilla.com", "kwork.ru", "insolvo.com", "fl.ru", "freelance.ru", "profi.ru", "fabra.live")


def вкладки() -> list[dict]:
    with urllib.request.urlopen(CDP + "/json/list", timeout=10) as r:
        return [p for p in json.loads(r.read().decode("utf-8")) if p.get("type") == "page"]


def закрыть(id_: str) -> bool:
    try:
        urllib.request.urlopen(f"{CDP}/json/close/{id_}", timeout=10)
        return True
    except Exception:
        return False


def _локальная_лента(url: str) -> bool:
    """Корневая лента портала — рабочий экран владельца, не мусорная вкладка."""
    p = urlsplit(url or "")
    return ((p.hostname or "") in {"127.0.0.1", "localhost"}
            and str(p.port or "") in {"8701", "8080"}
            and (p.path or "/") in {"/", "/orders"})


def разбор() -> dict:
    """{оставить: [...url], лишние: [...]} по текущим вкладкам."""
    оставить, лишние = [], []
    for p in вкладки():
        url = p.get("url") or ""
        if any(r in url for r in РАЗРЕШЁННЫЕ_РОЛИ) or any(d in url for d in РАЗРЕШЁННЫЕ_ДОМЕНЫ) \
           or _локальная_лента(url) \
           or url in ("about:blank", "chrome://newtab/", "chrome://new-tab-page/"):
            оставить.append(url)
        else:
            лишние.append({"id": p.get("id"), "url": url[:120]})
    return {"оставить": оставить, "лишние": лишние}


def _marketplace_feed_key(url: str) -> str | None:
    """Stable key for a feed tab; detail/order pages are never folded into it."""
    parsed = urlsplit(url or "")
    host = (parsed.hostname or "").lower()
    path = parsed.path.rstrip("/") or "/"
    if host == "client.work-zilla.com" and re.fullmatch(r"/freelancer", path):
        return "workzilla"
    if host == "kwork.ru" and path == "/projects":
        return "kwork"
    if host in {"fl.ru", "www.fl.ru"} and path == "/projects":
        return "fl"
    if host == "freelance.ru" and path == "/task":
        return "freelance_ru"
    if host == "profi.ru" and path == "/backoffice/n.php":
        query = dict(part.split("=", 1) if "=" in part else (part, "")
                     for part in parsed.query.split("&") if part)
        if "o" not in query:
            return "profi_ru"
    if host == "client.insolvo.com" and path == "/freelancer":
        return "insolvo"
    return None


def убрать_лишние() -> list[str]:
    """Закрыть неучтённые вкладки и оставить одну свежую копию каждой ленты."""
    закрытые = []
    для_лиш = разбор()["лишние"]
    # дубли ролей: две одинаковые роли — вторая лишняя
    seen_roles: set[str] = set()
    role_dupes = []
    for p in вкладки():
        url = p.get("url") or ""
        роль = "monitor" if "monitor=1" in url else ("scraper" if "scraper-tab=1" in url else "")
        if роль:
            if роль in seen_roles:
                role_dupes.append({"id": p.get("id"), "url": url[:120]})
            else:
                seen_roles.add(роль)
    feed_dupes = []
    seen_feeds: set[str] = set()
    # CDP list order is creation order here; scan newest→oldest and retain the
    # newest persistent feed tab. Order-detail URLs are not feed keys.
    for p in reversed(вкладки()):
        url = p.get("url") or ""
        key = _marketplace_feed_key(url)
        if not key:
            continue
        if key in seen_feeds:
            feed_dupes.append({"id": p.get("id"), "url": url[:120]})
        else:
            seen_feeds.add(key)
    candidates = {p["id"]: p for p in для_лиш + role_dupes + feed_dupes if p.get("id")}
    for лиш in candidates.values():
        if закрыть(лиш["id"]):
            закрытые.append(лиш["url"])
    return закрытые
