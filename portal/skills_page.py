"""Страница портала: внешняя база скиллов с группировкой по тегам.

Автономная сущность — НЕ связана с профилями/шаблонами.
Источники: реестры Hermes (clawhub, official, skills.sh, ...).
"""
import html
import json

from fastapi import Request
from fastapi.responses import HTMLResponse

import portal_nav
import skill_library as sl

TAG_COLORS = {
    'pdf': '#c0392b', 'documents': '#a93226', 'docx': '#922b21',
    'video': '#8e44ad', 'media': '#7d3c98', 'shorts': '#6c3483',
    'design': '#d35400', 'image': '#ba4a00',
    'seo': '#16a085', 'marketing': '#138d75',
    'browser': '#2980b9', 'automation': '#1f618d', 'parser': '#1a5276',
    'telegram': '#2c3e50', 'messaging': '#34495e',
    'research': '#5b2c6f', 'reviews': '#7d6608',
    'content': '#b7950b', 'text': '#9a7d0a', 'copywriter': '#7d6608',
    'data': '#1e8449', 'excel': '#196f3d',
    'engineering': '#424949', 'business': '#4a235a',
}


def _e(s):
    return html.escape(str(s or ''), quote=True)


def _tag_chip(tag, count, active):
    color = TAG_COLORS.get(tag, '#566573')
    on = ' on' if active else ''
    return (f'<a class="tag{on}" style="--c:{color}" '
            f'href="/skills?tag={_e(tag)}">{_e(tag)} <b>{count}</b></a>')


def page(request: Request) -> HTMLResponse:
    q = (request.query_params.get('q') or '').strip()
    tag = (request.query_params.get('tag') or '').strip()
    sl.DB_PATH = 'joblock'
    sl.ensure_schema()

    stats = sl.stats()
    grouped = sl.by_tag()
    skills = sl.search(tag=tag, q=q) if (tag or q) else sl.all_skills()

    chips = ''.join(_tag_chip(t, len(names), t == tag)
                    for t, names in sorted(grouped.items()))
    src = ''.join(f'<span class="src">{_e(k)} <b>{v}</b></span>'
                  for k, v in sorted(stats['sources'].items()))

    cards = []
    for s in skills[:400]:
        tags = ''.join(
            f'<span class="mini" style="--c:{TAG_COLORS.get(t, "#566573")}">'
            f'{_e(t)}</span>' for t in s.get('tags', [])[:6])
        cards.append(f'''<div class="card">
  <div class="card-h">
    <a class="name" href="/skills/api/get?name={_e(s['name'])}">{_e(s['name'])}</a>
    <span class="source">{_e(s['source'])}</span>
  </div>
  <p>{_e(s['description'])[:260]}</p>
  <div class="tags">{tags}</div>
</div>''')
    if not cards:
        cards.append('<div class="empty">Ничего не найдено</div>')

    body = f'''<!doctype html><html lang="ru"><head><meta charset="utf-8">
<title>База скиллов · JobLock</title>
<style>
:root{{--bg:#0f1115;--card:#1b1e24;--fg:#e6e8eb;--line:#2c313a;--blue:#3d7eff}}
body{{background:var(--bg);color:var(--fg);font:14px/1.5 system-ui,sans-serif;margin:0;padding:20px}}
a{{color:var(--blue)}}

.topnav{{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 14px;padding:0 0 10px;border-bottom:1px solid var(--line, #dbe2ee)}}
.navtab{{display:inline-block;padding:8px 13px;border:1px solid var(--line, #dbe2ee);border-radius:8px;background:var(--card, #fff);color:var(--fg, #1a2233);text-decoration:none;cursor:pointer}}
.navtab:hover,.navtab.on{{background:var(--blue, #2b5fb8);border-color:var(--blue, #2b5fb8);color:#fff}}

h1{{font-size:22px;margin:0 0 6px}} h2{{font-size:15px;color:#95a5a6;margin:18px 0 8px}}
.meta{{color:#7f8c8d;margin-bottom:14px}}
form{{display:flex;gap:8px;margin:12px 0}}
input{{flex:1;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:9px 12px;color:var(--fg)}}
button{{background:var(--blue);color:#fff;border:0;border-radius:8px;padding:9px 16px;cursor:pointer}}
.src{{display:inline-block;background:#22262e;border:1px solid var(--line);border-radius:6px;padding:3px 8px;margin:0 6px 4px 0;font-size:12px;color:#aeb6bf}}
.tags{{display:flex;flex-wrap:wrap;gap:5px;margin-top:6px}}
.tag{{display:inline-block;background:var(--c);border-radius:20px;padding:4px 10px;color:#fff;text-decoration:none;font-size:12px;margin:0 5px 6px 0;opacity:.85}}
.tag.on{{outline:2px solid #fff;opacity:1}} .tag b{{opacity:.7}}
.mini{{background:var(--c);border-radius:4px;padding:2px 6px;color:#fff;font-size:11px;opacity:.8}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:10px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px}}
.card-h{{display:flex;justify-content:space-between;gap:8px;align-items:baseline}}
.name{{font-weight:600;word-break:break-all}} .source{{font-size:11px;color:#7f8c8d;white-space:nowrap}}
.card p{{color:#aeb6bf;margin:6px 0 0;font-size:12px}}
.empty{{color:#7f8c8d;padding:24px;text-align:center}}
</style></head><body>
{portal_nav.render_nav('skills')}
<h1>📚 База скиллов</h1>
<div class="meta">Внешние реестры Hermes · <b>{stats['total']}</b> скиллов · {len(grouped)} тегов · автономная база</div>
<div>{src}</div>
<form method="get"><input name="q" value="{_e(q)}" placeholder="Поиск по названию, описанию, тегу…">
<button type="submit">Найти</button></form>
<h2>Теги{f' · фильтр: {_e(tag)}' if tag else ''}</h2>
<div class="tags">{chips}</div>
{'' if not tag and not q else '<p><a href="/skills">✕ Сбросить фильтр</a></p>'}
<h2>Скиллы · {len(skills)}</h2>
<div class="grid">{''.join(cards)}</div>
</body></html>'''
    return HTMLResponse(body)


def api_get(request: Request) -> HTMLResponse:
    name = request.query_params.get('name', '')
    sl.DB_PATH = 'joblock'
    item = sl.get(name)
    if not item:
        return HTMLResponse('<pre>not found</pre>', status_code=404)
    txt = (f"# {item['name']}\n\nИсточник: {item['source']}\n"
           f"Теги: {', '.join(item['tags'])}\n\n"
           f"Описание: {item['description']}\n\n"
           f"--- SKILL.md ---\n{item.get('body') or '(не загружено — только метаданные)'}\n")
    return HTMLResponse('<pre style="white-space:pre-wrap;font:13px/1.5 monospace">'
                        + html.escape(txt) + '</pre>')
