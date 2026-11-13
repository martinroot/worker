"""
JobLock Agent Engine — ядро агентской среды.

Что это:
  Каждый заказ с биржи получает свою папку C:/var/lib/joblock/works/<NUMBER>/
    order.json  — что пришло (source, external_id, slug, payload от classify)
    plan.yaml   — выбранный пейплайн (шаги, роли, модели)
    state.json  — статус шага, прогресс 0-100, текущий/последний результат
    in/  out/   — исходники и результаты по шагам
    log.jsonl   — журнал каждого шага (для дебага и цикла улучшения)

Идея: один процесс-движок ведёт много заказов параллельно, каждый — свой
«мозг» (role из паспорта агента) и свой план. Это и есть агентская среда:
не статичные пайплайны, а живое состояние на каждый заказ.
"""
from __future__ import annotations
import os, json, datetime, uuid, threading
from pathlib import Path
import pymysql

ROOT = Path(r'C:/var/lib/joblock')
WORKS = ROOT / 'works'
DB = dict(host='127.0.0.1', user='pma', password=os.environ.get("JOBLOCK_DB_PASSWORD", ""),
          database='joblock', charset='utf8mb4')

# Сколько первых заказов агента трактуем как «обкатку»: план строится под
# конкретную задачу (не шаблон). Общий порог и для runner-а, и для stability.
PROBE_N = 3


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


def db():
    c = pymysql.connect(**DB, cursorclass=pymysql.cursors.DictCursor, autocommit=True)
    return c


# ── папка заказа ────────────────────────────────────────────────────────────

def order_dir(number: str) -> Path:
    n = ''.join(c for c in number if c.isalnum() or c in '-_.').strip()
    d = WORKS / n
    for sub in ('in', 'out'):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d


def load_json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except Exception:
        return default


def save_json(p: Path, data):
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def clean_json(data):
    """Decimal/datetime → сериализуемое."""
    import decimal
    if isinstance(data, dict):
        return {k: clean_json(v) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [clean_json(v) for v in data]
    if isinstance(data, decimal.Decimal):
        return float(data)
    if isinstance(data, (datetime.datetime, datetime.date)):
        return data.isoformat(timespec='seconds')
    return data


def init_order(number: str, source: str, slug: str, agent: dict, payload: dict,
               preset: str = '') -> Path:
    """Создаёт папку заказа, если её ещё нет; план берём из pipeline агента."""
    d = order_dir(number)
    if not (d / 'order.json').exists():
        save_json(d / 'order.json', clean_json({
            'number': number, 'source': source, 'slug': slug,
            'agent': agent.get('code', ''), 'client': payload.get('client', ''),
            'title': payload.get('title', ''), 'description': payload.get('description', ''),
            'price': payload.get('price'), 'external_id': payload.get('external_id', ''),
            'preset': preset, 'created': now(),
        }))
    if not (d / 'state.json').exists():
        plan = agent.get('pipeline') or []
        save_json(d / 'state.json', {
            'number': number, 'status': 'new', 'progress': 0,
            'step': 0, 'steps': len(plan) if isinstance(plan, list) else 0,
            'preset': preset,
            'history': [], 'error': '', 'updated': now(),
        })
    if not (d / 'plan.yaml').exists():
        # plan.yaml — человекочитаемый план; рабочий источник правды — state.json
        try:
            import yaml
            plan = {'agent': agent.get('slug', slug), 'role': agent.get('role', ''),
                    'steps': agent.get('pipeline') or []}
            (d / 'plan.yaml').write_text(yaml.safe_dump(plan, allow_unicode=True,
                                                        sort_keys=False), encoding='utf-8')
        except Exception:
            pass
    return d


def get_state(d: Path) -> dict:
    return load_json(d / 'state.json', {'status': 'new', 'progress': 0, 'step': 0})


def save_state(d: Path, st: dict):
    st['updated'] = now()
    save_json(d / 'state.json', st)
    update_orders_status(st.get('number', ''), st.get('status', 'new'))


def log_line(d: Path, **kw):
    row = {'ts': now(), **kw}
    with (d / 'log.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps(row, ensure_ascii=False) + '\n')
    return row


def update_orders_status(number: str, status: str):
    """Зеркалим статус заказа в orders. number вида WO-<hash> неизменен."""
    try:
        c = db()
        with c.cursor() as cur:
            cur.execute("UPDATE orders SET status=%s WHERE number=%s", (status, number))
        c.close()
    except Exception:
        pass


def fetch_order(number: str):
    """Читает заказ из orders по номеру (для бутстрапа папки)."""
    c = db()
    with c.cursor() as cur:
        cur.execute("SELECT number,source,job,agent_code,client,payload,amount,status FROM orders WHERE number=%s LIMIT 1",
                    (number,))
        r = cur.fetchone()
    c.close()
    if not r:
        return None
    if isinstance(r.get('payload'), str) and r['payload']:
        try:
            r['payload'] = json.loads(r['payload'])
        except Exception:
            pass
    return r


def find_agent(slug: str):
    c = db()
    with c.cursor() as cur:
        cur.execute("SELECT * FROM agents WHERE slug=%s LIMIT 1", (slug,))
        r = cur.fetchone()
    c.close()
    if not r:
        return None
    for k in ('models', 'pipeline', 'io', 'questions', 'limits'):
        if isinstance(r.get(k), str) and r[k]:
            try:
                r[k] = json.loads(r[k])
            except Exception:
                pass
    return r


def list_agents(only_live: bool = False):
    """Все агенты (с декодом JSON-полей). only_live — только status='live'."""
    c = db()
    with c.cursor() as cur:
        if only_live:
            cur.execute("SELECT * FROM agents WHERE status='live' ORDER BY cat,id")
        else:
            cur.execute("SELECT * FROM agents ORDER BY cat,id")
        rows = cur.fetchall()
    c.close()
    out = []
    for r in rows:
        r = dict(r)
        for k in ('models', 'pipeline', 'io', 'questions', 'limits'):
            if isinstance(r.get(k), str) and r[k]:
                try:
                    r[k] = json.loads(r[k])
                except Exception:
                    pass
        out.append(r)
    return out


# ── LLM-провайдеры ─────────────────────────────────────────────────────────

def xai_key() -> str:
    try:
        return (ROOT / 'xai.key').read_text().strip()
    except Exception:
        return ''


MODELS = {}

def _register(name):
    def deco(fn):
        MODELS[name.lower()] = fn
        return fn
    return deco


@_register('grok')
def call_grok(model: str, messages: list, max_tokens: int = 1200):
    import httpx
    key = xai_key()
    if not key:
        raise RuntimeError('нет xai.key')
    url = 'https://api.x.ai/v1/chat/completions'
    body = {'model': model, 'messages': messages, 'max_tokens': max_tokens}
    r = httpx.post(url, headers={'Authorization': f'Bearer {key}',
                                 'Content-Type': 'application/json'}, json=body, timeout=240)
    if r.status_code != 200:
        raise RuntimeError(f'xai {r.status_code}: {r.text[:200]}')
    d = r.json()
    return d['choices'][0]['message']['content']


@_register('claude')
def call_claude(model: str, messages: list, max_tokens: int = 1200):
    import httpx
    key = ""
    try:
        key = (ROOT / 'anthropic.key').read_text().strip()
    except Exception:
        pass
    if not key:
        raise RuntimeError('нет anthropic.key (провайдер Claude не настроен)')
    body = {'model': model, 'max_tokens': max_tokens, 'messages': [
        {'role': m['role'], 'content': m['content']}
        for m in messages if m.get('role') in ('user', 'assistant')
    ]}
    if messages and messages[0].get('role') == 'system':
        body['system'] = messages[0]['content']
    r = httpx.post('https://api.anthropic.com/v1/messages',
                   headers={'x-api-key': key, 'anthropic-version': '2023-06-01',
                            'Content-Type': 'application/json'}, json=body, timeout=240)
    if r.status_code != 200:
        raise RuntimeError(f'anthropic {r.status_code}: {r.text[:200]}')
    d = r.json()
    return ' '.join(b.get('text', '') for b in d.get('content', []) if b.get('type') == 'text')


def route_model(model_name: str):
    """По имени модели выбираем реально доступного провайдера.

    На этой машине настроен только xAI (xai.key). Пайплайны агентов писаны
    под Claude/GPT/Grok, но без ключей остальных провайдеров они бы падали.
    Поэтому всё, что не grok, маршрутизируем на grok (xAI), а запрошенную
    модель честно сохраняем в журнале как 'intended'. Когда появится ключ
    провайдера — разделим по-настоящему.
    """
    m = (model_name or '').lower()
    # Единственный реальный бэкенд на текущей машине — xAI. Валидные имена
    # моделей xAI из api/run.php: grok-3, grok-4.5. Запрошенную модель,
    # которой здесь нет, не выдумываем: все идём через один рабочий алиас,
    # а 'intended' сохраняем, чтобы учёт честно говорил «запланировано на X».
    return 'grok', 'grok-4.5', model_name


@_register('gpt')
def call_gpt(model: str, messages: list, max_tokens: int = 1200):
    import httpx
    _ = httpx  # openai-совместимый вход не заведён — заглушка, роутится на grok в раннере
    raise RuntimeError('OpenAI провайдер не настроен; маршрутизируйте на grok')


def complete(provider: str, model: str, messages: list, max_tokens: int = 1200) -> str:
    fn = MODELS.get(provider)
    if fn is None:
        raise RuntimeError(f'нет провайдера {provider}')
    return fn(model, messages, max_tokens)