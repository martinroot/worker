"""Единая тема JobLock: подключается ко всем страницам одним middleware.

Локальные стили страниц остаются, но базовые цвета, типографика и меню
задаются здесь — никаких «разных тем» и CSS-текста в теле страницы.
"""
from __future__ import annotations

MARK = "data-portal-theme"

THEME_CSS = """
<style data-portal-theme>
:root{--bg:#f4f6fa;--card:#fff;--fg:#1a2233;--line:#dbe2ee;--blue:#2b5fb8;--muted:#5a6478;--ok:#188a52;--bad:#d84a35}
html,body{margin:0;padding:0;background:var(--bg)!important;color:var(--fg)!important;
  font:14px/1.5 system-ui,"Segoe UI",Arial,sans-serif}
body{padding:14px!important;max-width:1280px;margin:0 auto}
a{color:var(--blue)}
h1{font-size:21px;font-weight:800;color:#15203a;margin:10px 0 6px}
h2{font-size:16px;margin:16px 0 8px}
.sub,.meta,.rt-meta{color:var(--muted);font-size:12.5px}
.topnav{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 14px;padding:0 0 10px;
  border-bottom:1px solid #dbe2ee}
.navtab{display:inline-block;padding:8px 13px;border:1px solid #dbe2ee;border-radius:8px;
  background:#fff;color:#1a2233;text-decoration:none;cursor:pointer;font-size:13px}
.navtab:hover,.navtab.on{background:#2b5fb8;border-color:#2b5fb8;color:#fff}
table{border-collapse:collapse;width:100%;font-size:13px;background:#fff;border:1px solid #e3e8f0}
th,td{padding:7px 9px;border-bottom:1px solid #eef1f6;text-align:left;vertical-align:middle}
th{font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);background:#f8fafc}
input,select,textarea,button{font-family:inherit;font-size:13px}
input,select,textarea{border:1px solid #dbe2ee;border-radius:8px;padding:7px 9px;background:#fff;color:#1a2233}
button,.btn{border:0;border-radius:8px;padding:9px 16px;font-weight:700;cursor:pointer;
  background:#2b5fb8;color:#fff}
.card{background:#fff;border:1px solid #e3e8f0;border-radius:10px;padding:12px}
.mono{font-family:ui-monospace,Consolas,monospace;font-size:12px}
</style>
"""


def inject(html: str) -> str:
    """Вставить тему прямо перед </head> — локальные стили не перебьют базу."""
    text = str(html or "")
    if MARK in text or "</head>" not in text.lower():
        return text
    idx = text.lower().index("</head>")
    return text[:idx] + THEME_CSS + text[idx:]
