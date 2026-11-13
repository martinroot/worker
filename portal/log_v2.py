"""Fresh operator UI for the new JobLock dispatcher.

All operational state and event chains come from Control v3. Source rows are
read-only snapshots; runs are isolated DEBUG records and advance only on click.
"""

PAGE = r'''<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>JobLock · Log v2</title>
<style>
:root{color-scheme:dark;--bg:#0b1020;--panel:#141c30;--line:#293650;--text:#e7edf7;--muted:#93a4bd;--accent:#64d2aa;--warn:#f1c56b;--bad:#ff7b86}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 system-ui,Segoe UI,sans-serif}
header{position:sticky;top:0;z-index:2;background:#0e1628;border-bottom:1px solid var(--line);padding:12px 18px;display:flex;gap:14px;align-items:center;flex-wrap:wrap}
h1{font-size:19px;margin:0}.pill{border:1px solid var(--line);border-radius:999px;padding:4px 10px;color:var(--muted)}
button,select,input{font:inherit;background:#101a2d;color:var(--text);border:1px solid #34445f;border-radius:7px;padding:7px 9px}
button{cursor:pointer}button.primary{background:#155a4b;border-color:#258b70}button:disabled{opacity:.45;cursor:not-allowed}
main{padding:14px;max-width:1800px;margin:auto}.layout{display:grid;grid-template-columns:minmax(350px,42%) 1fr;gap:12px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px;min-width:0}.panel h2{font-size:15px;margin:0 0 9px}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:7px 0}.row label{color:var(--muted)}
select{max-width:100%}.filters select{min-width:120px}.records{height:42vh;min-height:220px;overflow:auto;border:1px solid var(--line);border-radius:7px}
.record{padding:8px 10px;border-bottom:1px solid #202c42;cursor:pointer;overflow-wrap:anywhere}.record:hover,.record.selected{background:#1b2c42}.record small{color:var(--muted);display:block}
pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:38vh;overflow:auto;background:#0a1120;border:1px solid #202c42;border-radius:7px;padding:9px;margin:7px 0;color:#d4deed}
.chain{max-height:55vh;overflow:auto}.event{border-left:2px solid var(--accent);padding:5px 9px;margin:8px 0;background:#101a2b;border-radius:0 6px 6px 0}.event summary{cursor:pointer}.event .meta{color:var(--muted);font-size:12px}
.note{color:var(--muted);font-size:12px}.warn{color:var(--warn)}.ok{color:var(--accent)}.error{color:var(--bad)}.spacer{flex:1}.hidden{display:none}
#recordDetail{max-height:28vh}#message{min-height:1.4em;color:var(--warn)}
@media(max-width:900px){.layout{grid-template-columns:1fr}header{position:static}.records{height:28vh}}
</style>
</head>
<body>
<header>
  <h1>JobLock · Log v2</h1>
  <span id="snapshotState" class="pill">снимок: загружаю…</span>
  <span id="globalMode" class="pill">режим: —</span>
  <button id="sync" class="primary">Сверить источники (только чтение)</button>
  <a href="log" class="pill">Старый LOG</a>
</header>
<main>
  <div class="note">Данные поступают из legacy-снимка диспетчера; обновление читает источники и пишет только в БД Control v3. Запуски создаются отдельно для выбранной записи в DEBUG; этап запускается только отдельным нажатием. LIVE и внешние отправки здесь не включены.</div>
  <div id="message"></div>
  <div class="layout">
    <section class="panel">
      <h2>Реальные записи</h2>
      <div class="row filters">
        <label for="system">Контур</label><select id="system"></select>
        <label for="kind">Тип</label><select id="kind"></select>
        <label for="status">Статус</label><select id="status"></select>
      </div>
      <div class="row">
        <input id="search" placeholder="фильтр по ID / названию" style="flex:1;min-width:160px">
        <button id="prev">←</button><span id="pageInfo" class="note">—</span><button id="next">→</button>
      </div>
      <div id="records" class="records"></div>
      <h2 style="margin-top:12px">Выбранная запись</h2>
      <pre id="recordDetail">Выберите запись из снимка диспетчера.</pre>
    </section>
    <section class="panel">
      <h2>Изолированный запуск</h2>
      <div class="row">
        <span class="pill">Режим запуска: DEBUG</span>
        <label for="stage">Этап</label><select id="stage"></select>
        <button id="createRun" class="primary" disabled>Создать запуск</button>
      </div>
      <div id="stageNote" class="note">Выберите запись; этапы ограничиваются её контуром.</div>
      <div class="row">
        <label for="runSelect">Запуски</label><select id="runSelect" style="flex:1;min-width:220px"></select>
        <button id="stepRun" disabled>Выполнить один этап</button>
      </div>
      <div class="note">Каждый запуск имеет отдельный run ID и собственную историю. Автоматического перехода к следующему этапу нет.</div>
      <h2 style="margin-top:14px">Цепочка событий выбранного запуска</h2>
      <div id="traceHead" class="note">Выберите или создайте запуск.</div>
      <div id="chain" class="chain"></div>
    </section>
  </div>
</main>
<script>
(()=>{
'use strict';
const API='api/log/isolated/';
const S={summary:null,records:[],runs:[],selected:null,selectedRun:'',offset:0,limit:50,total:0,busy:false,searchTimer:0};
const $=id=>document.getElementById(id);
function say(text,cls=''){const e=$('message');e.className=cls;e.textContent=text||'';}
function key(){return (crypto.randomUUID?crypto.randomUUID():`${Date.now()}-${Math.random()}`);}
async function req(path,method='GET',body,idem){
  const h={};if(body!==undefined)h['Content-Type']='application/json';if(idem)h['Idempotency-Key']=idem;
  const r=await fetch(API+path,{method,headers:h,body:body===undefined?undefined:JSON.stringify(body),cache:'no-store'});
  let j={};try{j=await r.json();}catch{}
  if(!r.ok||j.ok===false)throw new Error(j.error||`HTTP ${r.status}`);return j;
}
function addOptions(sel,items,selected,label){
  const keep=selected??sel.value;sel.replaceChildren();
  const all=document.createElement('option');all.value='';all.textContent=label;sel.appendChild(all);
  for(const v of items){const o=document.createElement('option');o.value=v;o.textContent=v;sel.appendChild(o);}
  if([...sel.options].some(o=>o.value===keep))sel.value=keep;
}
async function loadSummary(){
  const d=await req('summary');S.summary=d.summary||{};
  const g=S.summary.groups||[];
  addOptions($('system'),[...new Set(g.map(x=>x.system).filter(Boolean))],$('system').value,'Все контуры');
  updateKinds();updateStatuses();
  $('snapshotState').textContent=`снимок: ${S.summary.total||0} записей · last_seen ${S.summary.last_sync||'неизвестно'}`;
}
function updateKinds(){const sys=$('system').value;const rows=(S.summary?.groups||[]).filter(x=>!sys||x.system===sys);addOptions($('kind'),[...new Set(rows.map(x=>x.kind).filter(Boolean))],$('kind').value,'Все типы');}
function updateStatuses(){const sys=$('system').value,kind=$('kind').value;const rows=(S.summary?.groups||[]).filter(x=>(!sys||x.system===sys)&&(!kind||x.kind===kind));addOptions($('status'),[...new Set(rows.map(x=>x.status).filter(Boolean))],$('status').value,'Все статусы');}
function labelRecord(r){const d=r.data||{};return `${r.system}/${r.kind} · ${r.record_key} · ${r.status||'—'} · ${d.number||d.title||d.service||r.source||''}`;}
function renderRecords(){
  const host=$('records');host.replaceChildren();const q=$('search').value.trim().toLowerCase();
  const shown=S.records.filter(r=>!q||labelRecord(r).toLowerCase().includes(q));
  for(const r of shown){const el=document.createElement('div');el.className='record'+(S.selected&&S.selected.record_key===r.record_key&&S.selected.system===r.system&&S.selected.kind===r.kind?' selected':'');
    el.textContent=labelRecord(r);const sub=document.createElement('small');sub.textContent=`source: ${r.source||'—'} · updated: ${r.updated_at||r.last_seen||'—'}`;el.appendChild(sub);el.addEventListener('click',()=>selectRecord(r));host.appendChild(el);}
  if(!shown.length){const empty=document.createElement('div');empty.className='record note';empty.textContent='Нет записей в текущем фильтре.';host.appendChild(empty);}
  const page=Math.floor(S.offset/S.limit)+1,pages=Math.max(1,Math.ceil(S.total/S.limit));$('pageInfo').textContent=`${page}/${pages} · ${S.total}`;$('prev').disabled=S.offset<=0;$('next').disabled=S.offset+S.limit>=S.total;
}
async function loadRecords(){
  const qs=new URLSearchParams({system:$('system').value,kind:$('kind').value,status:$('status').value,offset:String(S.offset),limit:String(S.limit)});
  const d=await req('records?'+qs.toString());const p=d.records||{};S.records=p.records||[];S.total=p.total||0;renderRecords();
  if(S.selected){const x=S.records.find(r=>r.system===S.selected.system&&r.kind===S.selected.kind&&r.record_key===S.selected.record_key);if(x)await selectRecord(x,false);else{S.selected=null;$('recordDetail').textContent='Выберите запись.';}}
}
async function selectRecord(r,refreshStages=true){S.selected=r;$('recordDetail').textContent=JSON.stringify({system:r.system,kind:r.kind,key:r.record_key,source:r.source,status:r.status,updated_at:r.updated_at,data:r.data},null,2);renderRecords();$('createRun').disabled=true;
  if(refreshStages){try{const qs=new URLSearchParams({system:r.system,kind:r.kind,key:r.record_key});const d=await req('stages?'+qs.toString());const sel=$('stage');sel.replaceChildren();for(const s of d.stages||[]){const o=document.createElement('option');o.value=s.id;o.textContent=s.label;sel.appendChild(o);}const chat=(d.stages||[]).some(x=>x.id==='read_status_chat');$('stageNote').textContent=chat?'Статус + чат открывает видимую Workzilla-страницу и может пометить её просмотренной; сообщений не отправляет. DEBUG сохраняет только метаданные/хэши.':'Только снимок импортированной записи; никаких действий на бирже.';$('createRun').disabled=!(d.stages||[]).length;}catch(e){$('stage').replaceChildren();$('stageNote').textContent=e.message;}}
}
async function loadRuns(selectLatest=false){const d=await req('runs');S.runs=d.runs||[];const sel=$('runSelect'),keep=selectLatest?'':(S.selectedRun||sel.value);sel.replaceChildren();for(const r of S.runs){const o=document.createElement('option');o.value=r.id;o.textContent=`${r.system||'review'} · ${r.record_key||r.target||r.order_id} · ${r.status} · ${r.mode.toUpperCase()} · ${r.id}`;sel.appendChild(o);}if([...sel.options].some(o=>o.value===keep))sel.value=keep;else if(S.runs.length)sel.value=S.runs[0].id;S.selectedRun=sel.value||'';await loadTrace();}
function eventTitle(e){const d=e.data||{};return `#${e.seq} · ${e.kind}${e.step_id?` · ${e.step_id}`:''}${e.attempt?` · попытка ${e.attempt}`:''}`;}
async function loadTrace(){const id=$('runSelect').value;S.selectedRun=id||'';$('chain').replaceChildren();if(!id){$('traceHead').textContent='Выберите или создайте запуск.';$('stepRun').disabled=true;return;}
  const d=await req('runs/'+encodeURIComponent(id));const t=d.trace||{},run=t.run||{};$('traceHead').textContent=`${run.id||id} · ${run.status||'—'} · ${String(run.mode||'debug').toUpperCase()} · ${run.scenario?.name||'—'} · курсор ${run.cursor||0}/${(run.steps||[]).length}`;
  for(const e of t.events||[]){const det=document.createElement('details');det.className='event';const sum=document.createElement('summary');sum.textContent=eventTitle(e);det.appendChild(sum);const meta=document.createElement('div');meta.className='meta';meta.textContent=e.created_at||e.ts||'';det.appendChild(meta);const pre=document.createElement('pre');pre.textContent=JSON.stringify(e.data||{},null,2);det.appendChild(pre);$('chain').appendChild(det);}
  const next=run.steps?.[run.cursor];$('stepRun').disabled=!(run.mode==='debug'&&run.status==='queued'&&next&&run.cursor<run.steps.length&&!S.busy);
}
async function createRun(){if(!S.selected||S.busy)return;S.busy=true;$('createRun').disabled=true;say('Создаю отдельный DEBUG-запуск…');try{const body={system:S.selected.system,kind:S.selected.kind,key:S.selected.record_key,stage:$('stage').value};const d=await req('runs','POST',body,key());S.selectedRun=d.run.id;say(`Создан ${d.run.id}; этап ещё не запускался.`,'ok');await loadRuns(true);$('runSelect').value=d.run.id;S.selectedRun=d.run.id;await loadTrace();}catch(e){say(e.message,'error');}finally{S.busy=false;$('createRun').disabled=!S.selected||!$('stage').value;}}
async function runOneStep(){const id=$('runSelect').value;if(!id||S.busy)return;S.busy=true;$('stepRun').disabled=true;say('Выполняется ровно один выбранный этап…');try{await req('runs/'+encodeURIComponent(id)+'/step','POST',{},key());say('Этап завершён. Следующий этап автоматически не запускается.','ok');await loadRuns();}catch(e){say(e.message,'error');await loadTrace().catch(()=>{});}finally{S.busy=false;await loadTrace().catch(()=>{});}}
async function syncSources(){if(S.busy)return;S.busy=true;$('sync').disabled=true;say('Сверяю реальные источники; это read-only к legacy-БД…');try{const d=await req('sync','POST',{} ,key());say(`Снимок обновлён: ${d.summary?.total||0} записей.`,'ok');S.offset=0;await loadSummary();await loadRecords();}catch(e){say(e.message,'error');}finally{S.busy=false;$('sync').disabled=false;}}
async function refreshGlobalMode(){try{const r=await fetch('api/log/live',{cache:'no-store'});const d=await r.json();const g=d.global||d['глобальный']||{};$('globalMode').textContent=`режим: ${g['режим']||'—'} · пауза: ${d.пауза?'вкл':'выкл'}`;}catch{$('globalMode').textContent='режим: недоступен';}}
async function init(){try{await loadSummary();await loadRecords();await loadRuns(true);await refreshGlobalMode();}catch(e){say(e.message,'error');}}
$('sync').addEventListener('click',syncSources);
$('system').addEventListener('change',()=>{S.offset=0;updateKinds();updateStatuses();loadRecords().catch(e=>say(e.message,'error'));});
$('kind').addEventListener('change',()=>{S.offset=0;updateStatuses();loadRecords().catch(e=>say(e.message,'error'));});
$('status').addEventListener('change',()=>{S.offset=0;loadRecords().catch(e=>say(e.message,'error'));});
$('search').addEventListener('input',()=>{clearTimeout(S.searchTimer);S.searchTimer=setTimeout(renderRecords,150);});
$('prev').addEventListener('click',()=>{S.offset=Math.max(0,S.offset-S.limit);loadRecords().catch(e=>say(e.message,'error'));});
$('next').addEventListener('click',()=>{if(S.offset+S.limit<S.total)S.offset+=S.limit;loadRecords().catch(e=>say(e.message,'error'));});
$('createRun').addEventListener('click',createRun);$('stepRun').addEventListener('click',runOneStep);$('runSelect').addEventListener('change',()=>loadTrace().catch(e=>say(e.message,'error')));
init();setInterval(()=>{loadRuns().catch(()=>{});refreshGlobalMode();},7000);
})();
</script>
</body>
</html>'''


def page():
    return PAGE
