# -*- coding: utf-8 -*-
"""Страница «Оценка» — второй проход MLL по white list."""
from __future__ import annotations

import html
import portal_nav
import mll2
import mll_reply


def страница() -> str:
    м = mll2.настройки()
    options = "".join(
        '<option value="%s">%s</option>' % (html.escape(v, quote=True), html.escape(label))
        for v, label in mll2.МОДЕЛИ)
    model_value=html.escape(str(м["model"]),quote=True)
    reply_prompt=html.escape(mll_reply.settings()["prompt"])
    css = (
        "body{padding:14px;background:#f4f6fa;color:#1a2233}"
        "h1{font-size:20px;font-weight:800;margin:10px 0 4px;color:#15203a}"
        ".sub{color:#5a6478;font-size:12.5px;margin-bottom:12px}"
        "table{width:100%;font-size:13px;background:#fff;border:1px solid #e3e8f0}"
        "th{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:#5a6478;font-weight:600}"
        "td{padding:7px 8px;vertical-align:middle}"
        ".score-hi{color:#188a52;font-weight:700}.score-lo{color:#d84a35;font-weight:700}"
        ".mono{font-family:ui-monospace,Consolas,monospace;font-size:12px}"
        "select,input,textarea{border:1px solid #dbe2ee;border-radius:8px;padding:6px 8px;"
        "font-size:13px;background:#fff;color:#1a2233}"
        "button{border:0;border-radius:8px;padding:9px 16px;font-weight:700;cursor:pointer}"
        ".btn-run{background:#2b5fb8;color:#fff}.btn-save{background:#188a52;color:#fff}"
        "ul{margin:4px 0;padding-left:16px}li{font-size:12.5px;color:#2c374c}"
    )
    nav = portal_nav.render_nav("mll")
    return ("<html lang=ru data-bs-theme=light><head><meta charset=utf-8>"
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            "<title>Оценка · MLL проход 2</title>"
            '<link rel="stylesheet" href="/static/bootstrap.css">'
            "<style>" + css + "</style></head><body>" + nav +
            "<h1>Оценка (MLL проход 2 · white list)</h1>"
            '<div class="sub">Риски · время · план · стоимость · вопросы заказчику · '
            "скоринг исполнимости агентом Hermes. Воронка: pass только при score ≥ порога.</div>"
            '<div style="display:flex;gap:10px;align-items:end;flex-wrap:wrap;margin-bottom:14px">'
            "<div><div style=font-size:11px;color:#5a6478>Модель</div>"
            '<input id="m2model" list="m2models" value="' + model_value + '" style="min-width:260px">'
            '<datalist id="m2models">' + options + '</datalist>'
            '<div class="sub" style="margin:3px 0 0">Можно выбрать из списка или ввести OpenRouter ID; для GPT-6 Luna закреплён OpenAI Flex без fallback.</div></div>'
            "<div><div style=font-size:11px;color:#5a6478>Порог score</div>"
            '<input id="m2min" type="number" value="' + str(int(м["min_score"])) +
            '" style="width:90px"></div>'
            "<div><div style=font-size:11px;color:#5a6478>Пакет</div>"
            '<input id="m2pack" type="number" value="' + str(int(м["пакет"])) +
            '" style="width:70px"></div>'
            '<button class="btn-save" id="m2save">Сохранить</button>'
            '<button class="btn-run" id="m2run">Оценить пакет</button>'
            '<span id="m2msg" style="color:#5a6478;font-size:12px"></span></div>'
            '<section style="background:#fff;border:1px solid #dbe2ee;border-radius:10px;padding:14px;margin:0 0 14px">'
            '<h2 style="font-size:15px;margin:0 0 6px">Промпт оценки (только оценка)</h2>'
            '<div class="sub">Отдельный вызов: ты описываешь проект и объясняешь, почему он не подходит. Отзыв заказчику НЕ пишется — для него свой промпт ниже.</div>'
            '<textarea id="scorePrompt" rows="12" style="width:100%;box-sizing:border-box">' + html.escape(mll2.score_prompt()) + '</textarea><br>'
            '<button class="btn-save" id="scorePromptSave" type="button">Сохранить промпт оценки</button> '
            '<span id="scorePromptMsg" style="color:#5a6478;font-size:12px"></span></section>'
            '<section style="background:#fff;border:1px solid #dbe2ee;border-radius:10px;padding:14px;margin:0 0 14px">'
            '<h2 style="font-size:15px;margin:0 0 6px">Промпт отклика заказчику</h2>'
            '<div class="sub">Отдельный MLL-вызов использует этот промпт и полный материал заказа. Модель берётся из настройки pass2: ' + model_value + '.</div>'
            '<textarea id="replyPrompt" rows="7" style="width:100%;box-sizing:border-box">' + reply_prompt + '</textarea><br>'
            '<button class="btn-save" id="replyPromptSave" type="button">Сохранить промпт</button> '
            '<span id="replyPromptMsg" style="color:#5a6478;font-size:12px"></span></section>'
            '<section style="background:#fff;border:1px solid #dbe2ee;border-radius:10px;padding:14px;margin:0 0 14px">'
            '<h2 style="font-size:15px;margin:0 0 6px">Перезапуск воронки с нуля</h2>'
            '<div class="sub">Очищает заказы, черновики, чаты и следы оценок — база скиллов и профили сохраняются. '
            'Перед удалением делается JSON-бэкап в portal/backups/. Парсер лучше остановить.</div>'
            '<button id="dbResetBtn" type="button" style="background:#d84a35;color:#fff">Полная очистка</button> '
            '<span id="dbResetMsg" style="color:#5a6478;font-size:12px"></span></section>'
            '<table class="table table-sm align-middle mb-0"><thead><tr>'
            "<th>Заказ</th><th>Скоринг</th><th>Вердикт</th><th>Риски</th>"
            "<th>Время</th><th>Стоимость</th><th>План</th><th>Вопросы</th>"
            "</tr></thead><tbody id=\"m2rows\"></tbody></table>"
            "<h2 style=\"font-size:15px;margin:18px 0 8px\">Лог вызовов и стоимости</h2>"
            '<table class="table table-sm align-middle mb-0"><thead><tr>'
            "<th>Время</th><th>Заказ</th><th>Модель</th><th>Score</th><th>Вердикт</th>"
            "<th>Токены</th><th>Стоимость</th></tr></thead><tbody id=\"m2log\"></tbody></table>"
            "<script>"
            'const api=location.pathname.indexOf("/portal/")===0?"/portal":"";'
            "const api2=api+'/api/mll2';"
            "function загруж(){"
            "fetch(api2+'/results').then(r=>r.json()).then(j=>{"
            "document.getElementById('m2rows').innerHTML=(j.results||[]).map(r=>"
            "'<tr><td class=mono>'+r.id+'</td><td class='+(r.verdict==='ready'?'score-hi':'score-lo')+'>'+(r.score||0)+'</td>'"
            "+'<td>'+(r.verdict==='ready'?'<span style=color:#188a52>ready</span>':'<span style=color:#d84a35>reject</span>')+'</td>'"
            "+'<td><ul>'+(r.risks||[]).map(x=>'<li>'+x+'</li>').join('')+'</ul></td>'"
            "+'<td>'+(r.time||'-')+'</td>'+'<td>'+(r.cost!=null?r.cost+' ₽':'-')+'</td>'"
            "+'<td><ul>'+(r.plan||[]).map(x=>'<li>'+x+'</li>').join('')+'</ul></td>'"
            "+'<td><ul>'+(r.questions||[]).map(x=>'<li>'+x+'</li>').join('')+'</ul></td></tr>').join('')});"
            "fetch(api2+'/log').then(r=>r.json()).then(j=>{"
            "document.getElementById('m2log').innerHTML=(j.log||[]).map(r=>"
            "'<tr><td>'+(r.ts||'')+'</td><td style=max-width:220px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap>'+(r.title||'')+'</td>'"
            "+'<td>'+(r.модель||'')+'</td>'+'<td>'+(r.score!=null?r.score:'-')+'</td>'+'<td>'+(r.вердикт||'')+'</td>'"
            "+'<td>'+((r.tokens_in||0)+'/'+(r.tokens_out||0))+'</td>'+'<td>$'+(r.cost_usd!=null?r.cost_usd.toFixed(6):'-')+'</td></tr>').join('')});}"
            "загруж();"
            "document.getElementById('m2save').onclick=()=>{"
            "fetch(api2+'/settings',{method:'POST',headers:{'Content-Type':'application/json'},"
            "body:JSON.stringify({model:document.getElementById('m2model').value,"
            "min_score:+document.getElementById('m2min').value,"
            "пакет:+document.getElementById('m2pack').value})})"
            ".then(r=>r.json()).then(j=>{if(!j.ok){document.getElementById('m2msg').textContent='Ошибка: '+(j.error||'модель не сохранена');return;}document.getElementById('m2msg').textContent="
            "'Настройки сохранены (модель '+j.настройки.model+', порог '+j.настройки.min_score+')'});};"
            "fetch(api2+'/reply-settings').then(r=>r.json()).then(j=>{if(j.ok)document.getElementById('replyPrompt').value=j.prompt||''}).catch(()=>{});"
            "document.getElementById('replyPromptSave').onclick=async()=>{"
            "const msg=document.getElementById('replyPromptMsg');msg.textContent='Сохраняю…';"
            "try{const r=await fetch(api2+'/reply-settings',{method:'POST',headers:{'Content-Type':'application/json'},"
            "body:JSON.stringify({prompt:document.getElementById('replyPrompt').value})});const j=await r.json();"
            "msg.textContent=j.ok?'Промпт сохранён':('Ошибка: '+(j.error||'не удалось сохранить'));}"
            "catch(e){msg.textContent='Ошибка: '+e;}};"
            "document.getElementById('scorePromptSave').onclick=async()=>{"
            "const msg=document.getElementById('scorePromptMsg');msg.textContent='Сохраняю…';"
            "try{const r=await fetch(api2+'/score-settings',{method:'POST',headers:{'Content-Type':'application/json'},"
            "body:JSON.stringify({prompt:document.getElementById('scorePrompt').value})});const j=await r.json();"
            "msg.textContent=j.ok?'Промпт оценки сохранён':('Ошибка: '+(j.error||'не удалось сохранить'));}"
            "catch(e){msg.textContent='Ошибка: '+e;}};"
            "document.getElementById('dbResetBtn').onclick=async()=>{"
            "const msg=document.getElementById('dbResetMsg');msg.textContent='Очищаю…';"
            "try{const r=await fetch(api2+'/db/reset',{method:'POST',headers:{'Content-Type':'application/json'},"
            "body:JSON.stringify({})});const j=await r.json();"
            "msg.textContent=j.ok?('Готово. Бэкап: '+j.backup):('Ошибка: '+(j.error||'не удалось'));}"
            "catch(e){msg.textContent='Ошибка: '+e;}};"
            "document.getElementById('m2run').onclick=()=>{"
            "document.getElementById('m2msg').textContent='Оцениваю...';"
            "fetch(api2+'/run',{method:'POST'})"
            ".then(r=>r.json()).then(j=>{document.getElementById('m2msg').textContent="
            "'Оценено: '+j.оценено+', ready: '+j.ready+', $'+j.cost_usd; загруж();})};"
            "</script></body></html>")
