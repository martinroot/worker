# -*- coding: utf-8 -*-
"""Раздел «Профили» — полный разбор шаблонов и их компетенций.

Владелец: «нам нужно на портале полный разбор профилей-шаблонов. MD / Скилы /
Агенты / Портфолио / Заказы / Итерации-обучений. Сделай прям раздел большой,
для работы… нужно прям в базе учиться вести и описывать профили и их
компетенции».

Шесть вкладок на один шаблон:
  MD         — описание, компетенции, база знаний (markdown)
  Скилы      — SKILL.md профиля с версиями
  Агенты     — какие модели/профили подходят под этот шаблон
  Портфолио  — артефакты по заказам
  Заказы     — история заказов, прошедших по шаблону
  Итерации   — что меняли и зачем

Маршруты: GET /profiles, GET /api/profiles, POST /api/profiles,
GET /api/profiles/{name}, PATCH /api/profiles/{name}, DELETE,
POST /api/profiles/{name}/skills, /portfolio, /iterations, /orders
"""
from __future__ import annotations

import json
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

import profile_store
from portal_nav import NAV_CSS, render_nav

KINDS_LABEL = {
    "design": "Дизайн", "video": "Видео / Shorts", "text": "Тексты",
    "dev": "Разработка", "browser": "Браузер/парсеры", "retouch": "Ретушь",
    "seo": "SEO", "manager": "Менеджер",
}
STATUS_LABEL = {"draft": "черновик", "active": "действует", "retired": "архив"}


def _esc(v) -> str:
    return (str(v if v is not None else "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _card(t: dict) -> str:
    name = t.get("name") or ""
    kind = t.get("kind") or "manager"
    status = t.get("status") or "draft"
    badge = "badge ok" if status == "active" else "badge"
    skills = t.get("skills_count") or 0
    return (
        '<button type="button" class="pcard" data-name="%s">'
        '<div class="pcard-top"><b>%s</b>'
        '<span class="%s">%s</span></div>'
        '<div class="mut">%s · %s</div>'
        '<div class="pcard-stats">'
        '<span title="скиллов">🧩 %d</span>'
        '<span title="портфолио">📁 %d</span>'
        '<span title="итераций">🔁 %d</span>'
        '<span title="заказов">📦 %d</span>'
        '</div>'
        '<div class="pcard-origin">%s</div>'
        '</button>' % (
            _esc(name), _esc(t.get("title") or name), badge, _esc(STATUS_LABEL.get(status, status)),
            _esc(KINDS_LABEL.get(kind, kind)), _esc(name),
            int(skills), int(t.get("portfolio_count") or 0),
            int(t.get("iterations_count") or 0), int(t.get("orders_count") or 0),
            _esc(t.get("origin") or "создан вручную")))
HTML = """<!doctype html>
<html lang="ru" data-bs-theme="light"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>JobLock · Профили</title><style>
:root{--bg:#f4f6fa;--card:#fff;--line:#e3e8f0;--fg:#1a2233;--mut:#5a6478;--blue:#2b5fb8;--green:#1a7f4b;--amber:#a8620a;--red:#b3261e}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 -apple-system,Segoe UI,Roboto,Arial,sans-serif}
.wrap{max-width:1560px;margin:auto;padding:14px}h1{font-size:20px;font-weight:800;margin:10px 0 2px;color:#15203a}
.sub{color:var(--mut);font-size:12.5px;margin-bottom:10px}
.stats{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 10px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:9px;padding:7px 11px;font-size:12.5px}
.stat b{font-size:16px;display:block;color:#15203a}
.workbench{display:grid;grid-template-columns:310px minmax(0,1fr);gap:12px;min-height:72vh}
.sidebar,.panel{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:11px}
.side-head{display:flex;gap:6px;align-items:center;margin-bottom:8px}
.side-head h2{font-size:14px;margin:0;margin-right:auto}
.plist{display:flex;flex-direction:column;gap:6px;max-height:74vh;overflow:auto}
.pcard{text-align:left;padding:9px;border:1px solid var(--line);border-radius:8px;background:#fbfcfe;color:var(--fg);cursor:pointer;font:inherit}
.pcard:hover{border-color:var(--blue)}
.pcard.on{border-color:var(--blue);background:#eef3fc}
.pcard-top{display:flex;justify-content:space-between;gap:6px;align-items:center}
.badge{font-size:10px;border:1px solid var(--line);border-radius:99px;padding:1px 6px;color:var(--amber);white-space:nowrap}
.badge.ok{color:var(--green);border-color:#b7e0c9;background:#f0faf4}
.mut{color:var(--mut);font-size:11.5px}
.pcard-stats{display:flex;gap:8px;font-size:11.5px;margin-top:4px;color:#33415c}
.pcard-origin{font-size:11px;color:var(--mut);margin-top:3px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tabs{display:flex;gap:6px;border-bottom:1px solid var(--line);margin:8px 0 10px;flex-wrap:wrap}
.tab{padding:7px 11px;border:1px solid var(--line);border-bottom:0;border-radius:8px 8px 0 0;background:#fbfcfe;cursor:pointer;font-size:12.5px}
.tab.on{background:var(--blue);border-color:var(--blue);color:#fff}
.pane[hidden]{display:none}
.btn{padding:6px 10px;border:1px solid var(--line);border-radius:7px;background:#fbfcfe;color:var(--fg);cursor:pointer;font:inherit;font-size:12.5px}
.btn.primary{background:var(--blue);border-color:var(--blue);color:#fff}
.btn.ghost{background:transparent}
.btn.danger{color:var(--red)}
.row{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin:8px 0}
input,textarea,select{width:100%;background:#fff;border:1px solid var(--line);border-radius:7px;padding:7px;font:inherit}
textarea{min-height:120px;resize:vertical}
label{display:block;color:var(--mut);font-size:11.5px;margin:8px 0 3px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:9px}
.item{border:1px solid var(--line);border-radius:8px;padding:9px;margin-bottom:8px;background:#fbfcfe}
.item h4{margin:0 0 3px;font-size:13px}
.item .ver{font-size:10.5px;color:var(--mut)}
pre.md{white-space:pre-wrap;word-wrap:break-word;background:#f7f9fc;border:1px solid var(--line);border-radius:8px;padding:10px;font:12.5px/1.55 ui-monospace,Consolas,monospace;max-height:52vh;overflow:auto;margin:0}
.empty{color:var(--mut);font-size:12.5px;padding:8px 0}
.tag{display:inline-block;background:#eef3fc;border:1px solid #d6e2f7;border-radius:99px;padding:1px 7px;font-size:11px;margin:2px 3px 0 0;color:#2b4a7d}
@media(max-width:900px){.workbench{grid-template-columns:1fr}.grid2{grid-template-columns:1fr}.plist{max-height:none}}
</style>""" + NAV_CSS + """</head><body><main class="wrap">
""" + render_nav("profiles") + """
<h1>Профили-шаблоны</h1>
<div class="sub">Живые компетенции: MD, скиллы, агенты, портфолио, заказы и итерации обучения. Каждый выполненный заказ пополняет шаблон.</div>
<div class="stats" id="stats"></div>
<div class="workbench">
  <aside class="sidebar">
    <div class="side-head"><h2>Шаблоны</h2>
      <button type="button" class="btn primary" id="newTpl">＋ Новый</button></div>
    <div id="plist" class="plist"><div class="empty">Загрузка…</div></div>
  </aside>
  <section class="panel" id="panel">
    <div id="empty" class="empty">Выберите шаблон слева или создайте новый.</div>
    <div id="detail" hidden>
      <div class="side-head">
        <div><h2 id="dTitle" style="margin:0">—</h2>
          <div class="mut" id="dMeta"></div></div>
        <button type="button" class="btn" id="syncTpl">Собрать из профиля</button>
        <button type="button" class="btn danger" id="delTpl">Удалить</button>
      </div>
      <div class="tabs">
        <button type="button" class="tab on" data-tab="md">MD</button>
        <button type="button" class="tab" data-tab="skills">Скилы</button>
        <button type="button" class="tab" data-tab="agents">Агенты</button>
        <button type="button" class="tab" data-tab="portfolio">Портфолио</button>
        <button type="button" class="tab" data-tab="orders">Заказы</button>
        <button type="button" class="tab" data-tab="iterations">Итерации</button>
        <span class="mut" id="saveState" style="margin-left:auto"></span>
      </div>

      <div class="pane" id="pane-md">
        <div class="grid2">
          <div><label for="fTitle">Название</label><input id="fTitle"></div>
          <div><label for="fKind">Тип</label><select id="fKind"></select></div>
          <div><label for="fModel">Модель агента</label><input id="fModel" placeholder="openai/gpt-6-luna"></div>
          <div><label for="fStatus">Статус</label><select id="fStatus"></select></div>
        </div>
        <label for="fKeywords">Ключевые слова (через запятую) — по ним идёт подбор шаблона</label>
        <input id="fKeywords">
        <label for="fDesc">Компетенции и описание</label>
        <textarea id="fDesc" style="min-height:70px"></textarea>
        <label for="fMd">База знаний (Markdown)</label>
        <textarea id="fMd" style="min-height:300px"></textarea>
        <div class="row"><button type="button" class="btn primary" id="saveMd">Сохранить</button></div>
      </div>

      <div class="pane" id="pane-skills" hidden>
        <div class="row"><button type="button" class="btn primary" id="addSkill">＋ Добавить скилл</button>
          <button type="button" class="btn" id="importSkill">Импорт из профиля Hermes</button></div>
        <div id="skillList"></div>
      </div>

      <div class="pane" id="pane-agents" hidden>
        <p class="mut">Агент — это связка «модель + профиль Hermes». Шаблон наследует модель и
        инструменты своего профиля; здесь фиксируем, чем именно он работает.</p>
        <div class="row"><select id="agentModel"></select>
          <button type="button" class="btn primary" id="saveAgent">Назначить модель</button></div>
        <div id="agentInfo" class="item"></div>
      </div>

      <div class="pane" id="pane-portfolio" hidden>
        <div class="item">
          <div class="grid2">
            <div><label>Заказ (source:id)</label><input id="pfRef" placeholder="workzilla:22546102"></div>
            <div><label>Артефакт</label><input id="pfArtifact" placeholder="flyer.pdf"></div>
            <div><label>Результат</label><input id="pfResult" placeholder="листовка А4, 300 dpi"></div>
            <div><label>Пруф</label><input id="pfProof" placeholder="t.me/..."></div>
          </div>
          <div class="row"><button type="button" class="btn primary" id="addPf">Добавить в портфолио</button></div>
        </div>
        <div id="pfList"></div>
      </div>

      <div class="pane" id="pane-orders" hidden>
        <div id="ordList"></div>
      </div>

      <div class="pane" id="pane-iterations" hidden>
        <div class="item">
          <label>Что изменили</label><input id="itSummary" placeholder="Добавил проверку PDF перед сдачей">
          <div class="grid2">
            <div><label>Правка</label><input id="itChange" placeholder="шаг 6: проверять pdfinfo"></div>
            <div><label>Заказ</label><input id="itOrder" placeholder="workzilla:22544469"></div>
          </div>
          <label>Зачем (причина)</label><input id="itReason" placeholder="Заказчик вернул: шрифты не встроены">
          <div class="row"><button type="button" class="btn primary" id="addIt">Записать итерацию</button></div>
        </div>
        <div id="itList"></div>
      </div>
    </div>
  </section>
</div>
</main>
<script>
const P = location.pathname.startsWith('/portal/') ? '/portal/' : '/';
const ep = p => P + String(p).replace(/^\\//, '');
const esc = v => String(v ?? '').replace(/[&<>\"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;'}[c]));
const KINDS = __KINDS__;
const STATUS = __STATUS__;
let TEMPLATES = [], CUR = null, DOS = null;

async function api(path, opt = {}) {
  const r = await fetch(ep(path), {cache: 'no-store', ...opt});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || d.detail || ('HTTP ' + r.status));
  return d;
}
const post = (p, body) => api(p, {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(body || {})});
const patch = (p, body) => api(p, {method: 'PATCH', headers: {'content-type': 'application/json'}, body: JSON.stringify(body || {})});

function fillSelect(sel, map, value) {
  sel.innerHTML = Object.entries(map).map(([k, v]) => `<option value="${esc(k)}"${k === value ? ' selected' : ''}>${esc(v)}</option>`).join('');
}

async function loadStats() {
  try {
    const s = await api('/api/profiles/stats');
    document.getElementById('stats').innerHTML =
      [['Шаблонов', s.templates], ['Скиллов', s.skills], ['Портфолио', s.portfolio],
       ['Итераций', s.iterations], ['Заказов', s.orders]]
      .map(([k, v]) => `<div class="stat"><b>${v | 0}</b>${k}</div>`).join('');
  } catch (e) {}
}

async function loadList(select) {
  const d = await api('/api/profiles');
  TEMPLATES = d.items || [];
  document.getElementById('plist').innerHTML = TEMPLATES.map(t => `
    <button type="button" class="pcard" data-name="${esc(t.name)}">
      <div class="pcard-top"><b>${esc(t.title || t.name)}</b>
        <span class="badge ${t.status === 'active' ? 'ok' : ''}">${esc(t.status === 'active' ? 'действует' : t.status === 'retired' ? 'архив' : 'черновик')}</span></div>
      <div class="mut">${esc(t.kind || 'manager')} · ${esc(t.name)}</div>
      <div class="pcard-stats"><span>🧩 ${t.skills_count | 0}</span><span>📁 ${t.portfolio_count | 0}</span><span>🔁 ${t.iterations_count | 0}</span><span>📦 ${t.orders_count | 0}</span></div>
      <div class="pcard-origin">${esc(t.origin || 'создан вручную')}</div>
    </button>`).join('') || '<div class="empty">Шаблонов пока нет</div>';
  document.querySelectorAll('.pcard').forEach(b =>
    b.addEventListener('click', () => open(b.dataset.name)));
  if (select) await open(select);
  else if (TEMPLATES.length) await open(TEMPLATES[0].name);
}

function tab(name) {
  document.querySelectorAll('.tab').forEach(b => b.classList.toggle('on', b.dataset.tab === name));
  document.querySelectorAll('.pane').forEach(p => p.hidden = p.id !== 'pane-' + name);
}

function renderMd() {
  const t = DOS.template;
  document.getElementById('dTitle').textContent = t.title || t.name;
  document.getElementById('dMeta').textContent =
    `${t.name} · ${KINDS[t.kind] || t.kind} · обновлён ${(t.updated_at || '').replace('T', ' ').slice(0, 16)}`;
  fillSelect(document.getElementById('fKind'), KINDS, t.kind);
  fillSelect(document.getElementById('fStatus'), STATUS, t.status);
  document.getElementById('fModel').value = t.model || '';
  document.getElementById('fKeywords').value = t.keywords || '';
  document.getElementById('fDesc').value = t.description || '';
  document.getElementById('fMd').value = t.knowledge_md || '';
  document.getElementById('agentInfo').innerHTML =
    `<b>Модель:</b> ${esc(t.model || 'не задана')}<br><b>Профиль-источник:</b> ${esc(t.origin || '—')}<br>` +
    `<b>Скиллов:</b> ${DOS.skills.length} · <b>Заказов:</b> ${DOS.orders.length} · <b>Итераций:</b> ${DOS.iterations.length}`;
}

function renderSkills() {
  const box = document.getElementById('skillList');
  box.innerHTML = DOS.skills.map(s => `
    <div class="item">
      <h4>${esc(s.name)} <span class="ver">v${s.version | 0} · ${esc(s.status || 'active')}</span></h4>
      <div class="mut">${esc(s.description || '')}</div>
      <pre class="md" style="max-height:200px">${esc(s.body || '')}</pre>
      <div class="row"><button type="button" class="btn" data-edit="${esc(s.name)}">Править</button>
        <button type="button" class="btn danger" data-del="${s.id}">Удалить</button></div>
    </div>`).join('') || '<div class="empty">Скиллов нет. Добавьте или импортируйте из профиля.</div>';
  box.querySelectorAll('[data-del]').forEach(b => b.addEventListener('click', async () => {
    await api('/api/profiles/' + encodeURIComponent(CUR) + '/skills/' + b.dataset.del, {method: 'DELETE'});
    await open(CUR, 'skills');
  }));
  box.querySelectorAll('[data-edit]').forEach(b => b.addEventListener('click', async () => {
    const s = DOS.skills.find(x => x.name === b.dataset.edit);
    const body = prompt('Markdown скилла «' + s.name + '»', s.body || '');
    if (body === null) return;
    await post('/api/profiles/' + encodeURIComponent(CUR) + '/skills', {name: s.name, body, description: s.description || ''});
    await open(CUR, 'skills');
  }));
}

function renderPortfolio() {
  document.getElementById('pfList').innerHTML = DOS.portfolio.map(p => `
    <div class="item"><h4>${esc(p.artifact || p.order_ref)}</h4>
      <div class="mut">Заказ: ${esc(p.order_ref || '—')}</div>
      <div>${esc(p.result || '')}</div>
      ${p.proof ? `<div class="mut">Пруф: ${esc(p.proof)}</div>` : ''}</div>`).join('')
    || '<div class="empty">Портфолио пустое.</div>';
}

function renderOrders() {
  document.getElementById('ordList').innerHTML = DOS.orders.map(o => `
    <div class="item"><h4>${esc(o.title || o.external_id)}</h4>
      <div class="mut">${esc(o.source)}:${esc(o.external_id)} · ${esc(o.status || '')}</div></div>`).join('')
    || '<div class="empty">Заказов по этому шаблону пока нет.</div>';
}

function renderIterations() {
  document.getElementById('itList').innerHTML = DOS.iterations.map(i => `
    <div class="item"><h4>${esc(i.summary)}</h4>
      <div class="mut">${esc((i.created_at || '').replace('T', ' ').slice(0, 16))}${i.score !== null && i.score !== undefined ? ' · оценка ' + i.score : ''}</div>
      ${i.change ? `<div>Правка: ${esc(i.change)}</div>` : ''}
      ${i.reason ? `<div class="mut">Причина: ${esc(i.reason)}</div>` : ''}
      ${i.order_ref ? `<div class="mut">Заказ: ${esc(i.order_ref)}</div>` : ''}</div>`).join('')
    || '<div class="empty">Итераций нет.</div>';
}

async function open(name, which) {
  CUR = name;
  document.getElementById('empty').hidden = true;
  document.getElementById('detail').hidden = false;
  document.querySelectorAll('.pcard').forEach(b => b.classList.toggle('on', b.dataset.name === name));
  const d = await api('/api/profiles/' + encodeURIComponent(name));
  DOS = d;
  renderMd(); renderSkills(); renderPortfolio(); renderOrders(); renderIterations();
  const counts = {md: 0, skills: DOS.skills.length, agents: 0, portfolio: DOS.portfolio.length,
                  orders: DOS.orders.length, iterations: DOS.iterations.length};
  document.getElementById('saveState').textContent =
    `скиллов ${counts.skills} · портфолио ${counts.portfolio} · заказов ${counts.orders} · итераций ${counts.iterations}`;
  tab(which || 'md');
}

document.querySelectorAll('.tab').forEach(b => b.addEventListener('click', () => tab(b.dataset.tab)));
document.getElementById('newTpl').addEventListener('click', async () => {
  const name = prompt('Имя шаблона латиницей (например flyer-design)');
  if (!name) return;
  const kind = prompt('Тип: design / text / dev / browser / retouch / seo / manager', 'design');
  await post('/api/profiles', {name, kind: kind || 'design', title: name});
  await loadList(name); await loadStats();
});
document.getElementById('saveMd').addEventListener('click', async () => {
  await patch('/api/profiles/' + encodeURIComponent(CUR), {
    title: document.getElementById('fTitle').value || document.getElementById('fTitle').value,
    kind: document.getElementById('fKind').value,
    status: document.getElementById('fStatus').value,
    model: document.getElementById('fModel').value,
    keywords: document.getElementById('fKeywords').value,
    description: document.getElementById('fDesc').value,
    knowledge_md: document.getElementById('fMd').value,
  });
  document.getElementById('saveState').textContent = 'сохранено ✓';
  await loadList(CUR);
});
document.getElementById('addSkill').addEventListener('click', async () => {
  const name = prompt('Имя скилла (латиница)');
  if (!name) return;
  const body = prompt('Markdown скилла');
  await post('/api/profiles/' + encodeURIComponent(CUR) + '/skills', {name, body: body || ''});
  await open(CUR, 'skills'); await loadStats(); await loadList(CUR);
});
document.getElementById('importSkill').addEventListener('click', async () => {
  await post('/api/profiles/' + encodeURIComponent(CUR) + '/import-skills', {});
  await open(CUR, 'skills'); await loadStats();
});
document.getElementById('syncTpl').addEventListener('click', async () => {
  await post('/api/profiles/' + encodeURIComponent(CUR) + '/sync', {});
  await open(CUR, 'md'); await loadList(CUR);
});
document.getElementById('delTpl').addEventListener('click', async () => {
  if (!confirm('Удалить шаблон «' + CUR + '» вместе со скиллами и историей?')) return;
  await api('/api/profiles/' + encodeURIComponent(CUR), {method: 'DELETE'});
  CUR = null; document.getElementById('detail').hidden = true; document.getElementById('empty').hidden = false;
  await loadList(); await loadStats();
});
document.getElementById('addPf').addEventListener('click', async () => {
  await post('/api/profiles/' + encodeURIComponent(CUR) + '/portfolio', {
    order_ref: document.getElementById('pfRef').value,
    artifact: document.getElementById('pfArtifact').value,
    result: document.getElementById('pfResult').value,
    proof: document.getElementById('pfProof').value});
  await open(CUR, 'portfolio'); await loadStats(); await loadList(CUR);
});
document.getElementById('addIt').addEventListener('click', async () => {
  await post('/api/profiles/' + encodeURIComponent(CUR) + '/iterations', {
    summary: document.getElementById('itSummary').value,
    change: document.getElementById('itChange').value,
    reason: document.getElementById('itReason').value,
    order_ref: document.getElementById('itOrder').value});
  document.getElementById('itSummary').value = '';
  await open(CUR, 'iterations'); await loadStats(); await loadList(CUR);
});
document.getElementById('saveAgent').addEventListener('click', async () => {
  await patch('/api/profiles/' + encodeURIComponent(CUR), {model: document.getElementById('agentModel').value});
  await open(CUR, 'agents');
});
loadStats(); loadList();
setInterval(async () => { await loadStats(); }, 60000);
</script></body></html>"""

HTML = (HTML
        .replace("__KINDS__", json.dumps(KINDS_LABEL, ensure_ascii=False))
        .replace("__STATUS__", json.dumps(STATUS_LABEL, ensure_ascii=False)))


def profiles_page(request: Request = None) -> HTMLResponse:
    return HTMLResponse(HTML)


# ------------------------------------------------------------------ API


def _ok(**kw):
    return JSONResponse({"ok": True, **kw})


def _err(msg, code=400):
    return JSONResponse({"ok": False, "error": msg}, status_code=code)


async def api_list() -> JSONResponse:
    return JSONResponse({"items": profile_store.list_templates()})


async def api_stats() -> JSONResponse:
    return JSONResponse(profile_store.stats())


async def api_create(request: Request) -> JSONResponse:
    body = await request.json()
    r = profile_store.create(
        str(body.get("name") or ""), title=str(body.get("title") or ""),
        kind=str(body.get("kind") or "manager"),
        description=str(body.get("description") or ""),
        keywords=str(body.get("keywords") or ""))
    return _ok(id=r.get("id"), name=r.get("name")) if r.get("ok") else _err(r.get("error"))


async def api_get(name: str) -> JSONResponse:
    dos = profile_store.dossier(name)
    if not dos:
        return _err("Шаблон не найден: %s" % name, 404)
    return JSONResponse(dos)


async def api_patch(name: str, request: Request) -> JSONResponse:
    body = await request.json()
    r = profile_store.update(name, **{k: v for k, v in (body or {}).items()})
    return _ok() if r.get("ok") else _err(r.get("error"))


async def api_delete(name: str) -> JSONResponse:
    conn = profile_store._conn()
    try:
        cur = conn.cursor()
        cur.execute("SELECT id FROM profile_templates WHERE name=%s", (name,))
        row = cur.fetchone()
        if not row:
            return _err("Шаблон не найден", 404)
        tid = row["id"]
        for table in ("profile_skills", "profile_portfolio", "profile_iterations",
                      "profile_template_orders"):
            cur.execute("DELETE FROM %s WHERE template_id=%%s" % table, (tid,))
        cur.execute("DELETE FROM profile_templates WHERE id=%s", (tid,))
    finally:
        conn.close()
    return _ok(name=name)


async def api_add_skill(name: str, request: Request) -> JSONResponse:
    body = await request.json()
    r = profile_store.put_skill(
        name, str(body.get("name") or ""),
        description=str(body.get("description") or ""),
        body=str(body.get("body") or ""))
    return _ok(skill=r.get("skill")) if r.get("ok") else _err(r.get("error"))


async def api_del_skill(name: str, skill_id: int) -> JSONResponse:
    r = profile_store.delete_skill(name, skill_id)
    return _ok() if r.get("ok") else _err("Скилл не найден", 404)


async def api_add_portfolio(name: str, request: Request) -> JSONResponse:
    body = await request.json()
    r = profile_store.add_portfolio(
        name, order_ref=str(body.get("order_ref") or ""),
        artifact=str(body.get("artifact") or ""),
        result=str(body.get("result") or ""),
        proof=str(body.get("proof") or ""))
    return _ok() if r.get("ok") else _err(r.get("error"))


async def api_add_iteration(name: str, request: Request) -> JSONResponse:
    body = await request.json()
    score = body.get("score")
    r = profile_store.add_iteration(
        name, str(body.get("summary") or ""),
        change=str(body.get("change") or ""),
        reason=str(body.get("reason") or ""),
        order_ref=str(body.get("order_ref") or ""),
        score=int(score) if score not in (None, "") else None)
    return _ok() if r.get("ok") else _err(r.get("error"))


def _profile_dir(name: str):
    """Каталог профиля Hermes с таким именем (если он есть)."""
    from pathlib import Path
    root = Path(r"C:\Users\Administrator\AppData\Local\hermes\profiles")
    path = root / name
    return path if path.is_dir() else None


async def api_import_skills(name: str, request: Request = None) -> JSONResponse:
    """Импорт скиллов из каталога профиля Hermes в базу шаблона."""
    from pathlib import Path
    path = _profile_dir(name)
    if not path:
        return _err("Профиль Hermes «%s» не найден — импортировать нечего." % name, 404)
    skills_dir = path / "skills"
    if not skills_dir.is_dir():
        return _err("У профиля нет каталога skills.")
    count = 0
    for entry in sorted(skills_dir.iterdir()):
        md = entry / "SKILL.md" if entry.is_dir() else None
        if not md or not md.is_file():
            continue
        text = md.read_text(encoding="utf-8", errors="replace")
        name_attr, desc, body = _parse_skill_md(text)
        profile_store.put_skill(name, name_attr or entry.name,
                                description=desc, body=body)
        count += 1
    return _ok(imported=count, template=name)


def _parse_skill_md(text: str):
    """Достаёт name/description из YAML-фронтматтера и тело SKILL.md."""
    name = desc = ""
    body = text
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            head = text[3:end].strip()
            body = text[end + 4:].lstrip("\n")
            for line in head.splitlines():
                if ":" not in line:
                    continue
                key, _, val = line.partition(":")
                val = val.strip().strip('"').strip("'")
                if key.strip() == "name":
                    name = val
                elif key.strip() == "description":
                    desc = val
    return name, desc[:400], body.strip()


async def api_sync(name: str, request: Request = None) -> JSONResponse:
    """Собирает/освежает шаблон: скиллы из профиля + память как база знаний."""
    path = _profile_dir(name)
    tpl = profile_store.get(name)
    if not tpl:
        return _err("Шаблон не найден", 404)
    imported = 0
    if path:
        skills_dir = path / "skills"
        if skills_dir.is_dir():
            for entry in sorted(skills_dir.iterdir()):
                md = entry / "SKILL.md" if entry.is_dir() else None
                if not md or not md.is_file():
                    continue
                sname, desc, body = _parse_skill_md(
                    md.read_text(encoding="utf-8", errors="replace"))
                profile_store.put_skill(name, sname or entry.name,
                                        description=desc, body=body)
                imported += 1
        mem = path / "memories" / "MEMORY.md"
        if mem.is_file():
            text = mem.read_text(encoding="utf-8", errors="replace")
            profile_store.update(name, knowledge_md=text)
    return _ok(imported=imported, template=name,
               synced=bool(path), message="Шаблон «%s» обновлён." % name)


def install(app, db, now) -> None:
    app.add_api_route("/profiles", profiles_page, methods=["GET"])
    app.add_api_route("/api/profiles", api_list, methods=["GET"])
    app.add_api_route("/api/profiles/stats", api_stats, methods=["GET"])
    app.add_api_route("/api/profiles", api_create, methods=["POST"])
    app.add_api_route("/api/profiles/{name}", api_get, methods=["GET"])
    app.add_api_route("/api/profiles/{name}", api_patch, methods=["PATCH"])
    app.add_api_route("/api/profiles/{name}", api_delete, methods=["DELETE"])
    app.add_api_route("/api/profiles/{name}/skills", api_add_skill, methods=["POST"])
    app.add_api_route("/api/profiles/{name}/skills/{skill_id}",
                      api_del_skill, methods=["DELETE"])
    app.add_api_route("/api/profiles/{name}/portfolio",
                      api_add_portfolio, methods=["POST"])
    app.add_api_route("/api/profiles/{name}/iterations",
                      api_add_iteration, methods=["POST"])
    app.add_api_route("/api/profiles/{name}/import-skills",
                      api_import_skills, methods=["POST"])
    app.add_api_route("/api/profiles/{name}/sync", api_sync, methods=["POST"])
    print("profiles_page: /profiles, /api/profiles")