"""Jobsy order execution UI (/execution), separate from the order monitor."""
from portal_nav import NAV_CSS, render_nav

HTML = r"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>JobLock · Исполнение заказов</title><style>
:root{--bg:#0e1116;--card:#161b22;--line:#262c35;--fg:#e6edf3;--mut:#8b949e;--blue:#3b82f6;--green:#22c55e;--red:#ef4444;--amber:#f59e0b}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 -apple-system,Segoe UI,Roboto,Arial,sans-serif}
.wrap{max-width:1200px;margin:auto;padding:16px}h1,h2{margin:0 0 8px}h1{font-size:20px}h2{font-size:16px}.mut{color:var(--mut);font-size:13px}
.card,.form,.chat-panel{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;margin:12px 0}
.grid{display:grid;grid-template-columns:1fr 1fr 130px;gap:10px}.field label{display:block;color:var(--mut);font-size:12px;margin-bottom:4px}
input,select,textarea{width:100%;background:#0b1119;border:1px solid var(--line);border-radius:7px;padding:8px 10px;color:var(--fg);font:inherit}
textarea{min-height:90px;resize:vertical;margin-top:9px}.btn{padding:7px 11px;border:1px solid var(--line);border-radius:7px;background:#10151c;color:var(--fg);cursor:pointer;margin:4px 4px 0 0}.btn.primary{background:var(--blue);border-color:var(--blue)}.btn.green{background:var(--green);color:#07120a}
.table-wrap{overflow:auto}table{width:100%;border-collapse:collapse;background:var(--card)}th,td{padding:8px 10px;text-align:left;border-bottom:1px solid var(--line);font-size:13px}th{color:var(--mut);font-size:11px;text-transform:uppercase}.pill{display:inline-block;padding:2px 8px;border:1px solid var(--line);border-radius:99px;font-size:12px}.pill.new,.pill.needinfo{color:var(--amber)}.pill.assigned{color:#7fb0ff}.pill.running,.pill.done{color:#5ee08d}.pill.failed,.pill.blocked{color:#ff8a8a}
.chat-panel[hidden]{display:none}.chat-log{height:240px;overflow:auto;padding:10px;background:#0b1119;border:1px solid var(--line);border-radius:8px;white-space:pre-wrap}.chat-row{padding:6px 0;border-bottom:1px solid #232a34}.chat-row b{color:#9fb4d0}.composer{display:flex;gap:8px;margin-top:8px}.composer input{flex:1}.error{color:#ff8a8a}.empty{text-align:center;color:var(--mut);padding:22px}.detail-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:10px 0}.stage-list,.artifact-list{padding:10px;background:#0b1119;border:1px solid var(--line);border-radius:8px}.stage{padding:5px 0;border-bottom:1px solid #222a35}.stage:last-child{border-bottom:0}.stage.done{color:#5ee08d}.stage.waiting{color:var(--amber)}.stage.failed{color:#ff8a8a}.artifact-list a{color:#7fb0ff;display:block;margin-top:5px}.order-row{cursor:pointer}.order-row:hover{background:#1b2532}#chat-context{white-space:pre-wrap;margin:8px 0;padding:8px;background:#0b1119;border:1px solid var(--line);border-radius:8px}@media(max-width:700px){.detail-grid{grid-template-columns:1fr}}
""" + NAV_CSS + r"""
@media(max-width:700px){.grid{grid-template-columns:1fr}}
</style></head><body><main class="wrap">
<!-- NAV -->
<h1>Исполнение заказов</h1><div id="summary" class="mut">Загрузка…</div>
<section class="form"><h2>Создать заказ и назначить шаблон</h2>
<div class="grid"><div class="field"><label for="title">Название</label><input id="title" placeholder="Название заказа"></div>
<div class="field"><label for="template">Шаблон агента</label><select id="template"><option value="">Загрузка…</option></select></div>
<div class="field"><label for="price">Цена ₽</label><input id="price" type="number" min="0" value="0"></div></div>
<label class="field"><span class="mut">Описание работы</span><textarea id="description" placeholder="Контекст и требования для агента"></textarea></label>
<button id="create" class="btn primary" type="button">Создать и назначить</button><span id="form-status" class="mut"></span></section>
<section class="chat-panel" id="chat-panel" hidden><h2 id="chat-title">Чат заказа</h2><div class="mut" id="chat-meta"></div><div id="chat-context"></div><div class="detail-grid"><div><h3>Выполненные этапы / события</h3><div id="stage-list" class="stage-list">Выберите заказ</div></div><div><h3>Файлы результата</h3><div id="artifact-list" class="artifact-list">Файлов пока нет</div></div></div><div class="chat-log" id="chat-log"></div>
<div class="composer"><input id="message" placeholder="Сообщение агенту…"><button id="send" class="btn" type="button">Отправить</button><button id="start" class="btn green" type="button">Запустить агента</button></div></section>
<section><h2>Заказы исполнения</h2><div class="table-wrap"><table><thead><tr><th>Номер</th><th>Название</th><th>Шаблон</th><th>Статус</th><th>Действия</th></tr></thead><tbody id="orders"><tr><td colspan="5" class="empty">Загрузка…</td></tr></tbody></table></div></section>
</main><script>
const API_PREFIX=location.pathname.startsWith('/portal/')?'/portal/':'/';
const endpoint=p=>API_PREFIX+(String(p).startsWith('/')?String(p).slice(1):String(p));
const esc=v=>String(v??'').replace(/[&<>\"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;'}[c]));
let TEMPLATES=[];let ORDERS=[];let CURRENT=null;let EVENT_TIMER=null;let SEEN=new Set();let CURRENT_DETAIL=null;let DEEP_LINK_HANDLED=false;
async function jsonRequest(path,options={}){const r=await fetch(endpoint(path),{cache:'no-store',...options});const d=await r.json().catch(()=>({}));if(!r.ok)throw Error(d.detail||d.error||('HTTP '+r.status));return d}
async function loadTemplates(){const select=document.getElementById('template');try{const d=await jsonRequest('jobsy/api/templates');TEMPLATES=d.templates||[];select.innerHTML=TEMPLATES.map(t=>'<option value="'+esc(t.slug)+'">'+esc(t.title||t.slug)+'</option>').join('');if(!TEMPLATES.length)select.innerHTML='<option value="">Нет шаблонов</option>'}catch(e){select.innerHTML='<option value="">Ошибка загрузки</option>';document.getElementById('form-status').textContent=e.message}}
function renderOrders(){
 const body=document.getElementById('orders');
 document.getElementById('summary').textContent='Заказов исполнения: '+ORDERS.length+' · Jobsy';
 if(!ORDERS.length){body.innerHTML='<tr><td colspan="5" class="empty">Заказов пока нет</td></tr>';return}
 body.innerHTML=ORDERS.map(o=>{
  let buttons='';
  if(o.status==='new')buttons+='<button class="btn" data-action="assign" data-number="'+esc(o.number)+'">Назначить</button>';
  if(o.status==='assigned')buttons+='<button class="btn green" data-action="start" data-number="'+esc(o.number)+'">Запустить</button>';
  if(['assigned','running','done','failed','needinfo','blocked'].includes(o.status))buttons+='<button class="btn" data-action="chat" data-number="'+esc(o.number)+'" data-title="'+esc(o.title||o.number)+'" data-template="'+esc(o.template||o.slug)+'">Чат</button>';
  return '<tr class="order-row" tabindex="0" data-open-order="'+esc(o.number)+'"><td class="mono">'+esc(o.number)+'</td><td>'+esc(o.title||'')+'</td><td>'+esc(o.template||o.slug||'—')+'</td><td><span class="pill '+esc(o.status||'new')+'">'+esc(o.status||'new')+'</span></td><td>'+buttons+'</td></tr>';
 }).join('');
}
async function loadOrders(){try{const d=await jsonRequest('jobsy/api/orders');ORDERS=d.orders||[];renderOrders();if(!DEEP_LINK_HANDLED){const n=new URLSearchParams(location.search).get('order');if(n){DEEP_LINK_HANDLED=true;const o=ORDERS.find(x=>String(x.number)===String(n));openChat(n,o?.title||n,o?.template||o?.slug||'',false)}}}catch(e){document.getElementById('summary').textContent='Ошибка загрузки Jobsy: '+e.message}}
async function createOrder(){const title=document.getElementById('title').value.trim(),slug=document.getElementById('template').value,description=document.getElementById('description').value.trim(),price=Number(document.getElementById('price').value||0),status=document.getElementById('form-status');if(!title||!slug){status.textContent='Укажите название и шаблон';return}status.textContent='Создаю…';try{const d=await jsonRequest('jobsy/api/orders',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({slug,title,description,price_rub:price})});const number=d.order.number;await jsonRequest('jobsy/api/orders/'+encodeURIComponent(number)+'/assign',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({agent_id:slug,agent_name:(TEMPLATES.find(t=>t.slug===slug)||{}).title||slug})});status.textContent='Создано и назначено: '+number;document.getElementById('title').value='';document.getElementById('description').value='';await loadOrders()}catch(e){status.textContent='Ошибка: '+e.message}}
async function assignOrder(number){const slug=prompt('Slug шаблона: '+TEMPLATES.map(t=>t.slug).join(', '));if(!slug)return;try{await jsonRequest('jobsy/api/orders/'+encodeURIComponent(number)+'/assign',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({agent_id:slug,agent_name:slug})});await loadOrders()}catch(e){alert('Ошибка назначения: '+e.message)}}
async function startOrder(number){try{await jsonRequest('jobsy/api/orders/'+encodeURIComponent(number)+'/start',{method:'POST'});await loadOrders()}catch(e){alert('Запуск: '+e.message);await loadOrders()}}
function addMessage(role,text,time='',key=''){
 if(!text)return;
 const stable=key||[role,time,text].join('|');
 if(SEEN.has(stable))return;
 SEEN.add(stable);
 const log=document.getElementById('chat-log'),row=document.createElement('div');
 row.className='chat-row';
 const who=document.createElement('b');who.textContent=role==='user'?'Вы: ':role==='tool'?'Этап: ':'Агент: ';
 const content=document.createElement('span');content.textContent=text;row.append(who,content);
 if(time){const stamp=document.createElement('small');stamp.className='mut';stamp.textContent=' '+time;row.append(stamp)}
 log.append(row);log.scrollTop=log.scrollHeight;
}
function renderOrderDetails(data){
 CURRENT_DETAIL=data||{};
 const order=CURRENT_DETAIL.order||{},events=CURRENT_DETAIL.events||[];
 document.getElementById('chat-meta').textContent=(order.template||order.slug||CURRENT.slug||'')+' · '+(order.status||'')+' · '+order.number;
 const last=events.length?events[events.length-1]:null;
 document.getElementById('chat-context').textContent=['Статус: '+(order.status||'—'),order.error?'Ошибка/на чём остановился: '+order.error:(last?'Последнее событие: '+(last.label||last.event_type)+' · '+(last.created_at||''):'Событий выполнения пока нет'),'Контекст заказа: '+(order.description||'не задан')].join('\n\n');
 const stages=[];
 if(order.created_at)stages.push({name:'Заказ создан',state:'done',time:order.created_at});
 if(order.assigned_at)stages.push({name:'Шаблон назначен: '+(order.template||order.slug||order.agent_id),state:'done',time:order.assigned_at});
 if(order.started_at)stages.push({name:'Сессия агента запущена',state:'done',time:order.started_at});
 for(const ev of events){
   if(ev.event_type==='runtime.started')stages.push({name:ev.label||'Агент начал работу',state:'done',time:ev.created_at});
   else if(ev.event_type==='runtime.tool')stages.push({name:'Инструмент: '+(ev.label||ev.data?.tool||'вызов'),state:'',time:ev.created_at});
   else if(ev.event_type==='runtime.waiting')stages.push({name:ev.label||'Агент ожидает уточнение',state:'waiting',time:ev.created_at});
   else if(ev.event_type==='job.completed')stages.push({name:ev.label||'Результат готов',state:'done',time:ev.created_at});
   else if(ev.event_type==='job.failed')stages.push({name:ev.label||'Ошибка выполнения',state:'failed',time:ev.created_at});
 }
 if(order.error&&!events.some(e=>e.event_type==='job.failed'))stages.push({name:'Ошибка: '+order.error,state:'failed',time:order.updated_at});
 document.getElementById('stage-list').innerHTML=stages.map(s=>'<div class="stage '+s.state+'">'+esc(s.name)+'<div class="mut">'+esc(s.time||'')+'</div></div>').join('')||'<div class="mut">Этапов пока нет</div>';
 const artifacts=CURRENT_DETAIL.artifacts||[];
 document.getElementById('artifact-list').innerHTML=artifacts.map(a=>'<a href="'+esc(endpoint('jobsy/api/orders/'+encodeURIComponent(order.number)+'/artifacts/'+encodeURIComponent(a.artifact_id)))+'" target="_blank" rel="noopener">'+esc(a.filename||a.artifact_id)+' · '+esc(a.size_bytes||0)+' bytes</a>').join('')||'<span class="mut">Файлов результата пока нет</span>';
 const transcript=Array.isArray(CURRENT_DETAIL.messages)?CURRENT_DETAIL.messages:[];
 const transcriptText=new Set();
 for(const m of transcript){
   if(m.role==='system'||m.role==='developer')continue;
   const text=typeof m.content==='string'?m.content:JSON.stringify(m.content||'');
   const role=m.role==='user'?'user':m.role==='tool'?'tool':'agent';
   if(role==='agent')transcriptText.add(text);
   addMessage(role,text,m.created_at,m.id?'transcript:'+m.id:'transcript:'+role+':'+(m.created_at||'')+':'+text);
 }
 for(const ev of events){
   const key=ev.id?'event:'+ev.id:'';
   if(ev.event_type==='runtime.text'&&ev.data?.text&&!transcriptText.has(ev.data.text))addMessage('agent',ev.data.text,ev.created_at,key);
   else if(ev.event_type==='runtime.tool')addMessage('tool',ev.label||ev.data?.tool||'вызов инструмента',ev.created_at,key);
   else if(ev.event_type==='runtime.waiting'||ev.event_type==='job.completed'||ev.event_type==='job.failed')addMessage('agent',ev.label||ev.event_type,ev.created_at,key);
 }
}
async function refreshChat(){
 if(!CURRENT)return;
 try{const detail=await jsonRequest('jobsy/api/orders/'+encodeURIComponent(CURRENT.number));renderOrderDetails(detail)}
 catch(e){document.getElementById('stage-list').textContent='Не удалось загрузить историю: '+e.message}
}
async function openChat(number,title,slug,updateUrl=true){
 if(EVENT_TIMER)clearInterval(EVENT_TIMER);
 if(updateUrl){const u=new URL(location.href);u.searchParams.set('order',number);history.pushState({},'',u)}
 CURRENT={number,title,slug};SEEN=new Set();LAST_AGENT_TEXT='';
 document.getElementById('chat-panel').hidden=false;
 document.getElementById('chat-title').textContent=title||number;
 document.getElementById('chat-meta').textContent=(slug||'')+' · '+number;
 document.getElementById('chat-log').replaceChildren();
 document.getElementById('stage-list').textContent='Загружаю этапы…';
 document.getElementById('artifact-list').textContent='Загружаю файлы…';
 await refreshChat();EVENT_TIMER=setInterval(refreshChat,5000);
}
document.getElementById('orders').addEventListener('click',e=>{const b=e.target.closest('button[data-action]');if(b){const n=b.dataset.number;if(b.dataset.action==='assign')assignOrder(n);else if(b.dataset.action==='start')startOrder(n);else if(b.dataset.action==='chat')openChat(n,b.dataset.title,b.dataset.template);return}const row=e.target.closest('tr[data-open-order]');if(row){const o=ORDERS.find(x=>String(x.number)===String(row.dataset.openOrder));openChat(row.dataset.openOrder,o?.title||row.dataset.openOrder,o?.template||o?.slug||'')}});
document.getElementById('orders').addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.matches('tr[data-open-order]')){const n=e.target.dataset.openOrder,o=ORDERS.find(x=>String(x.number)===String(n));openChat(n,o?.title||n,o?.template||o?.slug||'')}});
window.addEventListener('popstate',()=>{const n=new URLSearchParams(location.search).get('order');if(!n){if(EVENT_TIMER)clearInterval(EVENT_TIMER);CURRENT=null;document.getElementById('chat-panel').hidden=true;return}const o=ORDERS.find(x=>String(x.number)===String(n));openChat(n,o?.title||n,o?.template||o?.slug||'',false)});
document.getElementById('create').addEventListener('click',createOrder);
document.getElementById('start').addEventListener('click',()=>{if(CURRENT)startOrder(CURRENT.number)});
document.getElementById('send').addEventListener('click',async()=>{if(!CURRENT)return;const i=document.getElementById('message'),text=i.value.trim();if(!text)return;i.value='';addMessage('user',text);try{await jsonRequest('jobsy/api/orders/'+encodeURIComponent(CURRENT.number)+'/message',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({text})})}catch(e){addMessage('agent','Ошибка отправки: '+e.message)}});

loadTemplates();loadOrders();setInterval(loadOrders,30000);
</script></body></html>
"""


def page() -> str:
    return HTML.replace("<!-- NAV -->", render_nav("execution"))
