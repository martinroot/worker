# -*- coding: utf-8 -*-
"""JS-мост: кнопка «Взять в работу» → каталог шаблонов → POST /start.

Владелец: «Сделай пока выбор шаблона из каталога ручной». Автоподбор отключён:
пока владелец не ткнул в шаблон, заказ не стартует.
"""
from __future__ import annotations

BRIDGE_JS = r"""
<script>
(function(){
  // Каталог приходит с сервера один раз — без лишних запросов на клик.
  const CATALOG = window.__TPL_CATALOG__ || [];
  const BASE = location.pathname.indexOf('/portal/') === 0 ? '/portal' : '';

  function openFor(orderNumber, trigger){
    const modal = window.__openTemplatePicker;
    if (!modal) { alert('Каталог шаблонов не загрузился'); return; }
    // Каталог в модалке берём тот же, что пришёл с сервера.
    window.__TPL_TARGET__ = {number: orderNumber, trigger: trigger};
    modal();
  }

  window.__pickTemplateFor = openFor;

  // Кнопка «Взять в работу» внутри модалки: берём выбранный шаблон и стартуем.
  document.addEventListener('click', async (e) => {
    const go = e.target.closest && e.target.closest('#tplGo');
    if (!go) return;
    const t = window.__TPL_TARGET__;
    if (!t) return;
    const name = go.dataset.name || '';
    if (!name) { alert('Сначала выбери шаблон'); return; }
    go.disabled = true;
    const old = go.textContent;
    go.textContent = 'Беру в работу…';
    try {
      const resp = await fetch(BASE + '/api/orders/' + encodeURIComponent(t.number) + '/start', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({template: name})
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || !data.ok) throw new Error(data.error || ('HTTP ' + resp.status));
      const btn = t.trigger;
      if (btn) { btn.textContent = '✅ В работе'; btn.disabled = true; }
      const modal = document.getElementById('tplModal');
      if (modal) modal.hidden = true;
      const note = document.getElementById('tplNote');
      if (note) note.textContent = 'Заказ в работе: профиль ' + data.profile +
        ' · топик ' + data.topic_id;
      else alert('Заказ в работе: профиль ' + data.profile + ' · топик ' + data.topic_id);
    } catch (err) {
      alert('Не запустилось: ' + err.message);
      go.disabled = false;
      go.textContent = old;
    }
  });
})();
</script>
"""


def inject(html: str, catalog) -> str:
    """Подставляет каталог и мост в готовую страницу.

    Вставляем ПЕРЕД </body>, чтобы DOM кнопок уже существовал.
    """
    import json
    payload = json.dumps(catalog, ensure_ascii=False)
    bridge = BRIDGE_JS.replace("window.__TPL_CATALOG__ || []", payload)
    if "</body>" in html:
        return html.replace("</body>", bridge + "\n</body>", 1)
    return html + bridge