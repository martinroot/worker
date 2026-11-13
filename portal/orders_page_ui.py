"""Marketplace-order monitor with an explicit, idempotent Jobsy chat assignment."""
from portal_nav import NAV_CSS, render_nav

HTML = r"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>JobLock · Заказы</title><style>
:root{--bg:#0e1116;--card:#161b22;--line:#262c35;--fg:#e6edf3;--mut:#8b949e;--blue:#3b82f6;--green:#22c55e;--red:#ef4444;--amber:#f59e0b}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 -apple-system,Segoe UI,Roboto,Arial,sans-serif}.wrap{max-width:1400px;margin:auto;padding:16px}h1{font-size:20px;margin:0 0 8px}h2{font-size:17px;margin:0 0 10px}small,.mut{color:var(--mut);font-size:12px}
.tabs{display:flex;gap:7px;flex-wrap:wrap;margin:10px 0}.tab,.btn{padding:7px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg);cursor:pointer}.tab.on,.btn.primary{background:var(--blue);border-color:var(--blue)}.btn.green{background:var(--green);color:#06130a}.btn:disabled{opacity:.5;cursor:not-allowed}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line)}th,td{padding:8px 10px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top;font-size:13px}th{color:var(--mut);font-size:11px;text-transform:uppercase;background:#12171e;position:sticky;top:0}.num{font-variant-numeric:tabular-nums;white-space:nowrap}.num a{color:var(--fg);text-decoration:none}.pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;border:1px solid var(--line)}.pill.blue{color:#7fb0ff}.pill.green{color:#5ee08d}.pill.red{color:#ff8a8a}.pill.grey{color:#a9b1ba}.pill.amber{color:#f7bf55}.stages,.tz{color:var(--mut);font-size:12px;white-space:pre-wrap;word-break:break-word}.assign-state{display:block;margin-top:4px;color:var(--mut);font-size:11px}.empty{text-align:center;color:var(--mut);padding:24px}
.overlay{display:none;position:fixed;inset:0;background:#000b;z-index:10;padding:20px;overflow:auto}.overlay.on{display:block}.sheet{max-width:800px;margin:4vh auto;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px}.sheet pre{white-space:pre-wrap;max-height:70vh;overflow:auto}.field{margin:10px 0}.field label{display:block;color:var(--mut);font-size:12px;margin-bottom:4px}.field input,.field select,.field textarea{width:100%;background:#0b1119;border:1px solid var(--line);border-radius:7px;padding:9px;color:var(--fg);font:inherit}.field textarea{min-height:180px;resize:vertical}.actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}.error{color:#ff8a8a}
""" + NAV_CSS + r"""
@media(max-width:850px){table,thead,tbody,tr,td{display:block}thead{display:none}td{border:0;padding:6px 8px}td:before{content:attr(data-label);display:block;color:var(--mut);font-size:10px;text-transform:uppercase}.sheet{margin:0 auto}}
</style></head><body><main class="wrap">
<!-- NAV -->
<h1>Заказы <small id="summary">загружаю…</small></h1><div class="mut" id="bot-summary"></div><div class="tabs" id="filters"></div>
<table><thead><tr><th>Заказ</th><th>Статус</th><th>Что происходит</th><th>Работа / чат</th><th>Сообщения</th></tr></thead><tbody id="rows"><tr><td colspan="5" class="empty">Загрузка…</td></tr></tbody></table>
<div class="overlay" id="log-overlay"><section class="sheet"><h2 id="log-title">Лог заказа</h2><pre id="log-body">Загрузка…</pre><a id="log-download" href="#">Скачать .md</a> <button id="close-log" class="btn" type="button">Закрыть</button></section></div>
<div class="overlay" id="assign-overlay"><section class="sheet"><h2>Назначить чат исполнения</h2><p id="assign-meta" class="mut"></p><div class="field"><label for="assign-title">Название чата</label><input id="assign-title"></div><div class="field"><label for="assign-template">Обученный шаблон</label><select id="assign-template"></select></div><div class="field"><label for="assign-description">Полный контекст задания</label><textarea id="assign-description" placeholder="Проверьте и дополните ТЗ перед назначением. Без полного контекста чат создавать нельзя."></textarea></div><div id="assign-error" class="error"></div><div class="actions"><button id="confirm-assign" class="btn primary" type="button">Назначить чат</button><button id="cancel-assign" class="btn" type="button">Отмена</button></div></section></div>
</main><script>
const PREFIX=location.pathname.startsWith('/portal/')?'/portal/':'/';
const endpoint=p=>PREFIX+(String(p).startsWith('/')?String(p).slice(1):String(p));
const esc=v=>String(v??'').replace(/[&<>\"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;'}[c]));
let FILTER='__all__',PORTAL_ORDERS=[],JOBSY_ORDERS=[],TEMPLATES=[],ASSIGNING=null;
const COLORS={blue:'blue',green:'green',red:'red',grey:'grey'};
async function jsonGet(path){const r=await fetch(endpoint(path),{cache:'no-store'});const d=await r.json();if(!r.ok)throw Error(d.detail||d.error||('HTTP '+r.status));return d}
async function jsonSend(path,data){const r=await fetch(endpoint(path),{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(data)});const d=await r.json().catch(()=>({}));if(!r.ok)throw Error(d.detail||d.error||('HTTP '+r.status));return d}
function jobsyFor(o){return JOBSY_ORDERS.find(x=>String((x.metadata||{}).portal_order_number||'')===String(o.number))}
function render(data){
 const c=data.counters||{},options=[['__all__','Все',data.count||0],['in_work','В работе',c.in_work||0],['queued','В очереди',c.queued||0],['submitted','Сдан',c.submitted||0],['removed','Отменён',c.removed||0],['unknown','Не сверено',c.unknown||0]];
 document.getElementById('filters').innerHTML=options.map(([k,n,v])=>'<button type="button" class="tab '+(FILTER===k?'on':'')+'" data-filter="'+k+'">'+n+' <b>'+v+'</b></button>').join('');
 const rows=(data.orders||[]).filter(o=>FILTER==='__all__'||o.exchange===FILTER);
 document.getElementById('rows').innerHTML=rows.length?rows.map(o=>{
  const ref=o.url?'<a target="_blank" rel="noopener" href="'+esc(o.url)+'">'+esc(o.wid||o.number)+'</a>':esc(o.wid||o.number);
  const color=COLORS[o['цвет']]||'grey',message=o.note||o.event||'—';
  const live=o.wz_at?'<div class="mut">'+esc(o.wz_at)+(o.wz_error?' · ⚠ '+esc(o.wz_error):'')+'</div>':'';
  const stages=(o.stages||[]).length?'<div class="stages">'+esc(o.stages.join(' → '))+'</div>':'';
  const chat=jobsyFor(o);
  const button=chat?'<button class="btn green" type="button" data-chat="'+esc(chat.number)+'">Открыть чат</button><span class="assign-state">'+esc(chat.slug)+' · '+esc(chat.status)+'</span>':'<button class="btn primary" type="button" data-assign="'+esc(o.number)+'">Назначить чат</button>';
  return '<tr><td data-label="Заказ" class="num">'+ref+'<div class="mut">'+esc(o.title||('Заказ '+(o.wid||o.number)))+'</div></td>'+
   '<td data-label="Статус"><span class="pill '+color+'">'+esc(o.exchange_ru||'—')+'</span><div class="mut">этап: '+esc(o.state_ru||'—')+'</div></td>'+
   '<td data-label="Что происходит">'+esc(message)+live+'</td><td data-label="Работа / чат">'+stages+(o.wid?'<button type="button" class="btn" data-log="'+encodeURIComponent(o.wid)+'">Лог по шагам</button>':'')+button+'</td>'+
   '<td data-label="Сообщения">'+(o.messages==null?'—':'💬 '+o.messages)+'<div class="mut">'+esc(o.event_at||'')+'</div></td></tr>';
 }).join(''):'<tr><td colspan="5" class="empty">Нет заказов для выбранного фильтра</td></tr>';
 document.getElementById('summary').textContent=(data.count||0)+' записей · кэш Workzilla: '+(data.cache_size||0);
}
async function loadOrders(){
 let portal;
 try{portal=await jsonGet('api/orders');PORTAL_ORDERS=portal.orders||[]}catch(e){document.getElementById('summary').textContent='ошибка загрузки заказов: '+e.message;return}
 try{const [jobs,templates]=await Promise.all([jsonGet('jobsy/api/orders'),jsonGet('jobsy/api/templates')]);JOBSY_ORDERS=jobs.orders||[];TEMPLATES=templates.templates||[];document.getElementById('bot-summary').textContent='Jobsy: '+JOBSY_ORDERS.length+' чатов · обученных шаблонов: '+TEMPLATES.length}
 catch(e){JOBSY_ORDERS=[];TEMPLATES=[];document.getElementById('bot-summary').textContent='Jobsy недоступен: '+e.message}
 render(portal);
}
async function openAssign(sourceNumber){
 ASSIGNING=PORTAL_ORDERS.find(o=>String(o.number)===String(sourceNumber));if(!ASSIGNING)return;
 const selected=ASSIGNING,existing=jobsyFor(selected),select=document.getElementById('assign-template');
 select.innerHTML=TEMPLATES.map(t=>'<option value="'+esc(t.slug)+'">'+esc(t.title||t.slug)+' · v'+esc(t.version||1)+'</option>').join('')||'<option value="">Нет обученных шаблонов</option>';
 if(existing)select.value=existing.slug||existing.template;
 document.getElementById('assign-title').value=selected.title||('Заказ Workzilla '+(selected.wid||selected.number));
 document.getElementById('assign-description').value=selected.tz||'';
 document.getElementById('assign-meta').textContent='Источник: '+(selected.wid||selected.number)+' · статус '+(selected.exchange_ru||'неизвестен')+'. Чат создаётся без автоматического запуска агента.';
 document.getElementById('assign-error').textContent='';document.getElementById('assign-overlay').classList.add('on');
 if(selected.wid){try{const context=await jsonGet('api/orders/'+encodeURIComponent(selected.wid)+'/context');if(ASSIGNING===selected){if(context.title)document.getElementById('assign-title').value=context.title;document.getElementById('assign-description').value=context.description||selected.tz||'';ASSIGNING.url=context.url||selected.url||''}}catch(e){document.getElementById('assign-meta').textContent+=' Полное ТЗ из кэша не загрузилось; заполните поле вручную.'}}
}
async function confirmAssign(){
 if(!ASSIGNING)return;
 const description=document.getElementById('assign-description').value.trim(),slug=document.getElementById('assign-template').value,title=document.getElementById('assign-title').value.trim(),error=document.getElementById('assign-error');
 if(!description){error.textContent='Введите полный контекст задания до назначения.';return}
 if(!slug){error.textContent='Нет обученного шаблона для назначения.';return}
 error.textContent='Назначаю…';
 try{const d=await jsonSend('jobsy/api/portal-orders/assign',{source_number:ASSIGNING.number,wid:ASSIGNING.wid||'',url:ASSIGNING.url||'',slug,title,description,price_rub:0});document.getElementById('assign-overlay').classList.remove('on');location.href=endpoint('execution?order='+encodeURIComponent(d.order.number))}
 catch(e){error.textContent='Не назначено: '+e.message}
}
async function openLog(target){const box=document.getElementById('log-overlay');box.classList.add('on');document.getElementById('log-title').textContent='Лог заказа '+target;document.getElementById('log-body').textContent='Загрузка…';document.getElementById('log-download').href=endpoint('api/orders/'+target+'/log?fmt=md');try{const r=await fetch(endpoint('api/orders/'+target+'/log'),{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);document.getElementById('log-body').textContent=JSON.stringify(await r.json(),null,2)}catch(e){document.getElementById('log-body').textContent='Ошибка: '+e.message}}
document.getElementById('filters').addEventListener('click',e=>{const b=e.target.closest('button[data-filter]');if(!b)return;FILTER=b.dataset.filter;jsonGet('api/orders').then(render)});
document.getElementById('rows').addEventListener('click',e=>{const a=e.target.closest('[data-assign]'),c=e.target.closest('[data-chat]'),l=e.target.closest('[data-log]');if(a){openAssign(a.dataset.assign);return}if(c){location.href=endpoint('execution?order='+encodeURIComponent(c.dataset.chat));return}if(l)openLog(decodeURIComponent(l.dataset.log))});
document.getElementById('confirm-assign').addEventListener('click',confirmAssign);document.getElementById('cancel-assign').addEventListener('click',()=>document.getElementById('assign-overlay').classList.remove('on'));document.getElementById('close-log').addEventListener('click',()=>document.getElementById('log-overlay').classList.remove('on'));
loadOrders();setInterval(loadOrders,30000);
</script></body></html>
"""


def page() -> str:
    return HTML.replace("<!-- NAV -->", render_nav("orders"))
