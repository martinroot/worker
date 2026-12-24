# -*- coding: utf-8 -*-
"""Orders/control Telegram bot. Hermes executor gateways are managed by profile_switch.py.

Commands live only in the orders group: profile lifecycle, per-order profile assignment,
order cards, and order intake through the selected profile's native Hermes webhook.
"""
import json
import hashlib
import time
import urllib.request
import threading
from pathlib import Path

import order_assignment
import order_views
import profile_switch
import profile_graduation
import order_profiles
import hermes_order_intake

ЭСК = lambda t: (t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

_СМЕЩ = 0
_PENDING_PROFILE_ACTIONS = {}
_PENDING_BID_EDITS = {}
_PENDING_LOCK = threading.Lock()
BID_DRAFT_DIR = Path(__file__).with_name('bid_drafts')
#: Куда `bid.ts` кладёт скриншот подсказки биржи (рядом со скриптом).
BID_SCREENSHOT_DIR = Path(r'C:\Users\Administrator\browser-automation')


def _конфиг():
    """Orders-control bot credentials only; executor-token polling is handled by native Hermes."""
    env = {}
    p = Path(__file__).parent / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, _, v = line.partition("=")
                env[k.strip()] = v.strip()
    return env.get("TG_ORDERS_TOKEN", ""), env.get("TG_ORDERS_CHAT", "")


def _api(метод, данные=None, токен=None):
    токен = токен or _конфиг()[0]
    req = urllib.request.Request("https://api.telegram.org/bot%s/%s" % (токен, метод),
        data=json.dumps(данные or {}).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=35) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:
        print("tg_bot api err:", str(e)[:120])
        return {"ok": False, "error": str(e)[:120]}


def _послать(чат, текст):
    return _api("sendMessage", {"chat_id": чат, "text": текст,
                                "parse_mode": "HTML", "disable_web_page_preview": True})


# ---------- заказы ----------

def _заказ(ID):
    import pymysql
    from app import DB
    import copy as _copy
    _db = _copy.copy(DB)
    _db.setdefault('cursorclass', pymysql.cursors.DictCursor)
    c = pymysql.connect(**_db)
    cur = c.cursor()
    cur.execute("SELECT * FROM market_projects WHERE external_id=%s", (ID,))
    стр = cur.fetchone()
    c.close()
    return стр


def _заказ_по_pk(ID):
    """Fetch by database primary key so Telegram callbacks remain source-unambiguous."""
    if not str(ID).isdigit():
        return None
    import pymysql
    from app import DB
    import copy as _copy
    _db = _copy.copy(DB)
    _db.setdefault('cursorclass', pymysql.cursors.DictCursor)
    c = pymysql.connect(**_db)
    try:
        cur = c.cursor()
        cur.execute("SELECT * FROM market_projects WHERE id=%s LIMIT 1", (int(ID),))
        return cur.fetchone()
    finally:
        c.close()


def _ready(лимит=8):
    import pymysql
    from app import DB
    import copy as _copy
    _db = _copy.copy(DB)
    _db.setdefault('cursorclass', pymysql.cursors.DictCursor)
    c = pymysql.connect(**_db)
    cur = c.cursor()
    cur.execute("""SELECT id, external_id, source, title, price, analysis_json FROM market_projects
                   WHERE status='ready' ORDER BY id DESC LIMIT %s""", (лимит,))
    строки = cur.fetchall()
    c.close()
    return строки


def _карточка(ID):
    # Карточки открываются по PK из ленты — сначала ищем по id, потом
    # по external_id для старых ссылок. Иначе поле «Ответ заказчику»
    # показывало черновик от старого оценщика.
    стр = _заказ_по_pk(ID) or _заказ(ID)
    if not стр:
        return "❌ Заказ %s не найден" % ЭСК(ID)
    try:
        pass2 = json.loads(стр["analysis_json"] or "{}").get("pass2") or {}
    except Exception:
        pass2 = {}
    import tg_notify
    стр2 = {k: стр[k] for k in ("external_id", "title", "price", "source", "project_url", "description") if k in стр}
    return tg_notify.текст_заказа(стр2, pass2)


def _список_ready(лимит=8):
    строки = _ready(лимит)
    if not строки:
        return "Пока нет ready-заказов."
    try:
        import mll2
        min_score = int(mll2.настройки().get("min_score", 40))
    except Exception:
        min_score = 40
    б = ["🎯 <b>Ready-заказы (score ≥ %s%%):</b>" % min_score, ""]
    for с in строки:
        try:
            p2 = json.loads(с["analysis_json"] or "{}").get("pass2") or {}
        except Exception:
            p2 = {}
        цена = ("₽%g" % float(с["price"])) if с["price"] else "—"
        б.append("• <code>%s</code> · %s/100 · %s — %s" % (
            ЭСК(с["external_id"]), p2.get("score", "?"), цена, ЭСК((с["title"] or "")[:60])))
    б += ["", "Нажми строку заказа: в карточке под ТЗ кнопка «▶️ Взять в работу» — она сама создаст профиль, топик и план."]
    return "\n".join(б)



# ---------- интерактивное меню ----------

def _кн(текст, действие):
    return [{"text": текст, "callback_data": действие}]


def меню_клавиатура():
    """Пользовательский поток: Заказ → Каталог → Выполнение → Закрытие.

    Без цифр — просто последовательность кнопок сверху вниз.
    Технические кнопки вынесены в раздел «🔧 Техника».
    """
    return {"inline_keyboard": [
        _кн("📂 Заказы", "orders:open:0"),
        _кн("🤖 Каталог агентов", "agents:catalog"),
        _кн("▶️ В работу", "orders:work"),
        _кн("✅ Закрыть", "orders:history"),
        _кн("🔧 Техника", "menu:tech"),
    ]}


def _меню_техники():
    """Технические настройки — внутри, не в пользовательском потоке."""
    active = profile_switch.MANAGER.active_profile()
    return ('🔧 <b>Техника</b>\n\n'
            'Активный профиль: <code>%s</code>\n'
            'Маршруты: <code>764 → pdf-edit-pro</code>, '
            '<code>641 → video-shorts</code>.'
            % ЭСК(active)), {"inline_keyboard": [
                _кн("🧠 Профили", "profile:list"),
                _кн("🛰 Шлюз · хендофф", "menu:orders"),
                _кн("🗂 Топики", "topics:list"),
                _кн("📍 Активный: %s" % active, "menu:active"),
                _кн("⬅️ Меню", "menu:root"),
            ]}


_OPEN_SQL = order_views.OPEN_SQL if 'order_views' in globals() else \
    "WHERE status IN ('white','ready')"
_WORK_SQL = order_views.WORK_SQL if 'order_views' in globals() else \
    "WHERE status IN ('active','running','dispatched')"


def _open_orders(offset=0, limit=5):
    return order_views.open_orders(offset, limit)


def _work_orders():
    return order_views.work_orders()


def _меню_открытых(offset=0, limit=5):
    """Открытые заказы с пагинацией."""
    rows = _open_orders(offset, limit)
    # Всего считаем запросом; если он не удался — хотя бы по полученным строкам,
    # чтобы кнопка «Далее» не исчезала из-за временного сбоя БД.
    try:
        total = order_views.count_open()
    except Exception:
        total = 0
    if total < offset + len(rows):
        total = offset + len(rows)
    if not rows:
        return ('📂 <b>Открытые заказы</b>\n\nНичего нет '
                '(%s всего).' % total,
                {'inline_keyboard': [_кн('⬅️ Меню', 'menu:root')]})
    lines = ['📂 <b>Открытые заказы</b> — %s всего, показаны %s–%s:'
             % (total, offset + 1, offset + len(rows)), '']
    kb = []
    for row in rows:
        score = (json.loads(row.get("analysis_json") or "{}").get("pass2") or {}).get("score", "?")
        price = ("₽%g" % float(row["price"])) if row.get("price") else "—"
        lines.append('• <code>%s</code> · %s/100 · %s — %s'
                     % (ЭСК(row.get("external_id")), score, price,
                        ЭСК((row.get("title") or "")[:52])))
        kb.append(_кн('👁 %s · %s' % (row.get("external_id"), (row.get("title") or "")[:20]),
                      'order:%s' % row.get("external_id")))
    nav = []
    if offset > 0:
        nav.extend(_кн('⬅️ Назад', 'orders:open:%d' % max(0, offset - limit)))
    if offset + limit < total:
        nav.extend(_кн('Далее →', 'orders:open:%d' % (offset + limit)))
    if nav:
        kb.append(nav)
    kb.append(_кн('⬅️ Меню', 'menu:root'))
    return ("\n".join(lines), {'inline_keyboard': kb})


def _меню_в_работе():
    """Заказы в работе + кнопка «сделать шаблон из сессии»."""
    rows = _work_orders()
    if not rows:
        return ('⚙️ <b>В работе</b>\n\nПока нет заказов в работе. '
                'Возьми заказ из «Открытых».',
                {'inline_keyboard': [_кн('📂 Открытые', 'orders:open:0'),
                                     _кн('⬅️ Меню', 'menu:root')]})
    lines = ['⚙️ <b>В работе</b> — %s заказов:' % len(rows), '']
    kb = []
    for row in rows[:20]:
        lines.append('• <code>%s</code> · %s'
                     % (ЭСК(row.get("external_id")),
                        ЭСК((row.get("title") or "")[:60])))
        eid = str(row.get("external_id") or "")
        kb.append(_кн('👁 %s' % eid[:22], 'order:%s' % eid))
        kb.append(_кн('🎓 Шаблон из сессии', 'fromsession:%s' % eid))
    kb.append(_кн('📜 История', 'orders:history'))
    kb.append(_кн('⬅️ Меню', 'menu:root'))
    return ("\n".join(lines), {'inline_keyboard': kb})


def _каталог_агентов():
    """Каталог агентов: реальные профили с понятным описанием."""
    import agent_catalog
    import profile_store
    rows = real_profiles()
    origins = {}
    try:
        for t in profile_store.list_templates():
            origins[t.get("name")] = t.get("origin") or ""
    except Exception:
        pass
    lines = ["🤖 <b>Каталог агентов</b> — профили под выполнение заказов:", ""]
    kb = []
    for p in rows:
        desc = agent_catalog._human_description(
            p["name"], p.get("title") or "", int(p.get("skills") or 0),
            p.get("model") or "", origins.get(p["name"], ""))
        lines.append("• <b>%s</b> %s · <code>%s</code>"
                     % (p["icon"], ЭСК(desc), ЭСК(p["name"])))
        kb.append(_кн("%s %s" % (p["icon"], p["name"][:30]),
                      'agent:%s' % p["name"]))
        kb.append(_кн("▶ Выполнить: %s" % p["name"][:22],
                      'take_catalog:%s' % p["name"]))
    if not rows:
        lines.append("Профилей пока нет.")
    kb.append(_кн('⬅️ Меню', 'menu:root'))
    return ("\n".join(lines), {'inline_keyboard': kb})


def _шаблон_из_сессии(eid, chat, user_id):
    """Сделать шаблон из рабочей сессии заказа (скиллы + пайплайн + профиль)."""
    order = _заказ(eid)
    if not order:
        return ('❌ Заказ <code>%s</code> не найден.' % ЭСК(eid), меню_клавиатура())
    prof = order_profiles.get(str(order["source"]), str(order["external_id"])) or {}
    import templates_catalog
    suggestions = [p["name"] for p in templates_catalog.catalog_items()[:3]]
    name = "%s-short" % (suggestions[0] if suggestions else "agent")
    _start_profile_input(chat, user_id, 'grad_name',
        '🎓 <b>Шаблон из сессии заказа</b> <code>%s</code>\n\n'
        'Пришли имя нового профиля латиницей (например <code>%s</code>) — '
        'я возьму скиллы и пайплайн из сессии и соберу агента.'
        % (ЭСК(order["external_id"]), ЭСК(name)),
        source=str(order.get("id") or ""))
    return (None, None)


def _меню_истории():
    rows = order_views.history_orders()
    if not rows:
        return ('📜 <b>История заказов</b>\n\nПока пусто.',
                {'inline_keyboard': [_кн('⬅️ Меню', 'menu:root')]})
    lines = ['📜 <b>История заказов</b> — последние %s:' % len(rows), '']
    kb = []
    for row in rows:
        lines.append('• <code>%s</code> · %s — %s'
                     % (ЭСК(row.get("external_id")),
                        ЭСК((row.get("title") or "")[:50]),
                        ЭСК(row.get("status") or "")))
        kb.append(_кн('👁 %s' % str(row.get("external_id"))[:22],
                      'order:%s' % row.get("external_id")))
    kb.append(_кн('⬅️ Меню', 'menu:root'))
    return ("\n".join(lines), {'inline_keyboard': kb})


def _профили_клавиатура():
    active = profile_switch.MANAGER.active_profile()
    rows = []
    for p in profile_switch.MANAGER.profiles():
        label = ("✅ " if p["name"] == active else "") + p["name"] + " · " + p["model"]
        rows.append(_кн(label[:60], "profile:" + p["name"]))
    rows += [
        _кн("➕ Создать новый", "profile:create"),
        _кн("🌱 Fork профиля", "profile:fork"),
        _кн("✏️ Переименовать", "profile:rename"),
        _кн("⬅️ Меню", "menu:root"),
    ]
    return {"inline_keyboard": rows}


def _профили_текст():
    import profile_switch
    active = profile_switch.MANAGER.active_profile()
    blocks = ["🧠 <b>Подготовленные Hermes-профили</b>", ""]
    for p in profile_switch.MANAGER.profiles():
        mark = " ✅ активен" if p["name"] == active else ""
        blocks.append("• <code>%s</code>%s · %s · %s навыков" % (
            ЭСК(p["name"]), mark, ЭСК(p["model"]), p["skills"]))
        if p["description"]:
            blocks.append("  <i>%s</i>" % ЭСК(p["description"][:180]))
    blocks += ["", "Переключить: /profile &lt;имя&gt;", "Создать, fork и переименовать профиль можно кнопками ниже или командами /profile create|fork|rename."]
    return "\n".join(blocks)


def отправить_меню(чат):
    _api("sendMessage", {"chat_id": чат,
        "text": "🤖 <b>Меню ленты заказов</b>\nВыбери действие:",
        "parse_mode": "HTML", "reply_markup": меню_клавиатура()})


def _модель_ключ(model):
    return hashlib.sha256(str(model).encode('utf-8')).hexdigest()[:8]


def _модели_базовые():
    return sorted({p['model'] for p in profile_switch.MANAGER.profiles()
                   if p.get('model') and p['model']!='(default model)'})


def _клавиатура_моделей_заказа(pk, profile, mode):
    current=next((p.get('model','') for p in profile_switch.MANAGER.profiles() if p['name']==profile),None)
    if current is None: return {'inline_keyboard':[ _кн('⬅️ Назад','bmb:%s:%s' % (pk,mode)) ]}
    rows=[]
    for model in _модели_базовые():
        data='bms:%s:%s:%s:%s' % (pk,profile,_модель_ключ(model),mode)
        if len(data.encode('utf-8'))<=64:
            label=('✅ ' if model==current else '')+model
            rows.append(_кн(label[:60],data))
    rows.append(_кн('⬅️ Назад','bmb:%s:%s' % (pk,mode)))
    return {'inline_keyboard':rows}


def _профили_выбора_заказа(pk):
    pk=str(pk)
    rows=[]
    for profile in profile_switch.MANAGER.profiles():
        assign='assign_to:%s:%s' % (pk,profile['name'])
        model='bmm:%s:%s:a' % (pk,profile['name'])
        if len(assign.encode('utf-8'))<=64 and len(model.encode('utf-8'))<=64:
            label='%s · %s' % (profile['name'],profile['model'])
            rows.append(_кн(label[:52],assign)+_кн('⚙️ Модель',model))
    rows.append(_кн('⬅️ К заказу','order_pk:'+pk))
    return {'inline_keyboard':rows}


def _действие_темы(action, source, external_id, chat, user_id, topic_thread=''):
    """Создать / отправить / закрыть / открыть тему заказа."""
    import chat_handoff
    import chat_topics
    chat_id = chat_topics._chat(None)
    if action == 'make':
        import order_topics
        order = _заказ_по_source(source, external_id)
        if not order:
            return ('❌ Заказ не найден; тему не создавал.', None)
        result = chat_topics.create_topic(chat_id, order)
        if not result.get('ok'):
            return ('🗂 <b>Тема не создана</b>\n\n%s' % ЭСК(str(result.get('error') or '')),
                    _история_клавиатура(order_profiles.list_profiles()[:20]))
        session = order_topics.session_for_topic(chat_id, result.get('thread_id')) or {}
        text = ('🗂 <b>Тема создана</b>\n\n%s\nТема: <code>%s</code> (id <code>%s</code>)\n'
                'Сессия шлюза: <code>%s</code>\n\n'
                'Тема сразу привязана к заказу: всё, что пишут в ней, идёт в эту сессию.'
                % (ЭСК(str(order.get('title') or '')), ЭСК(str(result.get('name') or '')),
                   ЭСК(str(result.get('thread_id'))),
                   ЭСК(str(session.get('session_id') or '— пока нет сообщений'))))
        rows = [_кн('🛰 Передать заказ в тему', 'topic:handoff:%s:%s' % (source, external_id)),
                _кн('⬅️ К заказу', 'order_pk:%s' % (order.get('id') or ''))]
        return (text, {'inline_keyboard': rows})

    if action == 'handoff':
        order = _заказ_по_source(source, external_id)
        if not order:
            return ('❌ Заказ не найден; шлюзу ничего не передавал.', None)
        evaluation = order.get('evaluation') or {}
        if isinstance(evaluation, str):
            try:
                evaluation = json.loads(evaluation) if evaluation.strip().startswith('{') else {}
            except Exception:
                evaluation = {}
        result = chat_topics.handoff_to_topic(order, evaluation, chat=chat_id)
        if not result.get('ok'):
            return ('❌ Заказ не передан в тему: %s' % ЭСК(str(result.get('error') or '')),
                    None)
        return ('🛰 <b>Заказ передан в тему</b>\n\n%s · <code>%s</code>\n'
                'Тема: <code>%s</code>\nСообщение: <code>%s</code> · закреплено\n\n'
                'Дальше в этой теме отвечает Hermes.'
                % (ЭСК(str(order.get('title') or '')), ЭСК(str(external_id)),
                   ЭСК(str(result.get('thread_id'))), ЭСК(str(result.get('message_id')))),
                None)

    if action == 'close':
        result = chat_topics.close_topic(chat_id, source, external_id)
        if not result.get('ok'):
            return ('❌ Тему не закрыл: %s' % ЭСК(str(result.get('error') or '')), None)
        return ('🔒 Тема закрыта: <code>%s</code>\n\nЗаказ можно вернуть кнопкой «Открыть тему заново».'
                % ЭСК(str(result.get('name') or '')), None)

    if action == 'reopen':
        result = chat_topics.reopen_topic(chat_id, source, external_id)
        if not result.get('ok'):
            return ('❌ Тему не открыл: %s' % ЭСК(str(result.get('error') or '')), None)
        return ('♻️ Тема снова открыта: <code>%s</code>' % ЭСК(str(result.get('name') or '')),
                None)

    if action == 'send':
        order = _заказ_по_source(source, external_id)
        if not order:
            return ('❌ Заказ не найден; в тему не писал.', None)
        brief = chat_handoff.build_brief(order, order.get('evaluation') or {})
        result = chat_topics.send_to_topic(chat_id, source, external_id, brief, pin=True)
        if not result.get('ok'):
            return ('❌ В тему не записал: %s' % ЭСК(str(result.get('error') or '')), None)
        return ('✉️ Сообщение отправлено в тему <code>%s</code>' % ЭСК(str(result.get('thread_id'))),
                None)

    if action == 'bind':
        import order_topics
        order = _заказ_по_source(source, external_id)
        if not order:
            return ('❌ Заказ не найден; привязку не делал.', None)
        # Владелец мог создать топик руками: даём выбрать из тех, что видит шлюз.
        known = [r for r in order_topics.list_topic_sessions(chat_id)
                 if r.get('thread_id')]
        if not known:
            return ('🔗 <b>Нет топиков для привязки</b>\n\n'
                    'В группе пока нет тем, у которых есть своя сессия шлюза. '
                    'Создай топик вручную и напиши в нём одно сообщение — после этого '
                    'он появится здесь.', None)
        rows = [_кн('🔗 Топик %s · сообщений %s' % (r['thread_id'], r.get('messages', 0)),
                    'topic:bindto:%s:%s:%s' % (source, external_id, r['thread_id']))
                for r in known[:10]]
        rows.append(_кн('⬅️ К заказу', 'order_pk:%s' % (order.get('id') or '')))
        return ('🔗 <b>Какой топик связать с заказом?</b>\n\n'
                '%s · <code>%s</code>\n\nПодсказка: у каждого топика своя сессия и своя история.'
                % (ЭСК(str(order.get('title') or '')), ЭСК(str(external_id))),
                {'inline_keyboard': rows})

    if action == 'bindto':
        import order_topics
        order = _заказ_по_source(source, external_id)
        if not order:
            return ('❌ Заказ не найден; привязку не делал.', None)
        thread = str(topic_thread or '').strip()
        if not thread:
            return ('❌ Не передан номер топика; привязку не делал.', None)
        result = order_topics.bind(chat_id, source, external_id, thread)
        sess = result.get('session') or {}
        if not sess.get('ok'):
            return ('🔗 <b>Топик привязан, но сессия шлюза не найдена</b>\n\n'
                    'Топик <code>%s</code> · причина: %s\n\n'
                    'Напиши в этом топике одно сообщение — сессия появится.'
                    % (ЭСК(thread), ЭСК(str(sess.get('error') or '—'))), None)
        return ('🔗 <b>Заказ связан с топиком</b>\n\n'
                '%s · <code>%s</code>\nТопик: <code>%s</code>\n'
                'Сессия шлюза: <code>%s</code> · сообщений в ней: %s\n\n'
                'Теперь всё, что пишут в этой теме, идёт в эту сессию.'
                % (ЭСК(str(order.get('title') or '')), ЭСК(str(external_id)),
                   ЭСК(thread), ЭСК(str(sess.get('session_id'))), sess.get('messages', 0)),
                None)

    return ('❌ Неизвестное действие с темой.', None)


def _топики_заказа(source, external_id, chat, user_id):
    """Топик (подгруппа) для заказа: создать или открыть существующий."""
    import chat_topics
    order = _заказ_по_source(source, external_id)
    if not order:
        return ('❌ Заказ не найден; тему не создавал.', None)
    chat_id = chat_topics._chat(None)
    rights = chat_topics.forum_status(chat_id)
    existing = chat_topics.get_topic(chat_id, source, external_id)
    rows = []
    if existing:
        thread = existing.get('message_thread_id')
        rows.append(_кн('✉️ Написать в тему', 'topic:send:%s:%s' % (source, external_id)))
        rows.append(_кн('🛰 Передать заказ в тему', 'topic:handoff:%s:%s' % (source, external_id)))
        if existing.get('status') == 'closed':
            rows.append(_кн('♻️ Открыть тему заново', 'topic:reopen:%s:%s' % (source, external_id)))
        else:
            rows.append(_кн('🔒 Закрыть тему', 'topic:close:%s:%s' % (source, external_id)))
        rows.append(_кн('⬅️ К заказу', 'order_pk:%s' % (order.get('id') or '')))
        return ('🗂 <b>Тема заказа уже есть</b>\n\n'
                '%s · <code>%s</code>\nТема: <code>%s</code> (id <code>%s</code>)\n'
                'Статус: %s'
                % (ЭСК(str(order.get('title') or '')), ЭСК(str(external_id)),
                   ЭСК(str(existing.get('name') or '')), ЭСК(str(thread)),
                   ЭСК(str(existing.get('status') or ''))),
                {'inline_keyboard': rows})
    if not rights.get('ready'):
        steps = []
        if not rights.get('is_forum'):
            steps.append('1. Настройки группы → <b>Темы</b> → включить.')
        if not rights.get('can_manage_topics'):
            number = len(steps) + 1
            steps.append('%d. Администраторы → бот <code>%s</code> → включить право '
                         '«Управление темами» (Управление topics).'
                         % (number, ЭСК(str(rights.get('bot_id') or '—'))))
        return ('🗂 <b>Темы (топики) недоступны</b>\n\nПричина: %s\n\n'
                'Что сделать в Telegram (займёт полминуты):\n%s\n\n'
                'После этого кнопка «Создать тему» заработает.'
                % (ЭСК(str(rights.get('reason') or 'нет прав')), '\n'.join(steps)),
                {'inline_keyboard': [_кн('⬅️ К заказу', 'order_pk:%s' % (order.get('id') or ''))]})
    rows.append(_кн('🗂 Создать тему заказа', 'topic:make:%s:%s' % (source, external_id)))
    rows.append(_кн('🔗 Привязать топик к заказу', 'topic:bind:%s:%s' % (source, external_id)))
    rows.append(_кн('⬅️ К заказу', 'order_pk:%s' % (order.get('id') or '')))
    return ('🗂 <b>Тема заказа</b>\n\n%s · <code>%s</code>\n\n'
            'Группа настроена как форум, у бота есть право управления темами.\n'
            'Создам тему «%s».'
            % (ЭСК(str(order.get('title') or '')), ЭСК(str(external_id)),
               ЭСК(str(chat_topics.topic_name(order)))),
            {'inline_keyboard': rows})


def _топики_меню(chat, user_id):
    """Список тем заказов: статус форума, тема, сессия шлюза, число сообщений."""
    import chat_handoff
    import chat_topics
    import order_topics
    rows = chat_topics.list_topics(None)
    chat_id = chat_topics._chat(None)
    rights = chat_topics.forum_status(chat_id)
    sessions = {r["thread_id"]: r for r in order_topics.list_topic_sessions(chat_id)}
    lines = ['🗂 <b>Темы заказов</b>']
    lines.append('Группа как форум: %s · право бота: %s'
                 % ('да' if rights.get('is_forum') else 'нет',
                    'есть' if rights.get('can_manage_topics') else 'нет'))
    if not rights.get('ready'):
        lines.append('Причина: %s' % ЭСК(str(rights.get('reason') or '—')))
    if not rows:
        lines.append('\nТем пока нет. Открой заказ и нажми «🗂 Тема заказа».')
    else:
        lines.append('')
        for row in rows[:20]:
            thread = str(row.get('message_thread_id') or '')
            sess = sessions.get(thread) or {}
            lines.append('• <code>%s</code> · %s\n  тема <code>%s</code> · статус %s · '
                         'сессия %s · сообщений %s'
                         % (ЭСК(thread), ЭСК(str(row.get('name') or '')),
                            ЭСК(thread), ЭСК(str(row.get('status') or '')),
                            ЭСК(str(sess.get('session_id') or '—')[:24]),
                            sess.get('messages', 0)))
    if sessions:
        orphan = [s for s in sessions.values() if s['thread_id'] not in
                  {str(r.get('message_thread_id') or '') for r in rows}]
        if orphan:
            lines.append('\nТемы без привязки к заказу:')
            for s in orphan[:10]:
                lines.append('• топик <code>%s</code> · сессия <code>%s</code> · сообщений %s'
                             % (ЭСК(s['thread_id']), ЭСК(str(s.get('session_id') or '')[:24]),
                                s.get('messages', 0)))
    buttons = []
    for row in rows[:20]:
        data = 'topic:open:%s:%s' % (row.get('source') or '', row.get('external_id') or '')
        if len(data.encode('utf-8')) <= 64:
            buttons.append([_кн('▶ %s' % str(row.get('external_id') or ''), data)[0]])
    buttons.append([_кн('🗂 Создать темы всем готовым', 'topics:makeall')[0]])
    buttons.append([_кн('⬅️ Меню', 'menu:root')[0]])
    return ('\n'.join(lines), {'inline_keyboard': buttons})


def _передать_шлюзу(source, external_id, chat, user_id):
    """Хендофф заказа: чистим наш чат, шлём выжимку, закрепляем, дальше шлюз."""
    import chat_handoff
    order = _заказ_по_source(source, external_id)
    if not order:
        return ('❌ Заказ не найден; шлюзу ничего не передавал.', None)
    evaluation = order.get('evaluation') or {}
    if isinstance(evaluation, str):
        try:
            evaluation = json.loads(evaluation) if evaluation.strip().startswith('{') else {}
        except Exception:
            evaluation = {}
    result = chat_handoff.handoff(order, evaluation=evaluation, chat=chat_handoff.exec_chat())
    if not result.get('ok'):
        return ('❌ Заказ не передан шлюзу: %s. История чата не тронута.'
                % (result.get('error') or 'неизвестная ошибка'), None)
    cleaned = result.get('cleaned') or {}
    lines = [
        '🛰 <b>Заказ передан шлюзу</b>',
        '%s · <code>%s</code>' % (order.get('source', ''), order.get('external_id', '')),
        '✉️ Сообщение: <code>%s</code>%s' % (
            result.get('message_id') or '—',
            ' · закреплено' if result.get('pinned') else ' · НЕ закреплено'),
        '🧹 История: удалено %s, не удалено %s' % (
            cleaned.get('deleted', 0), cleaned.get('failed', 0)),
        '',
        'Дальше в шлюз-чате отвечает Hermes. Кнопка ниже вернёт этот заказ в работу.',
    ]
    rows = [[_кн('▶ Вернуть в работу', 'history:resume:%s:%s' % (source, external_id))],
            [_кн('⬅️ Заказы', 'menu:orders')]]
    return ('\n'.join(lines), {'inline_keyboard': rows})


def _starter_files(order):
    """Файлы заказа для передачи агенту (пусто, если нет)."""
    try:
        import tg_notify as _tg
        return _tg._вложения(dict(order))
    except Exception:
        return []


def _оценка_заказа(order):
    """Оценка pass2 из analysis_json — для карточки агента."""
    try:
        analysis = json.loads(order.get("analysis_json") or "{}")
        return analysis.get("pass2") or None
    except Exception:
        return None


def graduation_command(order, chat_id, user_id):
    """Выпуск шаблона из выполненного заказа: только владелец.

    Сессия заказа → дистиллят (скилл + память) → новый профиль Hermes как
    шаблон для похожих заказов. Имя спрашиваем ForceReply.
    """
    if str(chat_id) != profile_graduation.ORDER_CHAT_ID:
        return ('Собрать шаблон может только владелец в чате заказов.', меню_клавиатура())
    _start_profile_input(chat_id, user_id, 'grad_name',
                         '🎓 <b>Шаблон из заказа</b>\n\nПришли имя шаблона '
                         'латиницей (например <code>instagram-design</code>) — '
                         'соберу из этой сессии скилл и память и создам '
                         'профиль-шаблон.', source=str(order.get('id') or ''))
    return (None, None)

#: Профили, которые НЕ являются шаблонами: служебные и профили прошлых
#: заказов (их создаёт конвейер под каждый заказ, выбирать их заново незачем).
_SERVICE = {"hermesworker", "slug"}

#: Иконка по профилю: если шаблон выпущен из заказа — берём иконку его типа,
#: иначе по названию. Всё остальное — нейтральная папка.
_ICON_BY_NAME = {
    "design": "🎨", "dev": "💻", "text": "✍️", "browser": "🕸️",
    "retouch": "🖌️",
}


def real_profiles() -> list:
    """Реальные профили Hermes для меню «Взять в работу».

    Владелец: «Весь каталог. Не выдумывай. Все реальные профили выводятся —
    когда я нажимаю „Взять в работу!“». Берём то, что реально есть на диске
    (`hermes profile list`), без выдуманных записей.

    Профили прошлых заказов (`ord-*`) не показываем: это chariot одного заказа,
    а не шаблон. Их всё ещё видно в «Профилях» на портале.
    """
    try:
        import profile_switch
        rows = profile_switch.MANAGER.profiles()
    except Exception:
        return []

    # Иконки и типы из каталога шаблонов — если профиль выпущен как шаблон.
    meta_by_name = {}
    try:
        import profile_store
        for t in profile_store.list_templates():
            meta_by_name[t.get("name")] = t
    except Exception:
        pass

    out = []
    for p in rows:
        name = str(p.get("name") or "")
        if not name or name in _SERVICE or name.startswith("ord-"):
            continue
        meta = meta_by_name.get(name) or {}
        kind = str(meta.get("kind") or "")
        icon = _ICON_BY_NAME.get(name) or _ICON_BY_NAME.get(kind) or "🗂️"
        out.append({
            "name": name,
            "title": str(p.get("description") or name)[:90],
            "model": str(p.get("model") or ""),
            "skills": int(p.get("skills") or 0),
            "icon": icon,
            "is_template": bool(meta),
            "status": str(meta.get("status") or ""),
        })
    # Шаблоны-выпуск вперёд, потом остальные по числу скиллов.
    out.sort(key=lambda x: (not x["is_template"], -x["skills"], x["name"]))
    return out


def _меню_сбора(order, mode: str):
    """Опции быстрого запуска нового пейплайна из пустого профиля.

    mode='fresh'    — с нуля: MLL-оценка + копирование материалов + файлы;
    mode='frombase' — собрать набор скиллов из внешней базы по ТЗ заказа.
    """
    pk = str(order.get('id') or '')
    title = str(order.get('title') or '')[:110]
    if mode == 'fresh':
        files = _starter_files(order)
        eval_ = _оценка_заказа(order)
        text = (
            '🆕 <b>С нуля</b>\n\n'
            'Заказ: <b>%s</b>\n'
            '📎 Файлов: %s · 🧠 MLL: %s\n\n'
            'Будет создан изолированный профиль `empty` + топик, '
            'скопированы материалы, run MLL-прогон и бит вложений. '
            'Корневой сценарий QA подключится автоматически.'
            % (ЭСК(title), len(files or []),
               ЭСК(str((eval_ or {}).get('score', '—'))[:12])))
        rows = [
            _кн('▶ Запустить с нуля', 'launch:fresh:' + pk),
            _кн('🧱 Из базы скиллов', 'frombase:' + pk),
            _кн('⬅️ К профилям', 'take:' + pk),
        ]
    else:
        import pipeline_composer as pc
        try:
            candidates = pc._кандидаты_из_базы(order)
        except Exception:
            candidates = []
        # MLL подгоняет кандидатов под ТЗ: формирует пейплайн, проверки, оценки.
        plan = pc.compose(order, candidates)
        text = ('🧱 <b>Собрать из базы скиллов</b>\n\n'
                'Заказ: <b>%s</b>\n'
                'MLL подобрал <b>%s</b> скиллов из %s кандидатов '
                '(источник: %s).\n'
                'Шагов пейплайна: %s · проверок: %s\n\n'
                'Оценки: ТЗ %s / тех %s / сдача %s.\n'
                'Ниже — отобранные скиллы. Запуск соберёт новый профиль '
                'с пейплайном, проверками и корневым QA-сценарием.'
                % (ЭСК(title), len(plan['skills']), len(candidates),
                   ЭСК(plan['source']), len(plan['pipeline']), len(plan['checks']),
                   plan['score'].get('match', '—'), plan['score'].get('technical', '—'),
                   plan['score'].get('ready', '—')))
        rows = []
        for name in plan['skills']:
            data = 'basecopy:%s:%s' % (pk, name)
            if len(data.encode('utf-8')) <= 64:
                rows.append(_кн('🧩 ' + name[:40], data))
        rows.extend([
            _кн('▶ Запустить собранный пейплайн', 'launch:base:' + pk),
            _кн('🆕 С нуля', 'fresh:' + pk),
            _кн('⬅️ К профилям', 'take:' + pk),
        ])
    return text, {'inline_keyboard': rows}


def _меню_шаблонов(order):
    """Кнопки каталога профилей под заказом: реальные профили Hermes.

    Владелец: «Весь каталог. Все реальные профили выводятся — когда я нажимаю
    „Взять в работу!“».
    """
    items = real_profiles()
    pk = str(order.get('id') or '')
    rows = []
    for it in items:
        mark = '★ ' if it['is_template'] else ''
        label = '%s %s%s · 🧩%d' % (it['icon'], mark, it['name'], it['skills'])
        rows.append(_кн(label[:70], 'takes:%s:%s' % (pk, it['name'])))
        # Пустой профиль — точка входа в НОВЫЙ пейплайн. Даём два быстрых
        # варианта вместо ручного конструирования с нуля каждый раз.
        if str(it.get('name') or '') == 'empty':
            rows.append(_кн('🆕 С нуля (MLL + файлы)', 'fresh:' + pk))
            rows.append(_кн('🧱 Собрать из скилов из базы', 'frombase:' + pk))
    if not rows:
        rows.append(_кн('⚠️ Профилей нет', 'menu:orders'))
    rows.append(_кн('⬅️ Назад к заказу', 'order:%s' % pk))
    text = ('🎯 <b>Выбор профиля</b> под заказ <code>%s</code>\n\n'
            '<b>%s</b>\n\n'
            '★ — готовый шаблон (выпущен из заказа). Остальные — рабочие '
            'профили Hermes с их моделью и скиллами.'
            % (ЭСК(order.get('external_id') or ''),
               ЭСК(order.get('title') or '')[:120]))
    return (text, {'inline_keyboard': rows})


def _кнопки_заказа(order):
    """Карточка заказа: пользовательский поток + кнопка «Техника».

    Potok: Каталог агентов → Взять в работу → (агент) → Закрытие.
    Профиль/шлюз/топики/шаблон спрятаны в «🛠 Техника заказа».
    """
    # Единый интерфейс оформления для всех 4 бирж — через marketplace_adapter.
    import marketplace_adapter as ma
    ID = str(order['external_id'])
    assigned = order_assignment.get_assignment(str(order['source']), ID)
    return ma.notification_keyboard(order), assigned


def _меню_техники_заказа(pk):
    """Технические действия по заказу — внутри карточки."""
    order = None
    try:
        order = order_views.by_id(int(pk))
    except Exception:
        pass
    src = str((order or {}).get('source') or 'workzilla')
    eid = str((order or {}).get('external_id') or pk)
    rows = []
    exists = order_profiles.get(src, eid)
    if exists:
        rows.append(_кн('🧠 Профиль: %s' % exists['profile_name'],
                        'history:resume:%s:%s' % (src, eid)))
    elif pk.isdigit():
        rows.append(_кн('🧠 Создать профиль заказа', 'order_profile:' + pk))
    if pk.isdigit():
        rows.append(_кн('🎓 Собрать шаблон из заказа', 'graduate:' + pk))
    rows.extend([
        _кн('🛰 Передать шлюзу', 'handoff:%s:%s' % (src, eid)),
        _кн('🗂 Тема заказа', 'topic:%s:%s' % (src, eid)),
        _кн('✉️ Отправить результат', 'send:' + eid),
        _кн('⬅️ К заказу', 'order_pk:' + pk),
    ])
    return ('🛠 <b>Техника заказа</b>'), {'inline_keyboard': rows}


def _профили_шаблоны_заказа(pk):
    """Выбор шаблона, из которого собрать профиль этого заказа."""
    rows=[]
    for p in profile_switch.MANAGER.profiles():
        data='order_profile_make:%s:%s' % (pk,p['name'])
        if len(data.encode('utf-8'))<=64:
            rows.append(_кн('%s · %s' % (p['name'],p['model']),data))
    rows.append(_кн('⬅️ К заказу','order_pk:'+pk))
    return {'inline_keyboard':rows}


def _создать_профиль_заказа(pk, template, chat, user_id):
    if str(chat)!=profile_switch.ORDER_CHAT_ID:
        return ('Создавать профиль заказа может только владелец в чате заказов.',None)
    order=_заказ_по_pk(pk)
    if not order:
        return ('❌ Заказ не найден; профиль не создавал.',None)
    result=order_profiles.provision(order,template,chat_id=chat,user_id=user_id)
    if not result.get('ok'):
        return ('❌ '+str(result.get('message') or 'Не удалось создать профиль заказа.'),None)
    _послать(chat,'✅ %s' % ЭСК(str(result.get('message') or '')))
    _послать(chat,'📂 Материалы: <code>%s</code>' % ЭСК(
        str((result.get('materials') or {}).get('profile_dir') or '')))
    return (None,None)


def _кнопки_черновика(draft_id):
    return {'inline_keyboard': [[
        _кн('✏️ Отредактировать', 'reply_edit:'+draft_id)[0],
        _кн('🚀 Откликнуться', 'respond:'+draft_id)[0],
    ]]}


def _вернуть_поиск_после_отклика(draft_id, chat, триггер):
    """Пауза-контроль перед возвратом в поиск.

    Вкладка отклика должна остаться на экране N секунд (по умолчанию 10),
    иначе владелец видит только мигание: страница открылась и сразу закрылась.
    """
    import cycle
    _подождать_перед_поиском()
    cycle.переключить('search', триггер)


def _ссылка_на_переписку(order, draft):
    """Канонический URL страницы заказа на бирже — она же содержит переписку."""
    source = str((order or {}).get('source') or (draft or {}).get('source') or '').lower()
    external = str((order or {}).get('external_id') or (draft or {}).get('external_id') or '')
    digits = ''.join(ch for ch in external if ch.isdigit())
    if source == 'workzilla' and digits:
        return 'https://client.work-zilla.com/freelancer/' + digits
    return str((order or {}).get('project_url') or '')


def _отправить_подтверждение_отклика(chat, draft, order):
    """Скриншот подсказки биржи + ссылка на переписку после успешного отклика.

    Владелец: «отправлять скриншот нужного отклика + ссылку». Скриншот кладёт
    сам `bid.ts` рядом со скриптом (`bid-<id>.png`); ссылку строим из
    source-qualified ID и дополнительно сохраняем её в БД, чтобы карточка
    заказа и Telegram показывали одно и то же обсуждение.
    """
    import offer_drafts
    url = _ссылка_на_переписку(order, draft)
    if url:
        try:
            offer_drafts.save_response_thread(order or {}, draft or {}, url)
        except Exception:
            pass
        _api('sendMessage', {
            'chat_id': chat,
            'text': '🔗 Переписка по заказу <code>%s</code>: %s' % (
                ЭСК(str((draft or {}).get('external_id') or '')),
                ЭСК(url)),
            'parse_mode': 'HTML',
            'disable_web_page_preview': False,
        })
    снимок = BID_SCREENSHOT_DIR / ('bid-%s.png' % ''.join(
        ch for ch in str((draft or {}).get('external_id') or '') if ch.isdigit()))
    if снимок.is_file() and снимок.stat().st_size > 0:
        _api('sendPhoto', {
            'chat_id': chat,
            'photo': str(снимок),
            'caption': '📸 Скриншот отклика на бирже',
        })


def _пауза_перед_поиском() -> int:
    """Сколько секунд держать вкладку отклика до возврата в поиск.

    Владелец (17.11): «отклик страница открывается и моментально закрывается,
    переключает дальше на поиск. Давай для подтверждения контроля в момент
    отправки отклика 10 секунд паузы». Ноль/мусор трактуем как значение по
    умолчанию: именно ноль давал мгновенное закрытие.
    """
    import os
    try:
        значение = int(str(os.environ.get("RESPONSE_HOLD_SECONDS") or "").strip() or 10)
    except Exception:
        значение = 10
    if значение <= 0:
        значение = 10
    return min(120, значение)


def _подождать_перед_поиском(секунд: int | None = None) -> int:
    """Пауза перед переходом в поиск — чтобы владелец увидел результат."""
    задержка = _пауза_перед_поиском() if секунд is None else max(0, int(секунд))
    if задержка:
        time.sleep(задержка)
    return задержка


def _кнопки_возврата_в_поиск(draft_id):
    return {'inline_keyboard': [[
        _кн('↩️ Вернуть поиск без повтора', 'response_resume:'+str(draft_id))[0],
    ]]}


def _текст_черновика(order, draft):
    import bids, mll_reply
    from marketplace_names import marketplace_name
    source=ЭСК(marketplace_name(order.get('source')))
    title=ЭСК(order.get('title') or 'заказ')
    ext=ЭСК(order.get('external_id') or '')
    body=ЭСК(draft.get('draft_text') or '')
    text='✉️ <b>Черновик отклика</b> · %s · <code>%s</code>\n<b>%s</b>\n\n%s' % (source,ext,title,body)
    if bids.effective_mode()!='live':
        text+='\n\n⚠️ <b>Режим %s:</b> утверждение сейчас не отправит сообщение на биржу.' % ЭСК(bids.effective_mode())
    pass2=mll_reply._analysis(order)
    risk=pass2.get('customer_risk_score')
    if isinstance(risk,int) and not isinstance(risk,bool) and 1<=risk<=10:
        risk_line='⚠️ <b>Риск клиента: %s/10</b>' % risk
        reasons=pass2.get('customer_risk_reasons') or []
        if reasons:
            risk_line += chr(10) + chr(10).join('• '+ЭСК(x) for x in reasons[:3])
    else:
        risk_line='⚠️ <b>Риск клиента: н/д</b> — недостаточно публичных данных'
    text += chr(10) * 2 + risk_line
    return text


def _отправить_черновик(order, draft):
    chat=draft.get('telegram_chat_id') or profile_switch.ORDER_CHAT_ID
    msg=_api('sendMessage',{'chat_id':chat,'text':_текст_черновика(order,draft),
        'parse_mode':'HTML','disable_web_page_preview':True,
        'reply_markup':_кнопки_черновика(str(draft['id']))})
    if msg.get('ok'):
        import offer_drafts
        offer_drafts.attach_message(str(draft['id']),chat,msg['result']['message_id'])
    return msg


def _сгенерировать_черновик_в_фоне(order, draft_id, chat, prebuilt_result=None):
    import mll_reply, offer_drafts
    try:
        result=prebuilt_result if isinstance(prebuilt_result,dict) else mll_reply.generate_reply(order)
        if not mll_reply.validate_draft(str(result.get('text') or '')):
            raise ValueError('Сохранённый/сгенерированный текст отклика не прошёл проверку.')
        if order.get('source')=='kwork' and len(result['text'])<150:
            raise ValueError('Kwork требует текст отклика не короче 150 символов; запросите новый вариант.')
        if not offer_drafts.finish_generation(draft_id,result):
            return
        draft=offer_drafts.get(draft_id)
        draft['telegram_chat_id']=str(chat)
        response=_отправить_черновик(order,draft)
        if not response.get('ok'):
            _api('sendMessage',{'chat_id':chat,'text':'Черновик создан, но Telegram не подтвердил его отправку. Нажми «Откликнуться» ещё раз после проверки.'})
    except Exception as exc:
        offer_drafts.fail_generation(draft_id,str(exc))
        _api('sendMessage',{'chat_id':chat,'text':'❌ Не удалось подготовить черновик MLL: '+ЭСК(str(exc)[:240])})


def _начать_отклик(pk, chat, user_id):
    if str(chat)!=profile_switch.ORDER_CHAT_ID:
        return ('Отклик доступен только владельцу в чате заказов.',None)
    order=_заказ_по_pk(pk)
    if not order:
        return ('❌ Заказ не найден.',None)
    if str(order.get('status') or '')!='ready':
        return ('Отклик не подготовлен: заказ уже не в статусе ready.',None)
    if str(order.get('source') or '').lower() not in {'workzilla','kwork','fl','insolvo'}:
        return ('Для этой биржи генерация отклика не подключена.',None)
    import offer_drafts
    if offer_drafts.existing_bid(order['source'],order['external_id']):
        return ('Отклик по этому заказу уже отправлялся или его результат требует проверки; повтор не создан.',None)
    draft,created=offer_drafts.reserve(order)
    if not created:
        if draft.get('status')=='draft' and not draft.get('telegram_message_id'):
            draft['telegram_chat_id']=str(chat)
            response=_отправить_черновик(order,draft)
            if response.get('ok'):
                return ('Черновик повторно показан; новый MLL-вызов не делал.',None)
            return ('Черновик сохранён, но Telegram пока не подтвердил сообщение.',None)
        return ('Черновик по этому заказу уже готовится или ожидает решения. Повторный MLL-вызов не запущен.',None)
    import mll_reply
    pass2=mll_reply._analysis(order)
    saved_reply=str(pass2.get('reply_draft') or '').strip()
    prebuilt_result=None
    if saved_reply and mll_reply.validate_draft(saved_reply) and (order.get('source')!='kwork' or len(saved_reply)>=150):
        prebuilt_result={'text':saved_reply,'model':pass2.get('model'),'prompt_hash':None,'cost_usd':None}
        _послать(chat,'⏳ Использую сохранённый черновик оценки; повторной генерации не будет…')
    else:
        _послать(chat,'⏳ Старый заказ без пригодного черновика: готовлю отклик одним MLL-вызовом…')
    threading.Thread(target=_сгенерировать_черновик_в_фоне,
        args=(order,str(draft['id']),chat,prebuilt_result),daemon=True,name='bid-draft-'+str(draft['id'][:8])).start()
    return (None,None)


def _начать_редактирование_отклика(draft_id, chat, user_id):
    if str(chat)!=profile_switch.ORDER_CHAT_ID:
        return ('Редактировать отклик может только владелец в чате заказов.',None)
    import offer_drafts
    draft=offer_drafts.get(draft_id)
    if not draft or draft.get('status') not in {'draft','test_prepared'}:
        return ('Этот черновик уже нельзя редактировать.',None)
    if not draft.get('telegram_message_id'):
        order=_заказ_по_pk(str(draft.get('market_project_id') or ''))
        if not order or order.get('source')!=draft.get('source') or order.get('external_id')!=draft.get('external_id'):
            return ('Не удалось безопасно сопоставить черновик с заказом.',None)
        draft['telegram_chat_id']=str(chat)
        sent=_отправить_черновик(order,draft)
        if not sent.get('ok'):
            return ('Черновик сохранён в БД, но отдельную карточку Telegram создать не удалось.',None)
        draft=offer_drafts.get(draft_id)
        if not draft or not draft.get('telegram_message_id'):
            return ('Карточка отклика отправлена, но её ID не сохранился; повторное редактирование остановлено.',None)
    response=_api('sendMessage',{'chat_id':chat,
        'text':'Ответь на это сообщение полным исправленным текстом отклика. Он заменит черновик; сообщение заказчику пока не отправляется.',
        'reply_to_message_id':draft.get('telegram_message_id'),
        'reply_markup':{'force_reply':True,'input_field_placeholder':'Новый текст отклика'}})
    if not response.get('ok'):
        return ('Telegram не принял запрос на редактирование.',None)
    with _PENDING_LOCK:
        _PENDING_BID_EDITS[str(user_id)]={'chat_id':str(chat),'draft_id':str(draft_id),
            'prompt_id':response['result']['message_id'],'expires':time.time()+900}
    return (None,None)


def _обновить_сообщение_черновика(order, draft):
    import offer_drafts
    chat=draft.get('telegram_chat_id') or profile_switch.ORDER_CHAT_ID
    old_message_id=draft.get('telegram_message_id')
    if not old_message_id:
        return bool(_отправить_черновик(order,draft).get('ok'))
    payload={'chat_id':chat,'message_id':int(old_message_id),
        'text':_текст_черновика(order,draft),'parse_mode':'HTML','disable_web_page_preview':True,
        'reply_markup':_кнопки_черновика(str(draft['id']))}
    response=_api('editMessageText',payload)
    if response.get('ok'):
        return True
    sent=_отправить_черновик(order,draft)
    if sent.get('ok') and old_message_id:
        _api('editMessageReplyMarkup',{'chat_id':chat,'message_id':int(old_message_id),
            'reply_markup':{'inline_keyboard':[]}})
        return True
    return False


def _handle_bid_edit(message):
    user=str((message.get('from') or {}).get('id',''))
    chat=str((message.get('chat') or {}).get('id',''))
    if chat!=profile_switch.ORDER_CHAT_ID:
        return False
    with _PENDING_LOCK:
        pending=_PENDING_BID_EDITS.get(user)
    if not pending or pending.get('chat_id')!=chat:
        return False
    if time.time()>pending.get('expires',0):
        with _PENDING_LOCK: _PENDING_BID_EDITS.pop(user,None)
        return False
    if (message.get('reply_to_message') or {}).get('message_id')!=pending.get('prompt_id'):
        return False
    text=(message.get('text') or '').strip()
    if text.lower() in {'/cancel','cancel'}:
        with _PENDING_LOCK: _PENDING_BID_EDITS.pop(user,None)
        _послать(chat,'Редактирование отклика отменено; исходный черновик сохранён.')
        return True
    import mll_reply, offer_drafts
    if not mll_reply.validate_draft(text):
        _послать(chat,'Текст должен быть от 20 до 3000 символов. Черновик не изменён.')
        return True
    draft=offer_drafts.get(pending['draft_id'])
    if not draft or draft.get('status')!='draft':
        _послать(chat,'Черновик уже нельзя изменить.')
        with _PENDING_LOCK: _PENDING_BID_EDITS.pop(user,None)
        return True
    before=dict(draft)
    if draft.get('source')=='kwork' and len(text)<150:
        _послать(chat,'Для Kwork описание отклика должно быть не короче 150 символов. Черновик не изменён.')
        return True
    if not offer_drafts.edit(pending['draft_id'],text):
        _послать(chat,'Не удалось сохранить исправленный текст; прежний черновик сохранён.')
        return True
    draft=offer_drafts.get(pending['draft_id'])
    order=_заказ_по_pk(str(draft['market_project_id']))
    if not order or not _обновить_сообщение_черновика(order,draft):
        offer_drafts.edit(pending['draft_id'],before['draft_text'])
        _послать(chat,'Telegram не подтвердил обновление карточки. Сохранён прежний вариант; новый текст не будет отправлен.')
        with _PENDING_LOCK: _PENDING_BID_EDITS.pop(user,None)
        return True
    with _PENDING_LOCK: _PENDING_BID_EDITS.pop(user,None)
    _послать(chat,'✅ Текст черновика обновлён. Заказчику ничего не отправлено.')
    return True



def _работник_отправки_отклика(draft_id, chat, response_mode):
    import offer_drafts, bids, mll_reply, response_settings, re, shutil, subprocess, cycle
    draft=offer_drafts.get(draft_id)
    if not draft:
        _послать(chat,'❌ Черновик не найден; ответ не запускался.')
        return
    order=_заказ_по_pk(str(draft.get('market_project_id') or ''))
    if not order or order.get('source')!=draft.get('source') or order.get('external_id')!=draft.get('external_id'):
        offer_drafts.record_check(draft_id,'unknown','source_qualified_order_lookup_mismatch')
        offer_drafts.set_status(draft_id,'send_failed','source-qualified order lookup mismatch')
        _послать(chat,'❌ Заказ не прошёл повторную source-qualified проверку.')
        cycle.переключить('search','response_order_lookup_failed')
        return
    if str(order.get('status') or '')!='ready':
        offer_drafts.record_check(draft_id,'closed','order_not_ready')
        offer_drafts.set_status(draft_id,'send_failed','order is no longer ready')
        _послать(chat,'❌ Заказ больше не ready; отклик не запускался.')
        cycle.переключить('search','response_order_not_ready')
        return
    if str(draft.get('source') or '').lower()!='workzilla':
        offer_drafts.return_to_draft(draft_id)
        offer_drafts.record_check(draft_id,'unknown','unsupported_source')
        _послать(chat,'⛔ Автоотклик подключён только для Workzilla.')
        cycle.переключить('search','response_unsupported_source')
        return
    current_mode=str((response_settings.load_settings().get('workzilla') or {}).get('mode') or 'off')
    global_mode=str(bids.effective_mode() or 'off').lower()
    if current_mode!=response_mode or current_mode not in {'test','live'}:
        offer_drafts.return_to_draft(draft_id)
        offer_drafts.record_check(draft_id,'unknown','response_mode_changed_before_browser')
        _послать(chat,'⚠️ Настройка Workzilla изменилась; отправка/заполнение не выполнялись.')
        cycle.переключить('search','response_settings_changed')
        return
    if global_mode not in {'test','live'} or (response_mode=='live' and global_mode!='live'):
        offer_drafts.return_to_draft(draft_id)
        offer_drafts.record_check(draft_id,'unknown','global_bid_mode_blocked')
        _послать(chat,'⛔ Общий BID_MODE блокирует это действие; черновик сохранён.')
        cycle.переключить('search','response_global_gate_blocked')
        return
    match=re.fullmatch(r'(?:WZ-)?(\d+)',str(draft.get('external_id') or ''),re.I)
    if not match or not mll_reply.validate_draft(draft.get('draft_text') or ''):
        offer_drafts.record_check(draft_id,'rejected','invalid_workzilla_id_or_reply_text')
        offer_drafts.set_status(draft_id,'send_failed','invalid Workzilla ID or reply text')
        _послать(chat,'❌ ID заказа или текст отклика не прошёл проверку.')
        cycle.переключить('search','response_input_invalid')
        return
    if offer_drafts.existing_bid(draft['source'],draft['external_id']):
        offer_drafts.record_check(draft_id,'already_applied','existing_source_qualified_bid')
        offer_drafts.set_status(draft_id,'send_failed','existing marketplace bid')
        _послать(chat,'⛔ По этому source+ID уже есть отклик или неопределённая попытка; повтор запрещён.')
        cycle.переключить('search','response_duplicate_blocked')
        return
    claimed=False
    finalized=False
    final_state=None
    if response_mode=='live':
        if not offer_drafts.claim_marketplace(order,draft):
            offer_drafts.record_check(draft_id,'uncertain','marketplace_claim_conflict')
            offer_drafts.set_status(draft_id,'uncertain','marketplace bid claim already exists')
            _api('sendMessage',{'chat_id':chat,'text':'⚠️ Другой процесс мог занять отклик. Повтор заблокирован; проверь Workzilla.',
                'reply_markup':_кнопки_возврата_в_поиск(draft_id)})
            return
        claimed=True
    offer_drafts.record_check(draft_id,'checking','workzilla_preflight_start')
    reply_file=BID_DRAFT_DIR/(str(draft_id)+'.txt')
    try:
        BID_DRAFT_DIR.mkdir(parents=True,exist_ok=True)
        reply_file.write_text(draft['draft_text'],encoding='utf-8')
        bun=shutil.which('bun') or r'C:\Users\Administrator\.bun\bin\bun.exe'
        args=[bun,'bid.ts',match.group(1),str(reply_file),
              '--response-mode='+response_mode,'--global-mode='+global_mode,'--owner-approved']
        if response_mode=='test':
            args.append('--fill-only')
        try:
            result=subprocess.run(args,cwd=r'C:\Users\Administrator\browser-automation',
                capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=900)
            output=(result.stdout or '')+'\n'+(result.stderr or '')
        except subprocess.TimeoutExpired:
            if claimed:
                offer_drafts.record_marketplace_result(order,draft,'uncertain','Workzilla worker timed out after submission path started')
                saved=offer_drafts.get(draft_id)
                if not saved or saved.get('status')!='uncertain' or saved.get('last_check_result')!='uncertain':
                    raise RuntimeError('timeout uncertainty state failed database read-back')
                finalized=True
                final_state='uncertain'
            else:
                offer_drafts.record_check(draft_id,'uncertain','test_fill_timeout')
                offer_drafts.set_status(draft_id,'uncertain','Test form-fill timed out')
            _api('sendMessage',{'chat_id':chat,'text':'⚠️ Результат Workzilla не подтверждён. Повтор запрещён до ручной проверки.',
                'reply_markup':_кнопки_возврата_в_поиск(draft_id)})
            return
        response_result=None
        marker='WORKZILLA_RESPONSE_RESULT:'
        for line in reversed(output.splitlines()):
            if marker in line:
                try:
                    response_result=json.loads(line.split(marker,1)[1].strip())
                    break
                except Exception:
                    continue
        state=str((response_result or {}).get('status') or 'uncertain')
        if response_mode=='test':
            if state=='test_prepared':
                if not offer_drafts.mark_test_prepared(draft_id):
                    raise RuntimeError('test response state claim disappeared')
                saved=offer_drafts.get(draft_id)
                if not saved or saved.get('status')!='test_prepared' or saved.get('last_check_result')!='test_prepared':
                    raise RuntimeError('Test fill state failed database read-back')
                finalized=True
                final_state='test_prepared'
                _api('sendMessage',{'chat_id':chat,
                    'text':'🧪 Форма Workzilla заполнена. Ничего не отправлено; проверь вкладку. Поиск остановлен.',
                    'reply_markup':_кнопки_возврата_в_поиск(draft_id)})
                return
            if state in {'closed','rejected','blocked'}:
                result_code='closed' if state=='closed' else 'rejected'
                offer_drafts.record_check(draft_id,result_code,'test_preflight_'+state)
                if state=='closed':
                    # Биржа закрыла заказ («Задание больше недоступно»): не
                    # возвращаем в draft, иначе следующий тик снова его возьмёт.
                    offer_drafts.mark_unavailable(order,'задание больше недоступно на бирже')
                    offer_drafts.set_status(draft_id,'cancelled','order unavailable on marketplace')
                    _послать(chat,'🚫 Заказ уже закрыт на бирже — снял его с откликов, чтобы не долбить.')
                else:
                    offer_drafts.return_to_draft(draft_id)
                    _послать(chat,'❌ Workzilla не подготовил форму; отправки не было.')
                _вернуть_поиск_после_отклика(draft_id,chat,'response_test_preflight_failed')
                return
            offer_drafts.record_check(draft_id,'uncertain','test_worker_result_missing')
            offer_drafts.set_status(draft_id,'uncertain','Test worker result was not verified')
            _api('sendMessage',{'chat_id':chat,'text':'⚠️ Не удалось подтвердить заполнение формы; отправки не было. Проверь вкладку.',
                'reply_markup':_кнопки_возврата_в_поиск(draft_id)})
            return
        if state=='accepted' and response_result and response_result.get('accept')==0:
            offer_drafts.record_marketplace_result(order,draft,'sent','Workzilla accept result=0; exact task tab read-back confirmed')
            saved=offer_drafts.get(draft_id)
            if not saved or saved.get('status')!='sent' or saved.get('last_check_result')!='accepted':
                raise RuntimeError('sent response state failed database read-back')
            finalized=True
            final_state='sent'
            if draft.get('telegram_message_id'):
                _api('editMessageReplyMarkup',{'chat_id':draft.get('telegram_chat_id') or chat,
                    'message_id':draft.get('telegram_message_id'),'reply_markup':{'inline_keyboard':[]}})
            _послать(chat,'✅ Workzilla подтвердил отклик по <code>%s</code>.' % ЭСК(draft['external_id']))
            _отправить_подтверждение_отклика(chat, draft, order)
            _вернуть_поиск_после_отклика(draft_id,chat,'telegram:response_sent:'+draft_id)
            return
        if state in {'rejected','closed'}:
            if state=='closed':
                # Заказ закрыт биржей: не «send_failed», а снят с откликов —
                # иначе он остался бы в воронке и его снова тянули бы в работу.
                note='Workzilla order unavailable: задание больше недоступно'
                offer_drafts.record_marketplace_result(order,draft,'failed',note)
                saved=offer_drafts.get(draft_id)
                if not saved or saved.get('last_check_result')!='rejected':
                    raise RuntimeError('unavailable order state failed database read-back')
                offer_drafts.mark_unavailable(order,'задание больше недоступно на бирже')
                offer_drafts.set_status(draft_id,'cancelled','order unavailable on marketplace')
                finalized=True
                final_state='cancelled'
                _послать(chat,'🚫 Заказ уже закрыт на бирже — снял его с откликов, чтобы не долбить.')
                _вернуть_поиск_после_отклика(draft_id,chat,'telegram:response_unavailable:'+draft_id)
                return
            note='Workzilla preflight/accept rejected: '+state
            offer_drafts.record_marketplace_result(order,draft,'failed',note)
            saved=offer_drafts.get(draft_id)
            if not saved or saved.get('status')!='send_failed' or saved.get('last_check_result')!='rejected':
                raise RuntimeError('failed response state failed database read-back')
            finalized=True
            final_state='failed'
            _послать(chat,'❌ Workzilla не подтвердил отправку; повтор не выполнялся.')
            _вернуть_поиск_после_отклика(draft_id,chat,'telegram:response_rejected:'+draft_id)
            return
        note='Workzilla result missing or read-back uncertain; manual verification required'
        offer_drafts.record_marketplace_result(order,draft,'uncertain',note)
        saved=offer_drafts.get(draft_id)
        if not saved or saved.get('status')!='uncertain' or saved.get('last_check_result')!='uncertain':
            raise RuntimeError('uncertain response state failed database read-back')
        finalized=True
        final_state='uncertain'
        _api('sendMessage',{'chat_id':chat,'text':'⚠️ Результат Workzilla неопределён. Повтор запрещён до ручной проверки.',
            'reply_markup':_кнопки_возврата_в_поиск(draft_id)})
    except Exception as exc:
        reason='response worker exception: '+type(exc).__name__
        if not finalized:
            try:
                saved=offer_drafts.get(draft_id)
                if saved:
                    saved_state=str(saved.get('status') or '')
                    saved_check=str(saved.get('last_check_result') or '')
                    if (saved_state,saved_check) in {('sent','accepted'),('send_failed','rejected'),('uncertain','uncertain'),('test_prepared','test_prepared')}:
                        finalized=True
                        final_state={'sent':'sent','send_failed':'failed','uncertain':'uncertain','test_prepared':'test_prepared'}[saved_state]
                if not finalized and claimed:
                    offer_drafts.record_marketplace_result(order,draft,'uncertain',reason)
                    saved=offer_drafts.get(draft_id)
                    if saved and saved.get('status')=='uncertain' and saved.get('last_check_result')=='uncertain':
                        finalized=True
                        final_state='uncertain'
                elif not finalized:
                    offer_drafts.record_check(draft_id,'uncertain',reason)
                    offer_drafts.set_status(draft_id,'uncertain',reason)
                    saved=offer_drafts.get(draft_id)
                    if saved and saved.get('status')=='uncertain' and saved.get('last_check_result')=='uncertain':
                        finalized=True
                        final_state='uncertain'
            except Exception:
                pass
        if finalized and final_state=='sent':
            _послать(chat,'✅ Отклик и статус в БД уже подтверждены; проверь режим поиска, повтор не запускался.')
        elif finalized and final_state=='cancelled':
            _послать(chat,'🚫 Заказ закрыт биржей и уже снят с откликов; поиск мог не возобновиться — проверь режим.')
        elif finalized and final_state=='test_prepared':
            _api('sendMessage',{'chat_id':chat,'text':'🧪 Test-форма заполнена, отправки не было; статус сохранён.',
                'reply_markup':_кнопки_возврата_в_поиск(draft_id)})
        elif finalized and final_state=='failed':
            _послать(chat,'❌ Отказ Workzilla уже записан; поиск мог не возобновиться, проверь режим портала.')
        elif finalized and final_state=='uncertain':
            _api('sendMessage',{'chat_id':chat,'text':'⚠️ Неопределённый результат Workzilla сохранён; повтор заблокирован.',
                'reply_markup':_кнопки_возврата_в_поиск(draft_id)})
        else:
            _api('sendMessage',{'chat_id':chat,'text':'⚠️ Не удалось достоверно определить результат Workzilla. Повтор заблокирован.',
                'reply_markup':_кнопки_возврата_в_поиск(draft_id)})
    finally:
        try: reply_file.unlink(missing_ok=True)
        except Exception: pass


def _начать_режим_отклика(draft_id, chat, user_id):
    if str(chat)!=profile_switch.ORDER_CHAT_ID:
        return ('Отклик доступен только владельцу в чате заказов.',None)
    import offer_drafts, bids, mll_reply, response_settings, re, cycle
    draft=offer_drafts.get(draft_id)
    if not draft or draft.get('status') not in {'draft','test_prepared'}:
        return ('Этот черновик уже обрабатывается, отправлен или требует ручной проверки.',None)
    if str(draft.get('source') or '').lower()!='workzilla':
        return ('Отклики подключены пока только для Workzilla.',None)
    mode=str((response_settings.load_settings().get('workzilla') or {}).get('mode') or 'off')
    if mode not in {'test','live'}:
        return ('Отклики Workzilla выключены в настройках портала.',None)
    global_mode=str(bids.effective_mode() or 'off').lower()
    if global_mode not in {'test','live'}:
        return ('Общий BID_MODE выключен; отклик не запускаю.',None)
    if mode=='live' and global_mode!='live':
        return ('Live Workzilla заблокирован общим BID_MODE; переключите общий режим явно.',None)
    order=_заказ_по_pk(str(draft.get('market_project_id') or ''))
    if not order or order.get('source')!=draft.get('source') or order.get('external_id')!=draft.get('external_id'):
        return ('Заказ не прошёл source-qualified проверку; отклик не запускаю.',None)
    if str(order.get('status') or '')!='ready':
        return ('Заказ больше не ready; отклик не запускаю.',None)
    match=re.fullmatch(r'(?:WZ-)?(\d+)',str(draft.get('external_id') or ''),re.I)
    if not match:
        return ('ID Workzilla не прошёл проверку.',None)
    if not mll_reply.validate_draft(draft.get('draft_text') or ''):
        return ('Текст отклика некорректен; отправка остановлена.',None)
    if offer_drafts.existing_bid(draft['source'],draft['external_id']):
        return ('По этому заказу уже есть отправленный или неопределённый отклик; повтор запрещён.',None)
    current_mode,_=cycle.режим_и_фокус()
    if current_mode!='search':
        return ('Отклик не запускаю: сначала завершите текущий режим %s.' % ЭСК(current_mode),None)
    if not offer_drafts.begin_response(draft_id):
        return ('Этот черновик уже обрабатывается; повтор не запускаю.',None)
    if not offer_drafts.record_check(draft_id,'checking','telegram_owner_click'):
        offer_drafts.return_to_draft(draft_id)
        return ('Не удалось записать проверку отклика; режим не менял.',None)
    label='Test — форма заполнится без отправки' if mode=='test' else 'Live — этот клик разрешает отправку'
    try:
        threading.Thread(target=_войти_в_режим_отклика,
            args=(str(draft_id),str(chat),mode,match.group(1)),daemon=True,
            name='workzilla-response-'+str(draft_id[:8])).start()
    except Exception:
        offer_drafts.return_to_draft(draft_id)
        offer_drafts.record_check(draft_id,'unknown','response_thread_start_failed')
        return ('Не удалось запустить worker; черновик возвращён, отклик не запускался.',None)
    _послать(chat,'⏳ Workzilla · %s. Останавливаю поиск и оставляю одну вкладку заказа.' % label)
    return (None,None)


def _войти_в_режим_отклика(draft_id, chat, response_mode, focus):
    import cycle, offer_drafts, response_isolation
    # Полный стоп ВСЕЙ другой активности — отдельная фаза отклика.
    # Один mode.py может оставить живыми bun-воркеров (parent-процессы,
    # detail-collector), поэтому добиваем и проверяем absence явно.
    try:
        stop=response_isolation.остановить_всё()
    except Exception:
        stop={'готово':False,'осталось':['check_failed'],'остановлено':0}
    if not stop.get('готово'):
        try: offer_drafts.return_to_draft(draft_id)
        except Exception: pass
        try: offer_drafts.record_check(draft_id,'unknown','workers_not_stopped')
        except Exception: pass
        _послать(chat,'❌ Полный стоп не удался (%s). Отклик НЕ запускался; черновик возвращён.' % ', '.join(map(str,stop.get('осталось') or []))[:180])
        return
    try:
        switched=cycle.переключить('respond','telegram:respond:'+draft_id,focus=str(focus))
    except Exception:
        switched=False
    if not switched:
        try: offer_drafts.return_to_draft(draft_id)
        except Exception: pass
        try: offer_drafts.record_check(draft_id,'unknown','mode_switch_failed')
        except Exception: pass
        resumed=False
        try: resumed=bool(cycle.переключить('search','telegram:response_entry_failed:'+draft_id))
        except Exception: pass
        message='❌ Не удалось остановить поиск; отклик не запускался и черновик возвращён.'
        if not resumed:
            message+=' Проверь режим портала вручную.'
        _послать(chat,message)
        return
    try:
        _работник_отправки_отклика(draft_id,chat,response_mode)
    except Exception as exc:
        reason='response worker escaped: '+type(exc).__name__
        try: offer_drafts.record_check(draft_id,'uncertain',reason)
        except Exception: pass
        try: offer_drafts.set_status(draft_id,'uncertain',reason)
        except Exception: pass
        _послать(chat,'⚠️ Результат отклика неизвестен; повтор заблокирован до ручной проверки.')



def _утвердить_отклик(draft_id, chat, user_id):
    """Backward-compatible callback for old Telegram messages; same safe gates."""
    return _начать_режим_отклика(draft_id,chat,user_id)



def _профили_обучения(order):
    pk=str(order.get('id') or '')
    rows=[]
    for profile in profile_switch.MANAGER.profiles():
        data='train_to:%s:%s' % (pk,profile['name'])
        model='bmm:%s:%s:t' % (pk,profile['name'])
        if len(data.encode('utf-8'))<=64 and len(model.encode('utf-8'))<=64:
            rows.append(_кн(profile['name']+' · '+profile['model'],data)+_кн('⚙️ Модель',model))
    rows.append(_кн('➕ Создать новый профиль','train_profile_create:'+pk))
    rows.append(_кн('⬅️ К карточке', 'order_pk:'+pk))
    return {'inline_keyboard':rows}


def _клавиатура_источников_профиля(action):
    prefix='profile:forksrc:' if action=='fork' else 'profile:renamesrc:'
    rows=[_кн(p['name']+' · '+p['model'],prefix+p['name']) for p in profile_switch.MANAGER.profiles()]
    rows.append(_кн('⬅️ Профили','profile:list'))
    return {'inline_keyboard':rows}


def _start_profile_input(chat_id,user_id,action,prompt,source=''):
    payload={'chat_id':chat_id,'text':prompt,'parse_mode':'HTML',
             'reply_markup':{'force_reply':True,'input_field_placeholder':'slug | описание'}}
    response=_api('sendMessage',payload)
    if not response.get('ok'):
        return False
    state={'chat_id':str(chat_id),'user_id':str(user_id),'action':action,
           'source':source,'prompt_id':response['result']['message_id'],'expires':time.time()+600}
    with _PENDING_LOCK:
        _PENDING_PROFILE_ACTIONS[str(user_id)]=state
    return True


def _handle_profile_input(message):
    text=(message.get('text') or '').strip()
    user=str((message.get('from') or {}).get('id',''))
    chat=str((message.get('chat') or {}).get('id',''))
    if chat!=profile_switch.ORDER_CHAT_ID:
        return False
    with _PENDING_LOCK:
        pending=_PENDING_PROFILE_ACTIONS.get(user)
    if not pending or pending.get('chat_id')!=chat:
        return False
    if time.time()>pending.get('expires',0):
        with _PENDING_LOCK: _PENDING_PROFILE_ACTIONS.pop(user,None)
        return False
    if text.lower() in ('/cancel','cancel'):
        with _PENDING_LOCK: _PENDING_PROFILE_ACTIONS.pop(user,None)
        _послать(chat,'Операция с профилем отменена.')
        return True
    reply=message.get('reply_to_message') or {}
    if reply.get('message_id')!=pending.get('prompt_id'):
        return False
    if '|' in text:
        name,description=(part.strip() for part in text.split('|',1))
    else:
        split=text.split(maxsplit=1)
        name=split[0] if split else ''
        description=split[1] if len(split)>1 else ''
    action=pending['action']
    if action=='grad_name':
        # Выпуск шаблона из сессии заказа: name — имя шаблона.
        order=_заказ_по_pk(pending.get('source'))
        if not order:
            _послать(chat,'Заказ не найден — шаблон не собирал.')
            with _PENDING_LOCK: _PENDING_PROFILE_ACTIONS.pop(user,None)
            return True
        prof=order_profiles.get(str(order['source']),str(order['external_id'])) or {}
        _послать(chat,'🎓 Собираю шаблон из сессии… это займёт до минуты.')
        res=profile_graduation.ProfileFacade().graduate(
            {'profile':prof.get('profile_name') or '',
             'source':order['source'],'external_id':order['external_id'],
             'order_number':order.get('order_number') or '',
             'title':order.get('title') or '',
             'description':order.get('description') or '',
             'topic_id':prof.get('topic_id') or ''},
            template_name=name, chat_id=chat, user_id=user)
        if res.get('ok'):
            with _PENDING_LOCK: _PENDING_PROFILE_ACTIONS.pop(user,None)
            _послать(chat,'✅ ' + ЭСК(res.get('message') or 'Шаблон создан.'))
        else:
            _послать(chat,'❌ ' + ЭСК(res.get('error') or 'Шаблон не создан.'))
        return True
    if action=='create':
        result=profile_switch.MANAGER.create_profile(name,description,chat_id=chat,user_id=user)
    elif action=='create_order_profile':
        result=profile_switch.MANAGER.create_profile(name,description,chat_id=chat,user_id=user)
    elif action=='fork':
        result=profile_switch.MANAGER.fork_profile(pending['source'],name,description,chat_id=chat,user_id=user)
    else:
        result=profile_switch.MANAGER.rename_profile(pending['source'],name,chat_id=chat,user_id=user)
    if result.get('ok'):
        with _PENDING_LOCK: _PENDING_PROFILE_ACTIONS.pop(user,None)
    if action=='create_order_profile' and result.get('ok'):
        order=_заказ_по_pk(pending.get('source'))
        if order:
            _api('sendMessage',{'chat_id':chat,
                'text':'✅ Профиль <code>%s</code> создан. Теперь выбери его, чтобы передать ему полное ТЗ этого заказа.' % ЭСК(name),
                'parse_mode':'HTML','reply_markup':_профили_обучения(order)})
        else:
            _послать(chat,'✅ Профиль <code>%s</code> создан, но заказ уже не найден; ничего не запускал.' % ЭСК(name))
        return True
    _послать(chat,('✅ ' if result.get('ok') else '❌ ')+ЭСК(result.get('message','операция завершилась без результата')))
    return True


def _вернуть_поиск_из_отклика(draft_id, chat, user_id):
    if str(chat)!=profile_switch.ORDER_CHAT_ID:
        return ('Вернуть режим отклика может только владелец в чате заказов.',None)
    import offer_drafts, cycle, re
    draft=offer_drafts.get(draft_id)
    if not draft or draft.get('status') not in {'test_prepared','uncertain'}:
        return ('Для этого черновика нет безопасного действия возврата.',None)
    match=re.fullmatch(r'(?:WZ-)?(\d+)',str(draft.get('external_id') or ''),re.I)
    if not match:
        return ('ID Workzilla не прошёл проверку; режим не менял.',None)
    mode,focus=cycle.режим_и_фокус()
    if mode=='search':
        _послать(chat,'🔎 Поиск уже активен. Повторный отклик не запускался.')
        return (None,None)
    if mode!='respond' or str(focus or '')!=match.group(1):
        return ('Фокус режима изменился; поиск не переключал.',None)
    if not cycle.переключить('search','telegram:response_resume:'+str(draft_id)):
        return ('❌ Не удалось подтвердить возврат поиска; проверь режим портала.',None)
    _послать(chat,'✅ Поиск возобновлён. Повторный отклик не запускался; неопределённый статус не изменён.')
    return (None,None)


def _история_профилей():
    """Список заказов со своими профилями Hermes: ID, шаблон, где остановились."""
    rows = order_profiles.list_profiles()
    if not rows:
        return ('🧠 <b>Hermes · история</b>\n\nПока нет ни одного заказа со своим профилем. '
                'Создай профиль на карточке заказа.', меню_клавиатура())
    lines = ['🧠 <b>Hermes · история</b> — профили заказов и где остановились:']
    for row in rows[:20]:
        lines.append(
            '\n• <code>%s</code> · профиль <code>%s</code>\n  шаблон: %s · возобновлений: %s\n  ⏸ %s'
            % (ЭСК(str(row.get("external_id"))), ЭСК(str(row.get("profile_name"))),
               ЭСК(str(row.get("template") or "—")), row.get("resume_count", 0),
               ЭСК(str(row.get("checkpoint") or "старт")[:120])))
    return ("\n".join(lines), _история_клавиатура(rows[:20]))


def _история_клавиатура(rows):
    """Кнопки открытия профиля заказа. ID заказа — в callback, не в тексте."""
    keyboard = []
    for row in rows:
        source = str(row.get("source") or "")
        external = str(row.get("external_id") or "")
        label = "▶ %s · %s" % (external, str(row.get("profile_name") or ""))
        data = "history:resume:%s:%s" % (source, external)
        if len(data.encode("utf-8")) <= 64:
            keyboard.append([_кн(label[:60], data)[0]])
        else:
            keyboard.append([_кн(label[:60], "history:list")[0]])
    if rows:
        keyboard.append([_кн("🛰 Передать последний шлюзу", "history:handoff:%s:%s" % (
            rows[0].get("source") or "", rows[0].get("external_id") or ""))[0]])
    keyboard.append([_кн("🧹 Очистить наши сообщения", "history:clean")[0]])
    keyboard.append([_кн("🗑 Очистить ВЕСЬ чат (админ)", "history:purge")[0]])
    keyboard.append([_кн("⬅️ Меню", "menu:root")[0]])
    return {"inline_keyboard": keyboard}


def _возобновить_профиль_заказа(source, external_id, chat, user_id):
    """Переключает Hermes на профиль этого заказа и напоминает checkpoint."""
    if str(chat) != profile_switch.ORDER_CHAT_ID:
        return ("Возобновлять профиль заказа может только владелец в чате заказов.", None)
    order = _заказ_по_source(source, external_id)
    if not order:
        return ("Заказ не найден в базе; профиль не переключал.", None)
    result = order_profiles.resume(order, chat_id=chat, user_id=user_id)
    if not result.get("ok"):
        return ("❌ " + str(result.get("message") or "Не удалось возобновить профиль."), None)
    _послать(chat, "▶️ %s" % ЭСК(str(result.get("message") or "")))
    _послать(chat, "📂 Материалы: <code>%s</code>" % ЭСК(str((result.get("materials") or {}).get("profile_dir") or "")))
    return (None, None)


def _заказ_по_source(source, external_id):
    import pymysql
    from app import DB
    import copy as _copy
    cfg = _copy.copy(DB)
    cfg.setdefault("cursorclass", pymysql.cursors.DictCursor)
    conn = pymysql.connect(**cfg)
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM market_projects WHERE source=%s AND external_id=%s LIMIT 1",
                    (source, external_id))
        return cur.fetchone()
    finally:
        conn.close()


def _orders_клавиатура(лимит=6):
    строки=_ready(лимит)
    import tg_notify
    ряды=[]
    for item in строки:
        try: p2=json.loads(item['analysis_json'] or '{}').get('pass2') or {}
        except Exception: p2={}
        цена=('₽%g' % float(item['price'])) if item['price'] else '—'
        label='%s/100 · %s · %s' % (p2.get('score','?'),цена,(item['title'] or '')[:25])
        ID=str(item['external_id'])
        row=_кн('👁 '+label,'order:'+ID)
        ряды.append(row)
    ряды.append(_кн('⬅️ Меню','menu:root'))
    return {'inline_keyboard':ряды}


def _меню_шаблонов_каталога():
    """Возврат из каталога: выбрать заказ или в меню."""
    return ("Выбери заказ в разделе «Заказы» — он достанется выбранному профилю.",
            {"inline_keyboard": [
                _кн("📂 Открытые заказы", "orders:open:0"),
                _кн("🤖 Каталог", "agents:catalog"),
                _кн("⬅️ Меню", "menu:root"),
            ]})


def _меню_закрытия():
    """Финальный шаг потока: закрытие заказа и возврат в меню."""
    return ('✅ <b>Заказ закрыт</b>\n\nРезультат и файлы — в разделе «История заказов».',
            {"inline_keyboard": [
                _кн("📜 История заказов", "orders:history"),
                _кн("1️⃣ К заказам", "orders:open:0"),
                _кн("⬅️ Меню", "menu:root"),
            ]})


def _закрыть_заказ(pk):
    """Перевести заказ в closed. Возвращает True при успехе."""
    try:
        import pymysql
        c = pymysql.connect(host='127.0.0.1', user='root', password='',
                            database='joblock', charset='utf8mb4')
        try:
            with c.cursor() as cur:
                cur.execute("UPDATE market_projects SET status='closed', "
                            "closed_at=NOW() WHERE id=%s", (pk,))
            c.commit()
            return True
        finally:
            c.close()
    except Exception:
        return False


def _db_connect():
    import copy
    import pymysql
    from app import DB
    cfg = copy.copy(DB)
    cfg.setdefault("cursorclass", pymysql.cursors.DictCursor)
    return pymysql.connect(**cfg)


def отметить_фидбек(source: str, external_id: str, label: str) -> bool:
    """Apply a Good/Bad label to the feed card status for fast iteration."""
    label = str(label or "").lower()
    if label not in ("good", "bad"):
        return False
    try:
        c = _db_connect()
        with c.cursor() as cur:
            cur.execute(
                "UPDATE market_projects SET status=%s, status_note=%s "
                "WHERE source=%s AND external_id=%s",
                ("white" if label == "good" else "black",
                 "feedback: " + label, str(source or ""), str(external_id or "")),
            )
        c.commit()
        c.close()
        return True
    except Exception:
        return False


def согласиться_с_заказом(source: str, external_id: str) -> bool:
    """Record owner agreement on a feed card; no bid submission happens here."""
    try:
        c = _db_connect()
        with c.cursor() as cur:
            cur.execute(
                "SELECT id, analysis_json FROM market_projects WHERE source=%s AND external_id=%s LIMIT 1",
                (str(source or ""), str(external_id or "")))
            row = cur.fetchone()
            if not row:
                c.close()
                return False
            try:
                data = json.loads(str(row.get("analysis_json") or "{}"))
            except Exception:
                data = {}
            if not isinstance(data, dict):
                data = {}
            data["agreed"] = True
            data["agreed_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            cur.execute(
                "UPDATE market_projects SET analysis_json=%s, status_note='согласовано владельцем' WHERE id=%s",
                (json.dumps(data, ensure_ascii=False), row.get("id")))
        c.commit()
        c.close()
        return True
    except Exception as exc:
        print("tg_bot: agree failed:", type(exc).__name__)
        return False


def добавить_в_блек(source: str, external_id: str) -> bool:
    """Store owner black-list candidates for future filters; no live status change."""
    try:
        c = _db_connect()
        with c.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS black_candidates (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    source VARCHAR(64) NOT NULL,
                    external_id VARCHAR(191) NOT NULL,
                    title VARCHAR(500) DEFAULT '',
                    note VARCHAR(255) DEFAULT '',
                    created_at DATETIME NOT NULL DEFAULT NOW(),
                    UNIQUE KEY ux_black_candidates (source, external_id)
                )
            """)
            cur.execute(
                "SELECT title FROM market_projects WHERE source=%s AND external_id=%s LIMIT 1",
                (str(source or ""), str(external_id or "")))
            row = cur.fetchone()
            title = str(row.get("title") or "")[:500] if row else ""
            cur.execute(
                "INSERT INTO black_candidates (source, external_id, title, note) "
                "VALUES (%s,%s,%s,'отмечено владельцем в ленте') "
                "ON DUPLICATE KEY UPDATE note=VALUES(note), created_at=NOW()",
                (str(source or ""), str(external_id or ""), title))
        c.commit()
        c.close()
        return True
    except Exception as exc:
        print("tg_bot: black candidate failed:", type(exc).__name__)
        return False


def _обновить_статус_заказа(pk, status: str) -> bool:
    try:
        c = _db_connect()
        with c.cursor() as cur:
            cur.execute("UPDATE market_projects SET status=%s WHERE id=%s", (str(status), int(pk)))
        c.commit()
        c.close()
        return True
    except Exception as exc:
        print("tg_bot: status update failed:", type(exc).__name__)
        return False


def откликнуться_после_согласия(source: str, external_id: str, chat, user_id):
    """Agree button: stop the feed and click Workzilla agreement, no draft/text."""
    import re
    import shutil
    import subprocess
    import cycle
    import response_isolation

    order = _заказ_по_source(str(source or ""), str(external_id or ""))
    if not order:
        return False, "Заказ не найден"
    if str(order.get("source") or "").lower() != "workzilla":
        return False, "Согласиться можно только на Workzilla"
    digits = "".join(re.findall(r"\d+", str(external_id or "")))
    if not digits:
        return False, "Некорректный ID Workzilla"

    stop = response_isolation.остановить_всё()
    if not stop.get("готово"):
        return False, "Полный стоп ленты не удался: " + ", ".join(map(str, stop.get("осталось") or []))[:120]

    switched = cycle.переключить("respond", "telegram:agree:" + digits, focus=digits)
    if not switched:
        try:
            текущий, _ = cycle.режим_и_фокус()
            if str(текущий) != "respond":
                time.sleep(2)
                switched = cycle.переключить("respond", "telegram:agree_retry:" + digits, focus=digits)
        except Exception:
            pass
    if not switched:
        try:
            cycle.переключить("search", "telegram:agree_switch_failed:" + digits)
        except Exception:
            pass
        return False, "Не удалось войти в режим отклика"

    bun = shutil.which("bun") or r"C:\Users\Administrator\.bun\bin\bun.exe"
    ok = False
    reason = ""
    try:
        result = subprocess.run(
            [bun, "wz-agree.ts", digits],
            cwd=r"C:\Users\Administrator\browser-automation",
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
        lines = (result.stdout or "").strip().splitlines()
        payload = json.loads(lines[-1]) if lines else {}
        ok = bool(payload.get("ok")) and payload.get("accept") in (None, 0)
        reason = str(payload.get("error") or "")
    except Exception as exc:
        reason = type(exc).__name__
    finally:
        try:
            cycle.переключить("search", "telegram:agree_done:" + digits)
        except Exception:
            pass
    return ok, reason


def меню_callback(данные, чат, сообщение_id, user_id=None):
    """Dispatch inline-menu actions; profile/order mutations are owner-only in the orders group."""
    chat_ok=str(чат)==profile_switch.ORDER_CHAT_ID
    if данные.startswith('fb:'):
        if not chat_ok:
            return ('Размечать ленту может только владелец в чате заказов.', None)
        parts = данные.split(':', 3)
        if len(parts) != 4 or parts[1] not in ('good', 'bad'):
            return ('Некорректная кнопка разметки.', None)
        try:
            import feed_feedback
            saved = feed_feedback.сохранить(parts[2], parts[3], parts[1], user_id)
        except Exception:
            saved = False
        marked = отметить_фидбек(parts[2], parts[3], parts[1])
        label = 'Good' if parts[1] == 'good' else 'Bad'
        return (('%s: %s. Пример учтён в промте оценки и фильтре ленты.' %
                 (label, 'сохранено' if saved or marked else 'не сохранено')), None)
    if данные.startswith('black:'):
        if not chat_ok:
            return ('Добавлять в блек может только владелец в чате заказов.', None)
        parts = данные.split(':', 2)
        if len(parts) != 3:
            return ('Некорректная кнопка блека.', None)
        ok = добавить_в_блек(parts[1], parts[2])
        return (('🚫 Добавил в блек: <code>%s</code>. Используем для будущих фильтров.' if ok
                 else '❌ Не удалось добавить в блек: <code>%s</code>.') % ЭСК(parts[2]), None)
    if данные.startswith('agree:'):
        if not chat_ok:
            return ('Подтверждать может только владелец в чате заказов.', None)
        parts = данные.split(':', 2)
        if len(parts) != 3:
            return ('Некорректная кнопка согласия.', None)
        ok = согласиться_с_заказом(parts[1], parts[2])
        if not ok:
            return ('❌ Не удалось отметить заказ: <code>%s</code>.' % ЭСК(parts[2]), None)
        started, reason = откликнуться_после_согласия(parts[1], parts[2], чат, user_id)
        if not started:
            friendly = {
                "order_unavailable": "заказ больше недоступен на бирже",
                "button_not_found": "кнопка «Согласиться» не найдена на странице заказа",
                "invalid_workzilla_id": "некорректный ID Workzilla",
            }.get(str(reason), str(reason) or "причина не указана")
            return ('❌ Отклик не оставлен: %s' % ЭСК(friendly), None)
        return ('✅ Отклик оставлен: <code>%s</code>.' % ЭСК(parts[2]), None)
    if данные == 'menu:root' or данные == 'menu':
        return ('🤖 <b>Меню заказов</b>',меню_клавиатура())
    if данные == 'menu:tech':
        return _меню_техники()
    if данные.startswith('order:tech:'):
        if not chat_ok: return ('Техника заказа доступна только владельцу.', None)
        return _меню_техники_заказа(данные.split(':', 2)[2])
    if данные.startswith('order:close:'):
        if not chat_ok: return ('Закрывать заказ может только владелец.', None)
        pk = данные.split(':', 2)[2]
        return ('✅ Заказ закрыт' if _закрыть_заказ(pk) else '❌ Не удалось закрыть заказ',
                _меню_закрытия())
    if данные.startswith('take_catalog:'):
        name = данные.split(':', 1)[1]
        if not chat_ok: return ('Брать заказ может только владелец.', None)
        return ('🤖 Выбран профиль <code>%s</code>. Открой заказ и нажми '
                '«▶️ Взять в работу» — профиль подключится автоматически.'
                % ЭСК(name), _меню_шаблонов_каталога())
    if данные == 'menu:orders':
        return _меню_открытых(0, 5)
    if данные.startswith('orders:open:'):
        offset=int(данные.split(':',2)[2] or 0)
        return _меню_открытых(max(0,offset), 5)
    if данные=='orders:work':
        if not chat_ok: return ('Заказы в работе доступны только владельцу.',меню_клавиатура())
        return _меню_в_работе()
    if данные=='orders:history':
        if not chat_ok: return ('История доступна только владельцу.',меню_клавиатура())
        return _меню_истории()
    if данные=='agents:catalog':
        return _каталог_агентов()
    if данные.startswith('fromsession:'):
        if not chat_ok: return ('Создавать шаблон может только владелец.',меню_клавиатура())
        return _шаблон_из_сессии(данные.split(':',1)[1], чат, user_id)
    if данные=='menu:active':
        name=profile_switch.MANAGER.active_profile()
        info=next((p for p in profile_switch.MANAGER.profiles() if p['name']==name),{})
        return ('📍 <b>Активный Hermes-профиль</b>: <code>%s</code>\nМодель: <code>%s</code>' %
                (ЭСК(name),ЭСК(info.get('model',''))),меню_клавиатура())

    if данные == 'topics:list':
        if not chat_ok:
            return ('Темы заказов доступны только владельцу в чате заказов.', None)
        return _топики_меню(чат, user_id)
    if данные.startswith('topic:'):
        if not chat_ok:
            return ('Управлять темами может только владелец в чате заказов.', None)
        parts = данные.split(':')
        if len(parts) >= 3 and parts[1] in ('send', 'handoff', 'close', 'reopen', 'make', 'bind', 'bindto'):
            source, external_id = parts[2], parts[3] if len(parts) > 3 else ''
            thread = parts[4] if len(parts) > 4 else ''
            return _действие_темы(parts[1], source, external_id, чат, user_id, thread)
        if len(parts) == 3 and parts[1] not in ('send', 'handoff', 'close', 'reopen', 'make', 'bind', 'bindto'):
            return _топики_заказа(parts[1], parts[2], чат, user_id)
    if данные == 'topics:makeall':
        if not chat_ok:
            return ('Создавать темы может только владелец в чате заказов.', None)
        import auto_topic
        # Бот создаёт темы только по явной команде владельца — фоновый режим
        # выключен до появления подтверждения заказов.
        saved = None
        import os
        if "JOBLOCK_AUTO_TOPICS" in os.environ:
            saved = os.environ["JOBLOCK_AUTO_TOPICS"]
        os.environ["JOBLOCK_AUTO_TOPICS"] = "1"
        try:
            result = auto_topic.sweep_ready_orders(limit=20)
        finally:
            if saved is None:
                os.environ.pop("JOBLOCK_AUTO_TOPICS", None)
            else:
                os.environ["JOBLOCK_AUTO_TOPICS"] = saved
        text = ('🗂 <b>Автотемы</b>\n\n'
                'Просмотрено готовых заказов: %s\n'
                'Создано тем: %s\n'
                'Пропущено (повтор рано или нет данных): %s\n'
                'Ошибок: %s\n\n'
                'Дальше бот создаёт темы сам каждые 5 минут.'
                % (result.get('scanned', 0), result.get('created', 0),
                   result.get('skipped', 0), result.get('failed', 0)))
        return (text, _история_клавиатура(order_profiles.list_profiles()[:20]))
    if данные == 'history:clean':
        if not chat_ok:
            return ('Чистить историю чата может только владелец в чате заказов.', None)
        import chat_handoff
        chat_id = chat_handoff.exec_chat()
        chat_handoff.ensure_schema()
        before = len(chat_handoff.tracked_messages(chat_id, ours_only=True))
        result = chat_handoff.clean_history(chat_id, scope="mine")
        return ('🧹 <b>Наши сообщения удалены</b>\n\n'
                'Наших сообщений в журнале: %s\nУдалено: %s\nНе удалено (старше 48 ч): %s\n\n'
                'Чужие сообщения не тронуты — для них есть «Очистить весь чат».'
                % (before, result.get('deleted', 0), result.get('failed', 0)),
                _история_клавиатура(order_profiles.list_profiles()[:20]))
    if данные == 'history:purge':
        if not chat_ok:
            return ('Полная чистка чата — только владелец в чате заказов.', None)
        import chat_handoff
        chat_id = chat_handoff.exec_chat()
        chat_handoff.ensure_schema()
        rights = chat_handoff.bot_can_delete_all(chat_id)
        if not rights.get('can_delete_all'):
            return ('🗑 <b>Полная чистка недоступна</b>\n\n'
                    'Бот <code>%s</code> в чате <code>%s</code> не админ с правом '
                    'удаления сообщений (статус: %s).\n\n'
                    'Сделай бота администратором с «Удаление сообщений» и повтори.'
                    % (ЭСК(str((rights.get('bot_id') or '—'))),
                       ЭСК(str(chat_id)), ЭСК(str(rights.get('status') or '—'))),
                    _история_клавиатура(order_profiles.list_profiles()[:20]))
        result = chat_handoff.clean_history(chat_id, scope="all", sweep=200)
        return ('🗑 <b>Чат очищен как админ</b>\n\n'
                'Обработано известных сообщений: %s\nУдалено: %s\n'
                'Досбор диапазона: %s\nНе удалено (старше 48 ч): %s\n\n'
                'Чужие сообщения удалены тоже — теперь в чате только актуальное.'
                % (result.get('known', 0), result.get('deleted', 0),
                   result.get('swept', 0), result.get('failed', 0)),
                _история_клавиатура(order_profiles.list_profiles()[:20]))
    if данные.startswith('history:handoff:'):
        if not chat_ok:
            return ('Передавать заказ шлюзу может только владелец в чате заказов.', None)
        _, _, source, external_id = данные.split(':', 3)
        return _передать_шлюзу(source, external_id, чат, user_id)
    if данные.startswith('handoff:'):
        if not chat_ok:
            return ('Передавать заказ шлюзу может только владелец в чате заказов.', None)
        _, source, external_id = данные.split(':', 2)
        return _передать_шлюзу(source, external_id, чат, user_id)
    if данные.startswith('order_profile_make:'):
        if not chat_ok:
            return ('Создавать профиль заказа может только владелец в чате заказов.', None)
        _, pk, template = данные.split(':', 2)
        return _создать_профиль_заказа(pk, template, чат, user_id)
    if данные.startswith('order_profile:'):
        if not chat_ok:
            return ('Профиль заказа доступен только владельцу в чате заказов.', None)
        pk = данные[len('order_profile:'):]
        order = _заказ_по_pk(pk)
        if not order:
            return ('❌ Заказ не найден.', None)
        return ('🧠 <b>Из какого шаблона собрать профиль заказа?</b>\n\n'
                'Профиль получит свои инструменты и скиллы шаблона, чистую историю '
                'и полное ТЗ этого заказа. Позже его можно возобновить в любой момент.',
                _профили_шаблоны_заказа(pk))
    if данные=='history:list':
        if not chat_ok:
            return ('История профилей доступна только владельцу в чате заказов.', меню_клавиатура())
        return _история_профилей()
    if данные.startswith('history:resume:'):
        if not chat_ok:
            return ('Возобновлять профиль заказа может только владелец в чате заказов.', None)
        _, _, source, external = данные.split(':', 3)
        return _возобновить_профиль_заказа(source, external, чат, user_id)
    if данные=='profile:list':
        if not chat_ok: return ('Профили доступны только владельцу в чате заказов.',меню_клавиатура())
        return (_профили_текст(),_профили_клавиатура())
    if данные=='profile:create':
        if not chat_ok: return ('Создание профиля разрешено владельцу в чате заказов.',меню_клавиатура())
        _start_profile_input(чат,user_id,'create','Ответь на это сообщение: <code>new-slug | Описание профиля</code>. /cancel отменяет.')
        return (None,None)
    if данные=='profile:fork':
        if not chat_ok: return ('Fork профиля разрешён владельцу в чате заказов.',меню_клавиатура())
        rows=[_кн('Fork '+p['name'],'profile:forksrc:'+p['name']) for p in profile_switch.MANAGER.profiles()]
        rows.append(_кн('⬅️ Профили','profile:list'))
        return ('🌱 <b>Выбери исходный профиль для fork</b>:',{'inline_keyboard':rows})
    if данные=='profile:rename':
        if not chat_ok: return ('Переименование разрешено владельцу в чате заказов.',меню_клавиатура())
        rows=[_кн('Переименовать '+p['name'],'profile:renamesrc:'+p['name']) for p in profile_switch.MANAGER.profiles()]
        rows.append(_кн('⬅️ Профили','profile:list'))
        return ('✏️ <b>Выбери профиль для переименования</b>:',{'inline_keyboard':rows})
    if данные.startswith('profile:forksrc:'):
        if not chat_ok: return ('Fork профиля разрешён владельцу в чате заказов.',меню_клавиатура())
        source=данные[len('profile:forksrc:'):]
        if source not in {p['name'] for p in profile_switch.MANAGER.profiles()}:
            return ('Исходный профиль не найден.',_профили_клавиатура())
        _start_profile_input(чат,user_id,'fork','Ответь: <code>new-slug | Описание</code>. Контекст/память/навыки будут скопированы, история чатов — нет. /cancel отменяет.',source)
        return (None,None)
    if данные.startswith('profile:renamesrc:'):
        if not chat_ok: return ('Переименование разрешено владельцу в чате заказов.',меню_клавиатура())
        source=данные[len('profile:renamesrc:'):]
        if source not in {p['name'] for p in profile_switch.MANAGER.profiles()}:
            return ('Профиль не найден.',_профили_клавиатура())
        _start_profile_input(чат,user_id,'rename','Ответь новым slug профиля: <code>new-slug</code>. /cancel отменяет.',source)
        return (None,None)
    if данные.startswith('profile:'):
        if not chat_ok: return ('Переключение доступно владельцу в чате заказов.',_профили_клавиатура())
        name=данные[len('profile:'):]
        _послать(чат,'⏳ Переключаю Hermes-профиль на <code>%s</code>…' % ЭСК(name))
        result=profile_switch.MANAGER.switch(name,chat_id=чат,user_id=user_id)
        return (('✅ ' if result['ok'] else '❌ ')+ЭСК(result['message']),_профили_клавиатура())

    if данные.startswith('order:'):
        ID=данные[len('order:'):]
        order=_заказ(ID)
        if not order: return ('❌ Заказ %s не найден' % ЭСК(ID),меню_клавиатура())
        assignment=order_assignment.get_assignment(order['source'],order['external_id'])
        text=_карточка(ID)
        if assignment:
            text+='\n\n🧠 Профиль заказа: <code>%s</code> · intake: <code>%s</code> · delivery: <code>%s</code>' % (
                ЭСК(assignment['profile_name']),ЭСК(assignment['status']),ЭСК(str(assignment['delivery_id'])[:16]))
        keyboard,_=_кнопки_заказа(order)
        return (text,keyboard)
    if данные.startswith('response_resume:'):
        return _вернуть_поиск_из_отклика(данные[len('response_resume:'):],чат,user_id)
    if данные.startswith('apply:'):
        return _начать_отклик(данные[len('apply:'):],чат,user_id)
    if данные.startswith('reply_edit:'):
        return _начать_редактирование_отклика(данные[len('reply_edit:'):],чат,user_id)
    if данные.startswith('respond:'):
        return _утвердить_отклик(данные[len('respond:'):],чат,user_id)
    if данные.startswith('reply_approve:'):
        return _утвердить_отклик(данные[len('reply_approve:'):],чат,user_id)  # old Telegram messages
    if данные.startswith('bmm:'):
        if not chat_ok: return ('Менять базовую модель может только владелец в чате заказов.',меню_клавиатура())
        _,pk,name,mode=данные.split(':',3)
        if mode not in {'a','t'} or not _заказ_по_pk(pk): return ('Заказ не найден или режим меню устарел.',меню_клавиатура())
        if name not in {p['name'] for p in profile_switch.MANAGER.profiles()}:
            return ('Профиль не найден.',меню_клавиатура())
        current=next(p['model'] for p in profile_switch.MANAGER.profiles() if p['name']==name)
        text='⚙️ <b>Базовая модель профиля %s</b>\nСейчас: <code>%s</code>\nВыбор сохраняется в профиле и применяется к новым запускам; текущий запуск не меняется.' % (ЭСК(name),ЭСК(current))
        return (text,_клавиатура_моделей_заказа(pk,name,mode))
    if данные.startswith('bmb:'):
        if not chat_ok: return ('Менять базовую модель может только владелец в чате заказов.',меню_клавиатура())
        _,pk,mode=данные.split(':',2)
        order=_заказ_по_pk(pk)
        if not order: return ('Заказ не найден.',меню_клавиатура())
        return ('Выбери профиль для заказа:',_профили_выбора_заказа(pk) if mode=='a' else _профили_обучения(order))
    if данные.startswith('bms:'):
        if not chat_ok: return ('Менять базовую модель может только владелец в чате заказов.',меню_клавиатура())
        parts=данные.split(':',4)
        if len(parts)!=5: return ('Некорректный выбор модели.',меню_клавиатура())
        _,pk,name,key,mode=parts
        order=_заказ_по_pk(pk)
        if not order or mode not in {'a','t'}: return ('Заказ не найден или меню устарело.',меню_клавиатура())
        model=next((value for value in _модели_базовые() if _модель_ключ(value)==key),None)
        if not model: return ('Список моделей изменился; открой выбор модели заново.',_клавиатура_моделей_заказа(pk,name,mode))
        result=profile_switch.MANAGER.set_base_model(name,model,chat_id=чат,user_id=user_id)
        keyboard=_профили_выбора_заказа(pk) if mode=='a' else _профили_обучения(order)
        return (('✅ ' if result.get('ok') else '❌ ')+ЭСК(result.get('message','Не удалось сохранить модель.')),keyboard)
    if данные.startswith('graduate:'):
        pk=данные[len('graduate:'):]
        if not chat_ok: return ('Собрать шаблон может только владелец в чате заказов.',меню_клавиатура())
        order=_заказ_по_pk(pk)
        if not order: return ('Заказ не найден.',меню_клавиатура())
        return graduation_command(order, чат, user_id)

    if данные.startswith('fresh:'):
        if not chat_ok: return ('Запуск пейплайна может только владелец.', None)
        pk = данные.split(':', 1)[1]
        order = _заказ_по_pk(pk)
        if not order: return ('❌ Заказ не найден.', None)
        return _меню_сбора(order, mode='fresh')
    if данные.startswith('frombase:'):
        if not chat_ok: return ('Запуск пейплайна может только владелец.', None)
        pk = данные.split(':', 1)[1]
        order = _заказ_по_pk(pk)
        if not order: return ('❌ Заказ не найден.', None)
        return _меню_сбора(order, mode='frombase')
    if данные.startswith('basecopy:'):
        if not chat_ok: return ('Копировать скиллы может только владелец.', None)
        _, pk, name = данные.split(':', 2)
        import skill_library as sl
        sl.DB_PATH = 'joblock'
        item = sl.get(name)
        if not item: return ('❌ Скилл не найден в базе.', None)
        return ('🧱 Выбран скилл <code>%s</code> (%s).\n\n'
                'Добавь ещё или запускай — он попадёт в новый профиль вместе '
                'с MLL-прогоном и файлами заказа.'
                % (ЭСК(name), ЭСК(item.get('source') or '')),
                {'inline_keyboard': [
                    _кн('▶ Запустить', 'launch:fresh:' + pk),
                    _кн('🧱 Добавить ещё', 'frombase:' + pk),
                    _кн('⬅️ К заказу', 'order_pk:' + pk),
                ]})
    if данные.startswith('launch:base:'):
        if not chat_ok: return ('Запуск пейплайна может только владелец.', None)
        pk = данные.split(':', 2)[2]
        order = _заказ_по_pk(pk)
        if not order: return ('❌ Заказ не найден.', None)
        _послать(чат, '⏳ MLL собирает профиль из скиллов базы…')
        try:
            import pipeline_composer as pc
            candidates = pc._кандидаты_из_базы(order)
            plan = pc.compose(order, candidates)
            # Сначала запускаем заказ как empty — получаем изолированный профиль
            # и топик. Затем вкладываем собранный пейплайн в этот профиль.
            import start_order as _starter
            files = _starter_files(order)
            result = _starter.dispatch(
                order, template='empty', chat_id=чат, thread_id=None,
                files=files, evaluation=_оценка_заказа(order))
            if not result.get('ok'):
                return ('❌ ' + ЭСК(str(result.get('error') or 'Не удалось запустить')),
                        _кнопки_заказа(order)[0])
            prof = result.get('profile') or ('ord-wo-' + str(order.get('id')))
            pd = Path(r'C:\Users\Administrator\AppData\Local\hermes\profiles') / prof
            built = pc.build_profile(pd, order, plan)
            if not built.get('ok'):
                return ('⚠️ Профиль создан, но пейплайн не записан: '
                        + ЭСК(str(built.get('error'))[:140]), _кнопки_заказа(order)[0])
            try: order_views.mark_in_work(order.get('id'))
            except Exception: pass
            return ('✅ Новый профиль собран MLL из %s скиллов базы.\n'
                    'Пейплайн: %s шагов · проверок: %s · изолированный топик готов.\n'
                    'Оценки: ТЗ %s / тех %s / сдача %s. Корневой QA активен.'
                    % (len(plan['skills']), len(plan['pipeline']), len(plan['checks']),
                       plan['score'].get('match', '—'), plan['score'].get('technical', '—'),
                       plan['score'].get('ready', '—')), _кнопки_заказа(order)[0])
        except Exception as exc:
            return ('❌ Ошибка сборки: ' + ЭСК(str(exc)[:160]), _кнопки_заказа(order)[0])

    if данные.startswith('launch:fresh:'):
        if not chat_ok: return ('Запуск пейплайна может только владелец.', None)
        pk = данные.split(':', 2)[2]
        order = _заказ_по_pk(pk)
        if not order: return ('❌ Заказ не найден.', None)
        _послать(чат, '⏳ Запускаю новый пейплайн (empty + MLL + файлы)…')
        try:
            import start_order as _starter
            files = _starter_files(order)
            result = _starter.dispatch(
                order, template='empty', chat_id=чат, thread_id=None,
                files=files, evaluation=_оценка_заказа(order))
            if result.get('ok'):
                try: order_views.mark_in_work(order.get('id'))
                except Exception: pass
                return ('✅ Пейплайн запущен: профиль `empty`, топик создан, '
                        'MLL-прогон и файлы подключены. Корневой QA-сценарий активен.',
                        _кнопки_заказа(order)[0])
            return ('❌ ' + ЭСК(str(result.get('error') or 'Не удалось запустить')),
                    _кнопки_заказа(order)[0])
        except Exception as exc:
            return ('❌ Ошибка запуска: ' + ЭСК(str(exc)[:160]), _кнопки_заказа(order)[0])

    if данные.startswith('take:'):
        """Взять в работу: сначала выбор шаблона, потом профиль + топик.

        Владелец: «выбор шаблона из каталога ручной». Автоподбора нет —
        показываем кнопки каталога, шаблон приходит вторым нажатием.
        """
        if not chat_ok: return ('Взять заказ в работу может только владелец в чате заказов.',меню_клавиатура())
        pk=данные[len('take:'):]
        order=_заказ_по_pk(pk)
        if not order: return ('❌ Заказ не найден.',меню_клавиатура())
        return _меню_шаблонов(order)

    if данные.startswith('takes:'):
        """Выбран шаблон: takes:<pk>:<template>."""
        if not chat_ok: return ('Взять заказ в работу может только владелец в чате заказов.',меню_клавиатура())
        _, pk, template = данные.split(':', 2)
        order=_заказ_по_pk(pk)
        if not order: return ('❌ Заказ не найден.',меню_клавиатура())
        _послать(чат,'⏳ Создаю профиль и топик для заказа <code>%s</code>…' % ЭСК(order['external_id']))
        try:
            import start_order as _starter
            import tg_notify as _tg
            files=_starter_files(order)
            result=_starter.dispatch(
                order, template=template, chat_id=чат, thread_id=None,
                files=files, evaluation=_оценка_заказа(order))
            if result.get('ok'):
                # Заказ уходит из «Открытых» в «В работе».
                try: order_views.mark_in_work(order.get('id'))
                except Exception: pass
            if not result.get('ok'):
                return ('❌ ' + ЭСК(str(result.get('error') or 'Не удалось взять в работу')),
                        _кнопки_заказа(order)[0])
            return (_tg.взять_в_работу(order, profile=result.get('profile') or '',
                                       topic_id=result.get('topic_id')),
                    _кнопки_заказа(order)[0])
        except Exception as exc:
            return ('❌ Не удалось взять в работу: %s' % ЭСК(str(exc)[:150]),
                    _кнопки_заказа(order)[0])
    if данные.startswith('train:'):
        if not chat_ok: return ('Обучение/запуск агента доступно только владельцу в чате заказов.',меню_клавиатура())
        pk=данные[len('train:'):]
        order=_заказ_по_pk(pk)
        if not order: return ('❌ Заказ не найден.',меню_клавиатура())
        assignment=order_assignment.get_assignment(order['source'],order['external_id'])
        label=(' Текущий профиль: <code>%s</code>.' % ЭСК(assignment['profile_name'])) if assignment else ''
        text='🧠 <b>Обучить профиль на заказе</b>: выбери профиль.%s Полное ТЗ уйдёт выбранному Hermes-профилю для разбора и выполнения; отклик на биржу не отправляется.' % label
        return (text,_профили_обучения(order))
    if данные.startswith('train_profile_create:'):
        if not chat_ok: return ('Создать профиль для заказа может только владелец в чате заказов.',меню_клавиатура())
        pk=данные[len('train_profile_create:'):]
        order=_заказ_по_pk(pk)
        if not order: return ('❌ Заказ не найден.',меню_клавиатура())
        _start_profile_input(чат,user_id,'create_order_profile',
            'Ответь на это сообщение: <code>slug | описание профиля</code>. После создания вернусь к выбору профиля для этого заказа. Заказчику отклик не отправляется.',pk)
        return (None,None)
    if данные.startswith('train_to:'):
        if not chat_ok: return ('Передавать ТЗ агенту может только владелец в чате заказов.',меню_клавиатура())
        _,pk,name=данные.split(':',2)
        order=_заказ_по_pk(pk)
        if not order: return ('❌ Заказ не найден.',меню_клавиатура())
        _послать(чат,'⏳ Передаю полное ТЗ заказа <code>%s</code> Hermes-профилю <code>%s</code>…' % (ЭСК(order['external_id']),ЭСК(name)))
        result=order_assignment.dispatch_order(order,name,chat_id=чат,user_id=user_id)
        return (('✅ ' if result['ok'] else '❌ ')+ЭСК(result['message']),_кнопки_заказа(order)[0])
    if данные.startswith('order_pk:'):
        pk=данные[len('order_pk:'):]
        order=_заказ_по_pk(pk)
        if not order: return ('❌ Заказ не найден.',меню_клавиатура())
        return (_карточка(order['external_id']),_кнопки_заказа(order)[0])
    if данные.startswith('assign_to:'):
        if not chat_ok: return ('Назначать профиль заказа может только владелец в чате заказов.',меню_клавиатура())
        _,pk,name=данные.split(':',2)
        order=_заказ_по_pk(pk) if str(pk).isdigit() else _заказ(pk)
        if not order: return ('❌ Заказ не найден',меню_клавиатура())
        _послать(чат,'⏳ Переключаю шлюз и передаю полное ТЗ заказа <code>%s</code> профилю <code>%s</code>…' % (ЭСК(order['external_id']),ЭСК(name)))
        result=order_assignment.dispatch_order(order,name,chat_id=чат,user_id=user_id)
        return (('✅ ' if result['ok'] else '❌ ')+ЭСК(result['message']),_профили_выбора_заказа(str(order['id'])))
    if данные.startswith('assign:'):
        if not chat_ok: return ('Назначать профиль заказа может только владелец в чате заказов.',меню_клавиатура())
        ID=данные[len('assign:'):]
        order=_заказ(ID)
        if not order: return ('❌ Заказ %s не найден' % ЭСК(ID),меню_клавиатура())
        assignment=order_assignment.get_assignment(order['source'],order['external_id'])
        label=(' Текущий профиль: <code>%s</code>.' % ЭСК(assignment['profile_name'])) if assignment else ''
        return ('🧠 Выбери профиль: заказ <code>%s</code>.%s После выбора профиль запустится, а полное ТЗ будет принято Hermes.' % (ЭСК(ID),label),
                _профили_выбора_заказа(str(order['id'])))
    if данные.startswith('send:'):
        if not chat_ok: return ('Передавать заказ может только владелец в чате заказов.',меню_клавиатура())
        ID=данные[len('send:'):]
        order=_заказ(ID)
        if not order: return ('❌ Заказ %s не найден' % ЭСК(ID),меню_клавиатура())
        assignment=order_assignment.get_assignment(order['source'],order['external_id'])
        if not assignment: return ('Сначала назначь профиль кнопкой 🧠.',_кнопки_заказа(order)[0])
        result=order_assignment.dispatch_order(order,assignment['profile_name'],chat_id=чат,user_id=user_id)
        return (('✅ ' if result['ok'] else '❌ ')+ЭСК(result['message']),_кнопки_заказа(order)[0])
    return (None,None)


def _команда(текст, чат_id, user_id=None):
    parts=текст.split(maxsplit=1)
    глоб=parts[0].split('@')[0]
    арг=parts[1].strip() if len(parts)>1 else ''
    владелец=str(чат_id)==profile_switch.ORDER_CHAT_ID

    if глоб in ('/profiles','/profile') and (глоб=='/profiles' or not арг or арг=='list'):
        if not владелец:
            return '❌ Управление Hermes-профилями доступно владельцу только в чате ленты заказов.'
        if глоб=='/profile' and not арг:
            имя=profile_switch.MANAGER.active_profile()
            инфо=next((x for x in profile_switch.MANAGER.profiles() if x['name']==имя),{})
            return '🧠 Активный Hermes-профиль: <code>%s</code> · %s\nСписок: /profiles' % (ЭСК(имя),ЭСК(инфо.get('model','')))
        return _профили_текст()

    if глоб=='/profile':
        if not владелец:
            return '❌ Управление Hermes-профилями доступно владельцу только в чате ленты заказов.'
        words=арг.split()
        if not words:
            return _профили_текст()
        action=words[0].lower()
        if action=='create' and len(words)>=2:
            name=words[1]; description=' '.join(words[2:])
            _послать(чат_id,'⏳ Создаю Hermes-профиль <code>%s</code>…' % ЭСК(name))
            result=profile_switch.MANAGER.create_profile(name,description,chat_id=чат_id,user_id=user_id)
            return ('✅ ' if result['ok'] else '❌ ')+ЭСК(result['message'])
        if action=='fork' and len(words)>=3:
            source,name=words[1],words[2]; description=' '.join(words[3:])
            _послать(чат_id,'⏳ Fork-профиль <code>%s</code> из <code>%s</code>…' % (ЭСК(name),ЭСК(source)))
            result=profile_switch.MANAGER.fork_profile(source,name,description,chat_id=чат_id,user_id=user_id)
            return ('✅ ' if result['ok'] else '❌ ')+ЭСК(result['message'])
        if action=='rename' and len(words)==3:
            _послать(чат_id,'⏳ Переименовываю Hermes-профиль…')
            result=profile_switch.MANAGER.rename_profile(words[1],words[2],chat_id=чат_id,user_id=user_id)
            return ('✅ ' if result['ok'] else '❌ ')+ЭСК(result['message'])
        if action in ('create','fork','rename'):
            return 'Формат: /profile create <slug> <описание> · /profile fork <источник> <новый-slug> <описание> · /profile rename <старый-slug> <новый-slug>'
        _послать(чат_id,'⏳ Переключаю Hermes-профиль на <code>%s</code>…' % ЭСК(action))
        result=profile_switch.MANAGER.switch(action,chat_id=чат_id,user_id=user_id)
        return ('✅ ' if result['ok'] else '❌ ')+ЭСК(result['message'])

    if глоб=='/active':
        имя=profile_switch.MANAGER.active_profile()
        инфо=next((x for x in profile_switch.MANAGER.profiles() if x['name']==имя),{})
        return '🧠 Hermes-профиль: <code>%s</code> · %s' % (ЭСК(имя),ЭСК(инфо.get('model','')))
    if глоб=='/orders':
        return _список_ready(int(арг) if арг.isdigit() else 8)
    if глоб=='/order':
        return _карточка(арг) if арг else 'Формат: /order <ID>'
    if глоб=='/assign':
        if not владелец:
            return '❌ Назначать профиль заказа может только владелец в чате ленты заказов.'
        words=арг.split()
        if len(words)>=2:
            order=_заказ(words[0])
            if not order: return '❌ Заказ %s не найден' % ЭСК(words[0])
            _послать(чат_id,'⏳ Назначаю заказ <code>%s</code> профилю <code>%s</code> и передаю полное ТЗ в Hermes…' % (ЭСК(words[0]),ЭСК(words[1])))
            result=order_assignment.dispatch_order(order,words[1],chat_id=чат_id,user_id=user_id)
            return ('✅ ' if result['ok'] else '❌ ')+ЭСК(result['message'])
        return 'Выбери заказ через /orders или укажи: /assign <ID> <profile>'
    if глоб=='/send':
        if not владелец:
            return '❌ Передавать заказ может только владелец в чате ленты заказов.'
        order=_заказ(арг)
        if not order: return '❌ Заказ %s не найден' % ЭСК(арг)
        assignment=order_assignment.get_assignment(order['source'],order['external_id'])
        if not assignment:
            return 'Заказ не назначен. Используй /assign %s <profile> или кнопку «Назначить профиль» в карточке.' % ЭСК(арг)
        _послать(чат_id,'⏳ Передаю ТЗ заказа <code>%s</code> профилю <code>%s</code>…' % (ЭСК(арг),ЭСК(assignment['profile_name'])))
        result=order_assignment.dispatch_order(order,assignment['profile_name'],chat_id=чат_id,user_id=user_id)
        return ('✅ ' if result['ok'] else '❌ ')+ЭСК(result['message'])
    return None


def цикл():
    """Long polling for the orders/control bot only; executor Telegram is native Hermes."""
    global _СМЕЩ
    while True:
        токен, _ = _конфиг()
        if not токен:
            time.sleep(30)
            continue
        try:
            ответ = _api("getUpdates", {"offset": _СМЕЩ + 1, "timeout": 30}, токен)
            for u in (ответ.get("result") or []):
                _СМЕЩ = u["update_id"]
                m = u.get("message") or u.get("channel_post") or {}
                try:
                    log_path=Path(__file__).parent / "tg_orders.log"
                    cq=u.get("callback_query") or {}
                    with open(log_path,"a",encoding="utf-8") as f:
                        f.write("%s chat=%s user=%s text=%r callback=%r\n" % (
                            time.strftime("%H:%M:%S"),(m.get("chat") or {}).get("id"),
                            (m.get("from") or {}).get("id"),(m.get("text") or "")[:80],cq.get("data")))
                except Exception:
                    pass
                if u.get("callback_query"):
                    cq=u["callback_query"]
                    chat_id=cq["message"]["chat"]["id"]
                    data=cq.get("data") or ""
                    _api("answerCallbackQuery",{"callback_query_id":cq["id"]})
                    if data=="menu":
                        отправить_меню(chat_id)
                        continue
                    text,keyboard=меню_callback(data,chat_id,cq["message"]["message_id"],
                                               user_id=(cq.get("from") or {}).get("id"))
                    if text:
                        payload={"chat_id":chat_id,"text":text,"parse_mode":"HTML",
                                 "disable_web_page_preview":True}
                        if keyboard: payload["reply_markup"]=keyboard
                        _api("sendMessage",payload)
                    continue

                text=(m.get("text") or "").strip()
                if not text:
                    continue
                chat_id=(m.get("chat") or {}).get("id")
                user_id=(m.get("from") or {}).get("id")
                command=text.split()[0].split("@")[0] if text.startswith("/") else ""
                if command in ("/menu","/start"):
                    отправить_меню(chat_id)
                    continue
                if command=="/cancel":
                    if _handle_bid_edit(m) or _handle_profile_input(m):
                        continue
                if _handle_bid_edit(m):
                    continue
                if not command:
                    # Plain chat messages are never echoed or copied to a queue. Only consume a
                    # reply to an explicitly opened ForceReply prompt.
                    _handle_profile_input(m)
                    continue
                if command=="/orders":
                    _api("sendMessage",{"chat_id":chat_id,"text":_список_ready(8),"parse_mode":"HTML",
                          "disable_web_page_preview":True,"reply_markup":_orders_клавиатура()})
                    continue
                if command=="/order":
                    order=_заказ(text.split(maxsplit=1)[1].strip()) if len(text.split(maxsplit=1))>1 else None
                    if not order:
                        _послать(chat_id,"❌ Заказ не найден. Формат: /order <ID>")
                    else:
                        body=_карточка(order["external_id"])
                        assigned=order_assignment.get_assignment(order["source"],order["external_id"])
                        if assigned:
                            body+="\n\n🧠 Назначенный профиль: <code>%s</code> · intake: <code>%s</code>" % (
                                ЭСК(assigned["profile_name"]),ЭСК(assigned["status"]))
                        _api("sendMessage",{"chat_id":chat_id,"text":body,"parse_mode":"HTML",
                              "disable_web_page_preview":True,"reply_markup":_кнопки_заказа(order)[0]})
                    continue
                if command=="/assign" and len(text.split())==2:
                    ID=text.split()[1]
                    order=_заказ(ID)
                    if not order:
                        _послать(chat_id,"❌ Заказ %s не найден" % ЭСК(ID))
                    elif str(chat_id)!=profile_switch.ORDER_CHAT_ID:
                        _послать(chat_id,"❌ Назначать профиль заказа может только владелец в чате заказов.")
                    else:
                        _api("sendMessage",{"chat_id":chat_id,
                              "text":"🧠 Выбери профиль для заказа <code>%s</code>; профиль переключится и получит полное ТЗ." % ЭСК(ID),
                              "parse_mode":"HTML","reply_markup":_профили_выбора_заказа(ID)})
                    continue
                answer=_команда(text,chat_id,user_id=user_id)
                if answer:
                    _послать(chat_id,answer)
        except Exception as e:
            print("tg_orders loop err:",str(e)[:180])
            time.sleep(10)
