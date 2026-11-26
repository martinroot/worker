# -*- coding: utf-8 -*-
"""Песочница отзывов: последние заказы + прогон + правка промпта замечаниями."""
import html
import json
from pathlib import Path

import mll_models
import mll_reply
import portal_nav

STYLE = """
<style>
.rt-wrap{max-width:980px;font-family:system-ui,sans-serif;color:#222}
.rt-row{margin:10px 0}
.rt-row label{display:block;font-weight:600;margin-bottom:4px}
.rt-input,.rt-area,.rt-select{width:100%;box-sizing:border-box;padding:8px;border:1px solid #ccd;border-radius:6px;font-family:inherit}
.rt-area{min-height:200px;font-family:ui-monospace,monospace;font-size:13px}
.rt-task{min-height:110px}
.rt-notes{min-height:70px;font-family:inherit;font-size:13px}
.rt-out{background:#f6f8fa;border:1px solid #ccd;border-radius:6px;padding:12px;white-space:pre-wrap;min-height:100px}
.rt-btn{padding:9px 18px;background:#2563eb;color:#fff;border:0;border-radius:6px;cursor:pointer;font-size:14px;margin-right:6px}
.rt-btn2{background:#0a7c42}
.rt-meta{color:#666;font-size:12px;margin-top:6px}
</style>
"""


def _attachments_from(row: dict) -> list:
    """Вложения из analysis_json.details или raw_json (оба источника)."""
    out = []
    for payload in (row.get("analysis_json"), row.get("raw_json")):
        if not payload:
            continue
        try:
            data = json.loads(payload) if isinstance(payload, str) else payload
        except Exception:
            continue
        blocks = [data]
        if isinstance(data, dict):
            blocks.append(data.get("details") or {})
        for block in blocks:
            if not isinstance(block, dict):
                continue
            for item in (block.get("attachments") or []):
                if isinstance(item, dict) and item.get("name"):
                    out.append({"name": str(item.get("name")),
                                "size": item.get("size"),
                                "mime_type": str(item.get("mime_type") or "")})
    # дедуп по имени
    seen, uniq = set(), []
    for f in out:
        if f["name"] not in seen:
            seen.add(f["name"])
            uniq.append(f)
    return uniq


def attachments_block(files: list) -> str:
    """Человеко- и модельчитаемое описание приложенных файлов."""
    lines = ["Вложения:"]
    for f in files or []:
        name = str(f.get("name") or "файл")
        ext = ("." + name.rsplit(".", 1)[-1]) if "." in name else "(без расширения)"
        size = f.get("size")
        if isinstance(size, (int, float)) and size >= 0:
            human = ("%.2f МБ" % (size / 1048576)) if size >= 1048576 else ("%d КБ" % (size // 1024))
        else:
            human = "размер неизвестен"
        mime = str(f.get("mime_type") or "")
        lines.append("• %s — %s, %s%s" % (name, ext, human, (", " + mime) if mime else ""))
    return chr(10).join(lines)


def task_text(order: dict) -> str:
    """ТЗ + блок вложений — то, что увидит модель в песочнице."""
    parts = [str(order.get("title") or ""), str(order.get("description") or "")]
    parts = [p for p in parts if p.strip()]
    files = order.get("attachments") or []
    if files:
        parts.append(attachments_block(files))
    return chr(10).join(parts)


def filter_ready_orders(rows: list, limit=20) -> list:
    """Только заказы со статусом ready («оценка_вайт»), с анализом."""
    out = []
    for r in rows or []:
        if str(r.get("status") or "") != "ready" or not r.get("analysis_json"):
            continue
        out.append({"id": str(r.get("external_id") or ""),
                    "source": str(r.get("source") or ""),
                    "title": str(r.get("title") or ""),
                    "description": str(r.get("description") or ""),
                    "attachments": _attachments_from(r),
                    "status": "ready"})
        out[-1]["task"] = task_text(out[-1])
        if len(out) >= int(limit):
            break
    return out


def recent_orders(limit=20) -> list:
    """Последние ready-заказы («оценка_вайт») для выпадающего списка песочницы."""
    import pymysql
    import app
    c = pymysql.connect(**app.DB, autocommit=True)
    cur = c.cursor(pymysql.cursors.DictCursor)
    cur.execute(
        "SELECT external_id, source, title, description, status, analysis_json, raw_json "
        "FROM market_projects WHERE status='ready' AND analysis_json IS NOT NULL "
        "ORDER BY id DESC LIMIT %s", (int(limit),))
    rows = cur.fetchall()
    c.close()
    return filter_ready_orders(rows, limit)


def страница() -> str:
    settings = mll_reply.settings()
    prompt = html.escape(settings['prompt'])
    model = settings['model']
    options = ''.join(
        '<option value="%s"%s>%s</option>' % (
            html.escape(mid), ' selected' if mid == model else '', html.escape(label))
        for mid, label in mll_models.MODEL_CHOICES
    )
    orders = recent_orders(20)
    order_options = '<option value="">— не выбран —</option>' + ''.join(
        '<option value="%s">%s · %s</option>' % (
            html.escape(o['id']), html.escape(o['source'] or 'wz'),
            html.escape((o['title'] or o['id'])[:70])) for o in orders)
    order_json = json.dumps(orders, ensure_ascii=False).replace('</', '<\\/')
    return """<!doctype html><html lang="ru"><head><meta charset="utf-8">
<title>Тест отзывов</title>%s</head><body><div class="rt-wrap">
%s<h1>Тест отзывов — песочница</h1>
<p class="rt-meta">Своя модель, свой промпт, последние 20 заказов. Можно прогнать готовый заказ или вставить своё ТЗ. Правки промпта здесь, без записи в настройки. 20 ready orders loaded.</p>
<div class="rt-row"><label for="replyTestOrder">Заказ из воронки · оценка_вайт (последние 20)</label>
<select id="replyTestOrder" class="rt-select" onchange="rtPickOrder()">%s</select></div>
<div class="rt-row"><label for="replyTestModel">Модель</label>
<select id="replyTestModel" class="rt-select">%s</select></div>
<div class="rt-row"><label for="replyTestPrompt">Промпт</label>
<textarea id="replyTestPrompt" class="rt-area">%s</textarea>
<button class="rt-btn rt-btn2" id="rtSaveBtn" onclick="rtSavePrompt()">💾 Сохранить промпт</button>
<span id="rtPromptMsg" class="rt-meta"></span></div>
<div class="rt-row"><label for="replyTestTask">Задание заказчика</label>
<textarea id="replyTestTask" class="rt-area rt-task" placeholder="Вставь сюда ТЗ или выбери заказ выше…"></textarea></div>
<div class="rt-row"><button id="replyTestBtn" class="rt-btn" onclick="rtRun()">Проверить</button></div>
<div class="rt-row"><label for="replyTestNotes">Замечания к промпту (что исправить)</label>
<textarea id="replyTestNotes" class="rt-area rt-notes" placeholder="Например: не называй модели через запятую, добавь ссылку на портфолио…"></textarea>
<button class="rt-btn rt-btn2" onclick="rtFixPrompt()">MLL правит промпт</button>
<div id="rtFixMeta" class="rt-meta"></div></div>
<div class="rt-row"><label>Ответ модели</label><div id="replyTestResult" class="rt-out">—</div>
<div id="replyTestMeta" class="rt-meta"></div></div>
<script>
const apiPrefix = location.pathname.startsWith('/portal/') ? '/portal' : '';
const RT_ORDERS = %s;
function rtPickOrder(){
  const o=RT_ORDERS.find(x=>String(x.id)===document.getElementById('replyTestOrder').value);
  if(o) document.getElementById('replyTestTask').value=[o.title,o.description].filter(Boolean).join('\\n');
}
async function rtSavePrompt(){
  const msg=document.getElementById('rtPromptMsg');
  const btn=document.getElementById('rtSaveBtn');
  btn.disabled=true; msg.textContent='Сохраняю…';
  try{
    const r=await fetch(apiPrefix+'/api/mll2/reply-settings',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({prompt:document.getElementById('replyTestPrompt').value})});
    const d=await r.json();
    msg.textContent=d.ok ? 'Сохранено в рабочие настройки' : ('Ошибка: '+(d.error||'не удалось'));
  }catch(e){msg.textContent='Ошибка: '+e;}
  finally{btn.disabled=false;}
}
async function rtFixPrompt(){
  const notes=document.getElementById('replyTestNotes').value.trim();
  if(!notes){alert('Напиши замечания');return;}
  const btn=event.target; btn.disabled=true; btn.textContent='Правлю…';
  document.getElementById('rtFixMeta').textContent='MLL переписывает промпт…';
  try{
    const r=await fetch(apiPrefix+'/api/reply-test/fix-prompt',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({prompt:document.getElementById('replyTestPrompt').value,notes:notes,
        model:document.getElementById('replyTestModel').value})});
    const d=await r.json();
    if(r.ok && d.prompt){document.getElementById('replyTestPrompt').value=d.prompt;
      document.getElementById('rtFixMeta').textContent=(d.model||'')+' · промпт обновлён в песочнице';}
    else document.getElementById('rtFixMeta').textContent=d.error||'не удалось';
  }catch(e){document.getElementById('rtFixMeta').textContent='Ошибка: '+e;}
  finally{btn.disabled=false;btn.textContent='MLL правит промпт';}
}
async function rtRun(){
  const btn=document.getElementById('replyTestBtn');
  btn.disabled=true; btn.textContent='Готовлю…';
  document.getElementById('replyTestResult').textContent='…';
  try{
    const r=await fetch(apiPrefix+'/api/reply-test/run',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        model:document.getElementById('replyTestModel').value,
        prompt:document.getElementById('replyTestPrompt').value,
        task:document.getElementById('replyTestTask').value
      })});
    const d=await r.json();
    document.getElementById('replyTestResult').textContent=d.reply||d.error||'—';
    document.getElementById('replyTestMeta').textContent=(d.model||'')+(d.cost_usd?' · $'+d.cost_usd:'');
  }catch(e){document.getElementById('replyTestResult').textContent='Ошибка: '+e;}
  finally{btn.disabled=false;btn.textContent='Проверить';}
}
</script></div></body></html>""" % (
        STYLE, portal_nav.render_nav('reply-test'), order_options, options, prompt, order_json)
