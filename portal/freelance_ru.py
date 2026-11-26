"""Read-only parser for public Freelance.ru task listings and details.

No proposal submission or account actions are performed here. The cycle feeds
normalized cards into the local JobLock ingest API.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import urllib.request
from urllib.parse import urljoin

BASE_URL = "https://freelance.ru"
FEED_URL = f"{BASE_URL}/task"
MAX_HTML_BYTES = 2_000_000
DETAIL_CACHE = Path(r"C:\Users\Administrator\browser-automation\out\.freelance_ru_details.json")
_CACHE_LIMIT = 600
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_BLOCK = {"article", "div", "li", "p", "section", "ul", "ol", "header", "footer"}


class _Node:
    def __init__(self, tag: str, attrs=(), parent: "_Node | None" = None):
        self.tag = tag.lower()
        self.attrs = dict(attrs)
        self.parent = parent
        self.children: list[_Node | str] = []

    def has_class(self, name: str) -> bool:
        return name in str(self.attrs.get("class") or "").split()

    def all(self):
        for child in self.children:
            if isinstance(child, _Node):
                yield child
                yield from child.all()

    def first(self, *, tag: str | None = None, cls: str | None = None):
        for node in self.all():
            if (tag is None or node.tag == tag) and (cls is None or node.has_class(cls)):
                return node
        return None

    def text(self) -> str:
        parts: list[str] = []
        for child in self.children:
            if isinstance(child, str):
                parts.append(child)
            elif child.tag == "br":
                parts.append("\n")
            else:
                parts.append(child.text())
                if child.tag in _BLOCK:
                    parts.append("\n")
        return "".join(parts)


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in {"li", "p", "tr", "td", "th", "option"} and self.stack[-1].tag == tag:
            self.stack.pop()
        node = _Node(tag, attrs, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in _VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        node = _Node(tag, attrs, self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        tag = tag.lower()
        for idx in range(len(self.stack) - 1, 0, -1):
            if self.stack[idx].tag == tag:
                self.stack = self.stack[:idx]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def _parse_tree(html: str) -> _Node:
    parser = _Tree()
    parser.feed(html or "")
    parser.close()
    return parser.root


def _clean_text(value: str) -> str:
    value = value.replace("\xa0", " ").replace("\u202f", " ").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in value.split("\n")]
    result: list[str] = []
    blank = False
    for line in lines:
        if not line:
            if result and not blank:
                result.append("")
            blank = True
            continue
        result.append(line)
        blank = False
    return "\n".join(result).strip()


def parse_price(value: str | None) -> int | None:
    """Return the first numeric ruble amount (the conservative floor for ranges)."""
    text = str(value or "").replace("\xa0", " ").replace("\u202f", " ")
    match = re.search(r"\d[\d ]*", text)
    if not match:
        return None
    digits = re.sub(r"\D", "", match.group(0))
    return int(digits) if digits else None


def _foot_value(card: _Node, icon_class: str) -> str:
    for icon in card.all():
        if icon.has_class(icon_class):
            item = icon.parent
            while item is not None and not item.has_class("task-card__foot-item"):
                item = item.parent
            if item is not None:
                return _clean_text(item.text())
    return ""


def parse_feed_html(html: str, limit: int = 25) -> list[dict]:
    """Parse the current public page (`article.task-card`), newest first."""
    root = _parse_tree(html)
    cards: list[dict] = []
    for card in root.all():
        if card.tag != "article" or not card.has_class("task-card"):
            continue
        link = next((n for n in card.all() if n.tag == "a" and n.has_class("task-card__title-link")), None)
        if link is None:
            continue
        href = str(link.attrs.get("href") or "")
        match = re.search(r"/task/view/(\d+)(?:/|$)", href)
        if not match:
            continue
        desc = card.first(cls="task-card__desc")
        category = card.first(cls="task-card__chips")
        budget = card.first(cls="task-card__budget")
        meta = card.first(cls="task-card__meta-rows")
        foot_items = [n for n in card.all() if n.has_class("task-card__foot-item")]
        foot_texts = [_clean_text(n.text()) for n in foot_items]
        cards.append({
            "id": match.group(1),
            "title": _clean_text(link.text()),
            "description": _clean_text(desc.text()) if desc else "",
            "category": _clean_text(category.text()) if category else "",
            "budget_text": _clean_text(budget.text()) if budget else "",
            "price": parse_price(budget.text() if budget else ""),
            "deadline": _clean_text(meta.text()) if meta else "",
            "posted": foot_texts[0] if foot_texts else "",
            "experience": foot_texts[1] if len(foot_texts) > 1 else "",
            "replies": parse_price(_foot_value(card, "fa-comments")),
            "views": parse_price(_foot_value(card, "fa-eye")),
            "visibility": _clean_text(card.first(cls="task-card__badges").text()) if card.first(cls="task-card__badges") else "",
            "url": urljoin(BASE_URL, href),
            "attachments": [],
        })
        if len(cards) >= max(1, limit):
            break
    return cards


def parse_detail_html(html: str) -> dict:
    """Extract the complete brief and labeled values from a public task detail."""
    root = _parse_tree(html)
    hero = root.first(cls="tv-hero")
    title_node = hero.first(tag="h1") if hero else None
    meta_node = hero.first(cls="tv-hero__meta") if hero else None
    values: dict[str, str] = {}
    if meta_node:
        for item in (n for n in meta_node.all() if n.has_class("tv-meta-item")):
            label_node = item.first(cls="tv-meta-item__lbl")
            value_node = item.first(cls="tv-meta-item__val")
            label = _clean_text(label_node.text()).rstrip(":").upper() if label_node else ""
            value = _clean_text(value_node.text()) if value_node else ""
            if label:
                values[label] = value
    description_parts: list[str] = []
    if hero and title_node:
        started = False
        for child in hero.children:
            if child is title_node:
                started = True
                continue
            if child is meta_node:
                break
            if not started:
                continue
            if isinstance(child, str):
                description_parts.append(child)
            elif child.tag == "br":
                description_parts.append("\n")
            else:
                description_parts.append(child.text())
    details = [n for n in root.all() if n.tag == "section" and n.has_class("tv-detail")]
    skills = _clean_text("\n".join(n.text() for n in details))
    client_node = root.first(cls="cust__name")
    return {
        "title": _clean_text(title_node.text()) if title_node else "",
        "description": _clean_text("".join(description_parts)),
        "price": parse_price(values.get("ГОНОРАР")),
        "budget_text": values.get("ГОНОРАР", ""),
        "deadline": values.get("СРОК", ""),
        "experience": values.get("ОПЫТ", ""),
        "timezone": values.get("ЧАСОВОЙ ПОЯС", ""),
        "skills": skills,
        "client": _clean_text(client_node.text()) if client_node else "",
        "visibility": _clean_text(hero.first(cls="task-badge--all").text()) if hero and hero.first(cls="task-badge--all") else "",
        "attachments": [],
    }


def to_ingest_payload(card: dict) -> dict:
    """Build the exact local ingest contract; keep market-specific facts in raw JSON."""
    external_id = "FR-" + str(card.get("id") or "")
    description = str(card.get("description") or "")
    skills = str(card.get("skills") or "")
    if skills and skills not in description:
        description = (description + "\n\n" + skills).strip()
    return {
        "source": "freelance_ru",
        "source_status": "open",
        "external_id": external_id,
        "title": str(card.get("title") or "")[:500],
        "description": description[:6000],
        "price": card.get("price"),
        "currency": "RUB",
        "url": str(card.get("url") or urljoin(BASE_URL, "/task/view/" + str(card.get("id") or ""))),
        "client": str(card.get("client") or "")[:191],
        "category": str(card.get("category") or "")[:200],
        "budget_text": str(card.get("budget_text") or "")[:160],
        "deadline": str(card.get("deadline") or "")[:120],
        "experience": str(card.get("experience") or "")[:120],
        "timezone": str(card.get("timezone") or "")[:120],
        "posted": str(card.get("posted") or "")[:80],
        "visibility": str(card.get("visibility") or "")[:80],
        "replies": card.get("replies"),
        "views": card.get("views"),
        "attachments": card.get("attachments") or [],
    }


def fetch_html(url: str) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/157.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.7",
    })
    with urllib.request.urlopen(request, timeout=25) as response:
        if response.status != 200:
            raise RuntimeError(f"Freelance.ru HTTP {response.status}")
        content_type = (response.headers.get("Content-Type") or "").lower()
        if "html" not in content_type:
            raise RuntimeError("Freelance.ru returned non-HTML feed")
        data = response.read(MAX_HTML_BYTES + 1)
    if len(data) > MAX_HTML_BYTES:
        raise RuntimeError("Freelance.ru page exceeded size cap")
    return data.decode("utf-8", errors="replace")


def _load_cache(path: Path) -> dict[str, dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_cache(path: Path, cache: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    kept = dict(list(cache.items())[-_CACHE_LIMIT:])
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def collect_current_open(limit: int = 25, fetcher=fetch_html, cache_path: Path | None = None) -> dict:
    """Read the newest open-feed page and enrich uncached tasks from detail pages."""
    cache_path = cache_path or DETAIL_CACHE
    cards = parse_feed_html(fetcher(FEED_URL), limit=limit)
    cache = _load_cache(cache_path)
    missing = [card for card in cards if card["id"] not in cache]
    fetched = {}
    failures = 0
    if missing:
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {pool.submit(fetcher, card["url"]): card["id"] for card in missing}
            for future in as_completed(futures):
                external_id = futures[future]
                try:
                    detail = parse_detail_html(future.result())
                    if detail.get("description"):
                        fetched[external_id] = detail
                        cache[external_id] = detail
                except Exception:
                    failures += 1
        _save_cache(cache_path, cache)
    for card in cards:
        detail = fetched.get(card["id"]) or cache.get(card["id"]) or {}
        if detail:
            for key in ("description", "client", "skills", "deadline", "experience", "timezone", "attachments"):
                if detail.get(key):
                    card[key] = detail[key]
            if detail.get("price") is not None:
                card["price"] = detail["price"]
            if detail.get("budget_text"):
                card["budget_text"] = detail["budget_text"]
            if detail.get("title"):
                card["title"] = detail["title"]
            card["source_status"] = "open"
    return {"count": len(cards), "detail_fetched": len(fetched), "detail_failures": failures,
            "orders": [to_ingest_payload(card) for card in cards]}
