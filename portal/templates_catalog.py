# -*- coding: utf-8 -*-
"""Красивый каталог шаблонов: ручной выбор перед взятием заказа в работу.

Владелец: «Сделай пока выбор шаблона из каталога ручной. Красивый каталог с
иконками шаблонов».

Модуль отдаёт только разметку и JS: модальное окно с карточками шаблонов из
`profile_store`, выбор подсвечивается, выбранный шаблон уходит в
`POST /api/orders/{number}/start` полем `template`.

Почему модалка, а не страница: владелец работает в ленте заказов и в
Telegram; уводить его на другую страницу = терять контекст.
"""
from __future__ import annotations

import json

import profile_store

#: Иконка и цвет под тип шаблона. Ключ — `profile_templates.kind`.
KINDS = {
    "video":   {"icon": "🎬", "color": "#7c3aed", "bg": "#f3efff",
                "label": "Видео / Shorts"},
    "design":  {"icon": "🎨", "color": "#db2777", "bg": "#fff0f7",
                "label": "Дизайн"},
    "text":    {"icon": "✍️", "color": "#0891b2", "bg": "#ecfafe",
                "label": "Тексты"},
    "dev":     {"icon": "💻", "color": "#2563eb", "bg": "#eef4ff",
                "label": "Разработка"},
    "browser": {"icon": "🕸️", "color": "#059669", "bg": "#ecfdf5",
                "label": "Браузер / парсеры"},
    "retouch": {"icon": "🖌️", "color": "#ea580c", "bg": "#fff7ed",
                "label": "Ретушь"},
    "seo":     {"icon": "🔍", "color": "#0d9488", "bg": "#effcf9",
                "label": "SEO"},
    "manager": {"icon": "🗂️", "color": "#475569", "bg": "#f4f6fa",
                "label": "Менеджер"},
}

STATUS_LABEL = {"active": "действует", "draft": "черновик", "retired": "архив"}


def _esc(v) -> str:
    return (str(v if v is not None else "")
            .replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _search_text(row: dict) -> str:
    """Текст для поиска: описание + заголовок + MD-база + ключевые слова.

    Без MD поиск «шортс» не находил шаблон «Монтаж видео / Shorts»: в
    коротком описании этого слова нет, а в базе знаний есть.
    """
    parts = [row.get("title") or "", row.get("description") or "",
             row.get("keywords") or ""]
    md = row.get("knowledge_md") or ""
    if md:
        # Берём только заголовки и первые строки абзацев — целиком 8 КБ
        # каждый раз гонять по поиску незачем.
        for line in md.splitlines()[:60]:
            if line.strip():
                parts.append(line.strip(" #-*"))
    return " ".join(parts)[:1200]


def catalog_items() -> list:
    """Шаблоны каталога для окна выбора: только не-архивные."""
    items = []
    for row in profile_store.list_templates():
        if str(row.get("status") or "") == "retired":
            continue
        meta = KINDS.get(str(row.get("kind") or ""), KINDS["manager"])
        items.append({
            "name": row.get("name"),
            "title": row.get("title") or row.get("name"),
            "kind": row.get("kind") or "manager",
            "kind_label": meta["label"],
            "icon": meta["icon"],
            "color": meta["color"],
            "bg": meta["bg"],
            "status": row.get("status") or "draft",
            "status_label": STATUS_LABEL.get(row.get("status"), "черновик"),
            "skills": int(row.get("skills_count") or 0),
            "portfolio": int(row.get("portfolio_count") or 0),
            "orders": int(row.get("orders_count") or 0),
            "description": (row.get("description") or "")[:160],
            "search": _search_text(row),
            "model": row.get("model") or "",
        })
    return items


def picker_html(order_number: str) -> str:
    """HTML+JS окна выбора. Вставляется в страницу ленты и в карточку заказа."""
    items = json.dumps(catalog_items(), ensure_ascii=False)
    number = json.dumps(str(order_number), ensure_ascii=False)
    return """
<div id="tplModal" class="tpl-modal" hidden>
  <div class="tpl-backdrop" data-close="1"></div>
  <div class="tpl-dialog" role="dialog" aria-modal="true"
       aria-labelledby="tplTitle">
    <div class="tpl-head">
      <div>
        <h3 id="tplTitle">🎯 Шаблон под заказ</h3>
        <div class="tpl-sub" id="tplSub"></div>
      </div>
      <button type="button" class="tpl-x" data-close="1"
              aria-label="Закрыть">✕</button>
    </div>
    <div class="tpl-search">
      <input id="tplSearch" type="search" autocomplete="off"
             placeholder="Поиск по названию, типу, навыку…">
    </div>
    <div class="tpl-grid" id="tplGrid"></div>
    <div class="tpl-foot">
      <span class="tpl-note" id="tplNote">
        Выбери шаблон — он определит профиль, скиллы и модель агента.</span>
      <span style="display:flex;gap:8px">
        <button type="button" class="tpl-cancel" data-close="1">Отмена</button>
        <button type="button" class="tpl-go" id="tplGo" disabled
                style="border:0;border-radius:9px;padding:8px 16px;font:inherit;
                       font-weight:600;cursor:pointer;color:#fff;
                       background:#1a7f4b">▶ Взять в работу</button>
      </span>
    </div>
  </div>
</div>
<style>
.tpl-modal{position:fixed;inset:0;z-index:9999;display:flex;
  align-items:center;justify-content:center;padding:16px}
.tpl-modal[hidden]{display:none}
.tpl-backdrop{position:absolute;inset:0;background:rgba(15,23,42,.55)}
.tpl-dialog{position:relative;width:min(880px,100%);max-height:86vh;display:flex;
  flex-direction:column;background:#fff;border-radius:14px;
  box-shadow:0 20px 60px rgba(15,23,42,.35);overflow:hidden}
.tpl-head{display:flex;justify-content:space-between;align-items:flex-start;
  gap:12px;padding:16px 18px 10px;border-bottom:1px solid #e8ecf3}
.tpl-head h3{margin:0;font-size:17px;color:#15203a}
.tpl-sub{font-size:12px;color:#5a6478;margin-top:3px}
.tpl-x{border:0;background:transparent;font-size:17px;cursor:pointer;
  color:#5a6478;padding:4px 8px;border-radius:8px}
.tpl-x:hover{background:#f1f5f9}
.tpl-search{padding:11px 18px;border-bottom:1px solid #e8ecf3}
.tpl-search input{width:100%;padding:9px 12px;border:1px solid #d7dee9;
  border-radius:9px;font:inherit;background:#fbfcfe}
.tpl-search input:focus{outline:2px solid #2b5fb8;outline-offset:-1px}
.tpl-grid{padding:14px 18px;overflow:auto;display:grid;
  grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:11px}
.tpl-card{position:relative;display:flex;flex-direction:column;gap:8px;
  padding:13px;border:1px solid #e3e8f0;border-radius:12px;background:#fff;
  cursor:pointer;text-align:left;font:inherit;transition:.13s}
.tpl-card:hover{border-color:#94b3e0;transform:translateY(-1px);
  box-shadow:0 6px 18px rgba(43,95,184,.12)}
.tpl-card.on{border-color:#2b5fb8;background:#f6f9ff;
  box-shadow:0 0 0 2px rgba(43,95,184,.18)}
.tpl-card-top{display:flex;gap:10px;align-items:center}
.tpl-ico{flex:0 0 auto;width:38px;height:38px;border-radius:10px;
  display:flex;align-items:center;justify-content:center;font-size:19px}
.tpl-name{font-size:13.5px;font-weight:700;color:#15203a;line-height:1.25}
.tpl-kind{font-size:11px;color:#5a6478;margin-top:2px}
.tpl-desc{font-size:11.5px;color:#41506b;line-height:1.45;
  display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;
  overflow:hidden}
.tpl-stats{display:flex;gap:9px;flex-wrap:wrap;font-size:11px;color:#33415c;
  border-top:1px dashed #e8ecf3;padding-top:7px}
.tpl-badge{position:absolute;top:10px;right:10px;font-size:9.5px;
  padding:1px 7px;border-radius:99px;font-weight:600}
.tpl-badge.on{background:#e7f6ee;color:#1a7f4b}
.tpl-badge.draft{background:#fdf3e2;color:#a8620a}
.tpl-empty{grid-column:1/-1;text-align:center;color:#5a6478;
  padding:26px;font-size:13px}
.tpl-foot{display:flex;justify-content:space-between;align-items:center;gap:10px;
  padding:11px 18px;border-top:1px solid #e8ecf3;background:#fbfcfe}
.tpl-note{font-size:11.5px;color:#5a6478}
.tpl-cancel{border:1px solid #d7dee9;background:#fff;border-radius:9px;
  padding:8px 15px;font:inherit;cursor:pointer;color:#1a2233}
.tpl-cancel:hover{background:#f1f5f9}
</style>
<script>
(function(){
  const ITEMS = __ITEMS__;
  const ORDER = __ORDER__;
  const BASE = location.pathname.startsWith('/portal/') ? '/portal/' : '/';
  const modal = document.getElementById('tplModal');
  if (!modal || modal.dataset.wired) return;
  modal.dataset.wired = '1';
  let chosen = null;

  const esc = v => String(v ?? '').replace(/[&<>"]/g,
    c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

  function card(item){
    const on = chosen === item.name ? ' on' : '';
    const badge = item.status === 'active'
      ? '<span class="tpl-badge on">действует</span>'
      : '<span class="tpl-badge draft">черновик</span>';
    const stats = [];
    if (item.skills) stats.push('🧩 ' + item.skills);
    if (item.portfolio) stats.push('📁 ' + item.portfolio);
    if (item.orders) stats.push('📦 ' + item.orders);
    if (item.model) stats.push('🧠 ' + esc(item.model.split('/').pop()));
    return `<button type="button" class="tpl-card${on}" data-name="${esc(item.name)}">
      ${badge}
      <div class="tpl-card-top">
        <span class="tpl-ico" style="background:${item.bg};color:${item.color}">${item.icon}</span>
        <span>
          <span class="tpl-name">${esc(item.title)}</span>
          <span class="tpl-kind">${esc(item.kind_label)} · ${esc(item.name)}</span>
        </span>
      </div>
      <div class="tpl-desc">${esc(item.description || 'Описание не заполнено')}</div>
      ${stats.length ? `<div class="tpl-stats">${stats.map(s => '<span>'+s+'</span>').join('')}</div>` : ''}
    </button>`;
  }

  function render(list){
    const grid = document.getElementById('tplGrid');
    grid.innerHTML = list.length
      ? list.map(card).join('')
      : '<div class="tpl-empty">Ничего не нашлось — измени запрос.</div>';
    grid.querySelectorAll('.tpl-card').forEach(b => b.addEventListener('click', () => {
      chosen = b.dataset.name;
      const item = ITEMS.find(i => i.name === chosen) || {};
      document.getElementById('tplNote').textContent =
        'Выбран: ' + (item.title || chosen) + ' — нажми «Взять в работу».';
      render(filtered());
      const go = document.getElementById('tplGo');
      if (go) { go.disabled = false; go.dataset.name = chosen; }
    }));
    const go = document.getElementById('tplGo');
    if (go) go.disabled = !chosen;
  }

  function filtered(){
    const q = (document.getElementById('tplSearch').value || '').toLowerCase().trim();
    if (!q) return ITEMS;
    return ITEMS.filter(i =>
      [i.title, i.name, i.kind_label, i.description, i.search || '', i.model || '']
        .join(' ').toLowerCase().includes(q));
  }

  function open(){
    chosen = null;
    document.getElementById('tplSearch').value = '';
    document.getElementById('tplSub').textContent =
      'Заказ ' + ORDER + ' · ' + ITEMS.length + ' шаблонов в каталоге';
    document.getElementById('tplNote').textContent =
      'Выбери шаблон — он определит профиль, скиллы и модель агента.';
    render(ITEMS);
    modal.hidden = false;
    setTimeout(() => document.getElementById('tplSearch').focus(), 30);
  }

  function close(){ modal.hidden = true; }

  window.__openTemplatePicker = open;

  modal.querySelectorAll('[data-close]').forEach(el =>
    el.addEventListener('click', close));
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !modal.hidden) close();
  });
  document.getElementById('tplSearch').addEventListener('input', () => render(filtered()));

  // Кнопка «Взять в работу» теперь открывает каталог, а не сразу берёт заказ.
  document.querySelectorAll('.js-take-order').forEach(btn => {
    btn.addEventListener('click', e => { e.preventDefault(); open(); });
  });

  render(ITEMS);
})();
</script>
""".replace("__ITEMS__", items).replace("__ORDER__", number)


def start_button(extra_class: str = "", label: str = "▶ Взять в работу") -> str:
    """Кнопка, открывающая каталог шаблонов."""
    return ('<button type="button" class="btn btn-success js-take-order %s" '
            'data-number="%s">%s</button>'
            % (_esc(extra_class), _esc(label), label))


def catalog_api_payload() -> list:
    """То, что отдаёт /api/templates-catalog."""
    return catalog_items()