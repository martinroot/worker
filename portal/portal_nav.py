"""Shared URL navigation for the independent portal tools."""

_NAV = (
    ("orders", "orders", "Заказы"),
    ("log", "collector", "Лог"),
    ("templates", "templates", "Шаблоны"),
    ("execution", "execution", "Исполнение заказов"),
    ("sandbox", "sandbox", "Песочница"),
    ("settings", "settings", "Настройки"),
)

NAV_CSS = """
.topnav{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 14px;padding:0 0 10px;border-bottom:1px solid var(--line)}
.navtab{display:inline-block;padding:8px 13px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg);text-decoration:none;cursor:pointer}
.navtab:hover,.navtab.on{background:var(--blue);border-color:var(--blue);color:#fff}
"""


def render_nav(active: str) -> str:
    """Return real relative links; navigation must not depend on JavaScript."""
    links = []
    for key, href, title in _NAV:
        selected = " on" if key == active else ""
        aria = ' aria-current="page"' if key == active else ""
        links.append(
            f'<a class="navtab{selected}" href="{href}"{aria}>{title}</a>'
        )
    return '<nav class="topnav" aria-label="Разделы портала">' + "".join(links) + "</nav>"
