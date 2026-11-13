"""Phase-oriented LOG UI backed by the live review registry and Control v3."""

PAGE = r'''<!doctype html>
<html lang="ru"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>JobLock · Log v2 — ЛОГ фаз</title>
<style>
:root{color-scheme:dark;--bg:#0b1020;--panel:#141c30;--line:#293650;--txt:#e7edf7;--muted:#97a8c0;--green:#57d5a5;--yellow:#efc46b;--red:#ff7b86}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font:14px/1.45 system-ui,Segoe UI,sans-serif}
header{padding:12px 18px;background:#101a2c;border-bottom:1px solid var(--line);display:flex;gap:10px;align-items:center;flex-wrap:wrap}
h1{font-size:19px;margin:0}.pill{border:1px solid var(--line);border-radius:99px;padding:4px 10px;color:var(--muted)}
main{max-width:1500px;margin:auto;padding:14px}button,select{font:inherit;color:var(--txt);background:#101a2b;border:1px solid #34445f;border-radius:7px;padding:8px 10px}
button{cursor:pointer}button.primary{background:#155a4b;border-color:#258b70}button:disabled{opacity:.45;cursor:not-allowed}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:13px;margin:10px 0}.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.space{flex:1}
#phases{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:12px 0}.phase{padding:12px;border:1px solid var(--line);border-radius:9px;background:#101a2b;cursor:pointer}.phase.current{border-color:var(--green);box-shadow:0 0 0 1px var(--green)}.phase.selected{background:#1b2c42}.phase b{display:block;font-size:13px}.phase small{color:var(--muted)}
select{min-width:220px;max-width:100%}.detail{color:var(--muted);margin-top:8px}.note{color:var(--muted);font-size:12px}.warning{color:var(--yellow)}.error{color:var(--red)}.ok{color:var(--green)}
#message{min-height:1.5em;margin:5px 0}.chain{max-height:45vh;overflow:auto}.event{border-left:2px solid var(--green);padding:7px 10px;margin:8px 0;background:#101a2b;border-radius:0 6px 6px 0}.event summary{cursor:pointer}.event pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:28vh;overflow:auto;color:#cad5e5}
.tabs{display:flex;gap:8px;padding:10px 14px;background:#0e1727;border-bottom:1px solid var(--line)}.tab-btn.active{border-color:var(--green);color:var(--green)}.tab-pane[hidden]{display:none}
.table-wrap{overflow:auto;max-height:75vh;border:1px solid var(--line);border-radius:8px}table{width:100%;border-collapse:collapse;min-width:900px}th,td{text-align:left;border-bottom:1px solid var(--line);padding:8px 10px;vertical-align:top}th{position:sticky;top:0;background:#1b2940;z-index:1;color:#d6e3f7}td.desc{max-width:720px;white-space:pre-wrap;overflow-wrap:anywhere}tr.error td{color:#ff9ba3}
@media(max-width:850px){#phases{grid-template-columns:repeat(2,1fr)}header{position:static}}
</style></head>
<body>
<header><h1>ЕДИНЫЙ ЛОГ СИСТЕМЫ</h1>
<span id="contourState" class="pill">Новый контур: проверяю…</span>
<span id="queueState" class="pill">LIVE очередь: —</span>
<button id="contourToggle" class="primary">Стоп</button></header>
<nav class="tabs" aria-label="Разделы лога">
<button class="tab-btn active" data-tab="system">Единый лог системы</button>
<button class="tab-btn" data-tab="phases">Фазы / DEBUG</button>
</nav>
<main>
<section id="tab-system" class="tab-pane">
<div class="panel"><div class="row"><strong>ЕДИНЫЙ ЛОГ СИСТЕМЫ</strong><span class="space"></span><span id="systemMeta" class="note">Загружаю события…</span></div>
<div class="table-wrap"><table><thead><tr><th>Время</th><th>Фаза</th><th>Заказ</th><th>Скилл</th><th>Инструмент</th><th>Описание</th></tr></thead>
<tbody id="systemRows"><tr><td colspan="6">События загружаются…</td></tr></tbody></table></div></div>
</section>
<section id="tab-phases" class="tab-pane" hidden>
<section class="panel"><div class="row"><strong>Фазы и выборочная проверка</strong><span id="phaseBadge" class="pill">фаза: —</span><span id="pauseBadge" class="pill">пауза: —</span><span id="focusBadge" class="pill">фокус: —</span><span class="space"></span><span id="phaseReason" class="note"></span></div><div id="phases"></div>
<div class="row"><label for="orderSelect">Заказ</label><select id="orderSelect"></select><span id="orderInfo" class="detail"></span></div>
<div class="row" style="margin-top:10px"><button id="switchPhase">Переключить систему на выбранную фазу</button><button id="runPhase" class="primary">Выполнить один шаг фазы</button><span id="runMode" class="pill">LIVE · ручной шаг</span></div>
<div id="phaseHelp" class="note">Один запуск продвигается ровно на один выбранный этап; следующая фаза сама не стартует.</div>
</section>
<section class="panel"><div class="row"><strong>Журнал выбранного заказа</strong><span class="space"></span><label for="runs">Прогоны</label><select id="runs"></select></div><div id="message"></div><div id="traceHead" class="note">Выберите заказ и фазу.</div><div id="chain" class="chain"></div></section>
</section>
</main>
<script>
(()=>{'use strict';
const API='api/log/isolated/';const $=id=>document.getElementById(id);
const PHASES=[['search','1 · ПОИСК ЗАКАЗА'],['chat','2 · ОБЩЕНИЕ'],['execute','3 · ВЫПОЛНЕНИЕ'],['submit','4 · СДАЧА']];
const S={live:null,orders:[],runs:[],phase:'chat',selectedPhase:'',target:'',busy:false,activeTab:'system',contour:null,contourBusy:false};
const say=(t,c='')=>{$('message').className=c;$('message').textContent=t||''};
const idem=()=>crypto.randomUUID?crypto.randomUUID():`${Date.now()}-${Math.random()}`;
async function request(path,method='GET',body,key){const h={};if(body!==undefined)h['Content-Type']='application/json';if(key)h['Idempotency-Key']=key;const r=await fetch(API+path,{method,headers:h,body:body===undefined?undefined:JSON.stringify(body),cache:'no-store'});let d={};try{d=await r.json()}catch{}if(!r.ok||d.ok===false)throw new Error(d.error||`HTTP ${r.status}`);return d;}
async function loadSystem(){
 const body=$('systemRows');try{const r=await fetch('api/log/system?limit=500',{cache:'no-store'});if(!r.ok)throw new Error(`HTTP ${r.status}`);const d=await r.json();if(d.ok===false)throw new Error(d.error||'Ошибка API');body.replaceChildren();const events=d.events||[];if(!events.length){const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=6;td.textContent='Событий пока нет';tr.appendChild(td);body.appendChild(tr);}for(const e of events){const tr=document.createElement('tr');if((e.description||'').startsWith('ОШИБКА'))tr.className='error';for(const k of ['time','phase','order','skill','tool','description']){const td=document.createElement('td');td.textContent=e[k]||'—';if(k==='description')td.className='desc';tr.appendChild(td);}body.appendChild(tr);}$('systemMeta').textContent=`${events.length} событий · только новый контур · обновлено ${new Date().toLocaleTimeString()}`;}catch(e){body.replaceChildren();const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=6;td.textContent=`Не удалось загрузить системный лог: ${e.message}`;tr.appendChild(td);body.appendChild(tr);$('systemMeta').textContent='Ошибка загрузки';}}
async function loadContourState(){const r=await fetch('api/log/system/state',{cache:'no-store'});if(!r.ok)throw new Error(`State HTTP ${r.status}`);const d=await r.json();if(d.ok===false)throw new Error(d.error||'State read failed');S.contour=d;$('contourState').textContent=d.running?'Новый контур: РАБОТАЕТ':'Новый контур: ОСТАНОВЛЕН';$('queueState').textContent=`LIVE очередь: ${d.queued_live} · выполняется: ${d.running_live} · на проверке: ${d.blocked_live}`;$('contourToggle').textContent=d.running?'Стоп':'Старт';$('contourToggle').className=d.running?'':'primary';$('contourToggle').disabled=S.contourBusy;return d;}
async function toggleContour(){if(S.contourBusy)return;try{const state=S.contour||await loadContourState(),running=!state.running;const warning=running?`Запустить только новый контур? LIVE-очередь: ${state.queued_live}. Поставленные LIVE-запуски начнут выполняться.`:`Остановить только новый контур? Активных LIVE-запусков: ${state.running_live}; текущий шаг может быть прерван.`;if(!confirm(warning))return;S.contourBusy=true;$('contourToggle').disabled=true;$('contourState').textContent=running?'Новый контур: запускаю…':'Новый контур: останавливаю…';const r=await fetch('api/log/system/contour',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({running,confirm:true})});const d=await r.json();if(!r.ok||d.ok===false)throw new Error(d.error||`HTTP ${r.status}`);S.contour=d;$('contourState').textContent=d.running?'Новый контур: РАБОТАЕТ':'Новый контур: ОСТАНОВЛЕН';$('queueState').textContent=`LIVE очередь: ${d.queued_live} · выполняется: ${d.running_live} · на проверке: ${d.blocked_live}`;$('contourToggle').textContent=d.running?'Стоп':'Старт';await loadSystem();}catch(e){$('contourState').textContent=`Ошибка: ${e.message}`;}finally{S.contourBusy=false;$('contourToggle').disabled=false;}}
async function setTab(name){S.activeTab=name;document.querySelectorAll('.tab-btn').forEach(b=>b.classList.toggle('active',b.dataset.tab===name));document.querySelectorAll('.tab-pane').forEach(p=>p.hidden=p.id!==`tab-${name}`);if(name==='system'){try{await loadContourState();await loadSystem();}catch(e){$('contourState').textContent=`Ошибка: ${e.message}`;}return;}try{await getLive();await getOrders();await refreshRuns();}catch(e){say(e.message,'error');}}
async function getLive(){const r=await fetch('api/log/live',{cache:'no-store'});if(!r.ok)throw new Error(`status API HTTP ${r.status}`);S.live=await r.json();const g=S.live['глобальный']||{};S.phase=g['режим']||'chat';S.target=String(g['фокус']||'');if(!S.selectedPhase)S.selectedPhase=S.phase;$('phaseBadge').textContent=`текущая фаза: ${PHASES.find(x=>x[0]===S.phase)?.[1]||S.phase}`;$('pauseBadge').textContent=`автоконтур: ${S.live.пауза?'ПАУЗА':'АКТИВЕН'}`;$('focusBadge').textContent=`фокус: ${S.target||'—'}`;$('phaseReason').textContent=g['описание_режима']||'';renderPhases();}
async function getOrders(){const d=await request('orders');S.orders=d.orders||[];const sel=$('orderSelect'),keep=sel.value;sel.replaceChildren();for(const x of S.orders){const o=document.createElement('option');o.value=x.target;o.textContent=`${x.number||('WO-'+x.target)} · ${x.service||'—'} · ${x.state||'—'} · ${x.exchange_status||'unknown'}`;sel.appendChild(o);}if([...sel.options].some(o=>o.value===S.target))sel.value=S.target;else if([...sel.options].some(o=>o.value===keep))sel.value=keep;else if(sel.options.length)sel.selectedIndex=0;renderOrder();}
function selectedOrder(){return S.orders.find(x=>x.target===$('orderSelect').value)||null;}
function phaseState(id,o){
  if(id==='search')return S.phase==='search'?'ТЕКУЩАЯ · поиск лент':'глобальная фаза';
  if(!o)return 'выберите заказ';
  if(id==='chat')return id===S.phase&&o.target===S.target?'ТЕКУЩАЯ · чат выбранного заказа':'чат заказа';
  if(id==='execute'){
    if(o.verdict==='need-info')return 'БЛОК · нужны данные клиента';
    if(!o.exchange_status||o.exchange_status==='unknown')return 'БЛОК · статус биржи неизвестен';
    return 'гейт выполнения: '+(o.verdict||o.state||'проверить');
  }
  if(Number(o.published_count||0)>0)return `ожидает сдачи · опубликовано ${o.published_count}`;
  return 'ОЖИДАНИЕ · нет опубликованного результата';
}
function renderPhases(){const host=$('phases');host.replaceChildren();const order=selectedOrder();for(const [id,label] of PHASES){const card=document.createElement('div');card.className='phase'+(id===S.phase?' current':'')+(id===S.selectedPhase?' selected':'');const b=document.createElement('b');b.textContent=label;const sm=document.createElement('small');sm.textContent=phaseState(id,order);card.append(b,sm);card.addEventListener('click',()=>{S.selectedPhase=id;renderPhases();renderAction();});host.appendChild(card);}}
function renderOrder(){const o=selectedOrder();if(!o){$('orderInfo').textContent='Нет доступных заказов в live review-реестре.';}else{const reason=o.reason||o.waiting_reason||'';$('orderInfo').textContent=`${o.number||o.target} · ${o.service||'—'} · state=${o.state||'—'} · verdict=${o.verdict||'—'} · биржа=${o.exchange_status||'unknown'}${reason?' · '+reason:''}`;}renderPhases();renderAction();}
function renderAction(){const phase=S.selectedPhase||S.phase;const o=selectedOrder();const same=(phase===S.phase)&&((phase==='search')||!!o&&o.target===S.target);const paused=S.live?.пауза===true;const chatReady=phase==='chat'&&same&&paused&&!!o;$('runPhase').disabled=S.busy||!chatReady;$('switchPhase').disabled=S.busy||!phase;
if(phase==='chat')$('phaseHelp').textContent=chatReady?'Один ручной live-шаг: читает чат выбранного заказа через видимый Workzilla Chrome. Не отправляет сообщения; открытие чата может отметить его просмотренным.':'Для чтения чата выберите текущий фокус заказа, фазу «Общение» и оставьте автоматический контур на паузе.';
else if(phase==='search')$('phaseHelp').textContent='Фаза поиска глобальная: переключение режима делает mode.py. Этот шаг не отправляет отклики.';
else if(phase==='execute'){const gate=o?.verdict==='need-info'?(o.reason||o.waiting_reason||'заказ ждёт данных клиента'):!o?.exchange_status||o.exchange_status==='unknown'?'не подтверждён статус Workzilla':'';$('phaseHelp').textContent=gate?`Выполнение заблокировано гейтом: ${gate}. Сначала закрывается этот блокер.`:'Выполнение требует проверки ТЗ и явного запуска выбранного заказа.';}
else{const ready=Number(o?.published_count||0)>0;$('phaseHelp').textContent=ready?'Есть опубликованный результат; сдача должна быть отдельным подтверждённым этапом.':'Сдача ждёт публикации результата и проверенного файла.';}}
async function refreshRuns(prefer){const d=await request('runs');S.runs=d.runs||[];const sel=$('runs'),old=prefer||sel.value;sel.replaceChildren();for(const x of S.runs){const o=document.createElement('option');o.value=x.id;o.textContent=`${x.target||x.order_id} · ${x.status} · ${String(x.mode).toUpperCase()} · ${x.id}`;sel.appendChild(o);}if([...sel.options].some(o=>o.value===old))sel.value=old;else if(sel.options.length)sel.selectedIndex=0;await loadTrace();}
async function loadTrace(){const id=$('runs').value;$('chain').replaceChildren();if(!id){$('traceHead').textContent='Прогонов пока нет. Выполните один шаг выбранной фазы.';return;}try{const d=await request('runs/'+encodeURIComponent(id));const t=d.trace||{},run=t.run||{};$('traceHead').textContent=`${run.id} · ${run.status} · ${String(run.mode).toUpperCase()} · ${run.scenario?.name||'—'}`;for(const e of t.events||[]){const det=document.createElement('details');det.className='event';const sum=document.createElement('summary');sum.textContent=`#${e.seq} · ${e.kind}${e.step_id?' · '+e.step_id:''}`;const pre=document.createElement('pre');pre.textContent=JSON.stringify(e.data||{},null,2);det.append(sum,pre);$('chain').appendChild(det);}}catch(e){say(e.message,'error');}}
async function switchPhase(){const phase=S.selectedPhase||S.phase;const target=phase==='search'?'':$('orderSelect').value;if(phase!=='search'&&!target){say('Сначала выберите заказ.','error');return;}const order=selectedOrder();const msg=phase==='search'?'Переключить реальный контур на Поиск? mode.py переставит вкладки/процессы; отклики не отправляются.':`Переключить реальный контур на фазу ${phase} и фокус ${order?.number||target}? mode.py может переставить/закрыть вкладки.`;if(!confirm(msg))return;S.busy=true;$('switchPhase').disabled=true;say('Переключаю через reviews/mode.py…');try{const d=await request('mode','POST',{mode:phase,target,confirm:true},idem());say(`Фаза переключена: ${d.mode.mode} · фокус ${d.mode.focus||'—'}`,'ok');await getLive();}catch(e){say(e.message,'error');}finally{S.busy=false;renderAction();}}
async function runChatStep(){const o=selectedOrder();if(!o||S.busy)return;if(!confirm(`Один live-шаг «Общение» для ${o.number||o.target}: прочитать Workzilla чат без отправки сообщений? Чат может получить отметку «просмотрено».`))return;S.busy=true;$('runPhase').disabled=true;say('Запускаю ровно один ручной шаг через диспетчер…');try{const made=await request('runs','POST',{target:o.target,stage:'read_status_chat'},idem());const id=made.run.id;say(`Создан ручной прогон ${id}; читаю один этап…`,'ok');await request('runs/'+encodeURIComponent(id)+'/step','POST',{},idem());say(`Шаг завершён для ${o.number||o.target}; следующий этап сам не запускается.`,'ok');await refreshRuns(id);}catch(e){say(e.message,'error');await refreshRuns().catch(()=>{});}finally{S.busy=false;renderAction();}}
async function init(){try{await loadContourState();await loadSystem();}catch(e){$('contourState').textContent=`Ошибка: ${e.message}`;$('systemMeta').textContent='Ошибка загрузки';}}
document.querySelectorAll('.tab-btn').forEach(b=>b.addEventListener('click',()=>setTab(b.dataset.tab)));
$('contourToggle').addEventListener('click',toggleContour);$('orderSelect').addEventListener('change',renderOrder);$('switchPhase').addEventListener('click',switchPhase);$('runPhase').addEventListener('click',runChatStep);$('runs').addEventListener('change',loadTrace);
init();setInterval(async()=>{try{if(S.activeTab==='system'){await loadContourState();await loadSystem();}else{await getLive();await getOrders();await refreshRuns();}}catch(e){if(S.activeTab==='phases')say(e.message,'error');else $('contourState').textContent=`Ошибка: ${e.message}`;}},2000);
})();
</script></body></html>'''


def page():
    return PAGE
