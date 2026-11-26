"""
Шлюз входящих заказов с бирж (ingest).

Принимает карточку, как её присылает parser.ts (title/description/price/source),
подбирает подходящего агента по ключевым словам из его role/inputs и создаёт
заказ в orders со статусом 'new' — воркер сам подберёт и исполнит. Это и есть
точка, где деньги входят в контур без ручной правки.

Матчинг консервативный: без уверенного совпадения агент не назначается —
карточка уходит как 'need-agent' (человек/след. версия решает), но НЕ теряется.
"""
from __future__ import annotations
import re, json
from urllib.parse import urlsplit
import engine as E


# Жёсткие сигналы темы → слаг. Для самых ходовых, где keywords могут не совпасть.
#
# В списке ТОЛЬКО живые агенты. Раньше здесь были и черновые (video-cut,
# logo-gen, tg-bot, site-fix...), но pick_agent берёт только status='live' —
# маркер на черновике давал no-агента и карточка уходила в needinfo.
# Тема без живого агента (видео, логотип, бот, сайты) остаётся без агента
# честно: лучше needinfo, чем назначить того, кто не работает.
#
# Английские блоки нужны для Insolvo: там все проекты на английском, и без
# них 58 карточек висели без агента.
HARD = [
    (['стать', 'пост', 'текст', 'копирайт', 'публикац', 'статья', 'описан', 'презентац', 'содержание', 'реферат', 'сообщение'], 'text-copy'),
    (['смет', 'отчёт', 'таблиц', 'реестр', 'документ', 'расчёт', 'анализ данных'], 'docs-work'),
    (['нейро', 'портрет', 'фотосесси', 'образ', 'стиль'], 'neuro-photo'),
    (['реставр', 'восстанов', ' старое фото', 'поцарапан', 'поврежден'], 'photo-restore'),
    (['карточк', 'озон', 'wildberries', 'маркетплейс', 'объявлен'], 'market-cards'),
    (['баннер', 'креатив', 'реклам', 'промо-график'], 'ads-creative'),
    (['парсер', 'парсинг', 'сбор данных', 'выгрузк', 'таблиц из сайтов', 'скрап'], 'auto-parse'),
    # Отзывы и карточки на площадках — это тоже текст и карточки.
    (['написать отзыв', 'оставить отзыв', 'отзыв на', 'отзывы', 'напишите отзыв',
      'отзыва', 'оценить услугу', 'оставлю отзыв', 'написать 2 отзыва'], 'text-copy'),
    (['авито', 'avito', 'объявление на авито', 'разместить объявление',
      'разместить на авито', 'карточка товара', 'фото для авито'], 'market-cards'),
    # English markers (Insolvo / Kwork English feeds).
    (['article', 'copywriting', 'rewrit', 'translate', 'translation', 'proofread',
      'blog post', 'newsletter', 'caption', 'slogan', 'script for', 'resumé',
      'resume', 'cover letter', 'write a'], 'text-copy'),
    (['spreadsheet', 'excel', 'xlsx', 'invoice', 'receipt', 'ledger', 'payroll',
      'accounting', 'financial report', 'data entry', 'transcription', 'bookkeeping',
      'report', 'document'], 'docs-work'),
    (['photo', 'photograph', 'portrait', 'product shot', 'render', 'mockup',
      'photoshoot', 'image generation', 'illustration', 'character design'], 'neuro-photo'),
    (['retouch', 'restor', 'repair', 'upscale', 'coloriz', 'background removal',
      'remove background', 'enhance quality', 'denois', 'blurry'], 'photo-restore'),
    (['marketplace', 'listing', 'card for', 'product card', 'wildberries',
      'ozon', 'amazon listing', 'etsy', 'product description'], 'market-cards'),
    (['banner', 'creative', 'advertising', 'ad for', 'ad design', 'flyer'], 'ads-creative'),
    (['scraping', 'scraper', 'parse data', 'crawl', 'data extraction',
      'collect data', 'extract data'], 'auto-parse'),
]


def _hit(text, k):
    """Маркер в тексте как слово, а не как случайная подстрока.

    Баг, пойманный на реальной подаче: ключ 'бот' матчился внутри «работ» и
    «доработка» → сайт-редактирование уходило агенту-боту. Короткие маркеры
    (<4) должны стоять отдельно (обрамлены не-буквой), длинные — по корню (4)
    осмысленных слов.
    """
    if len(k) <= 3:
        # короткий маркер: только самостоятельное слово
        return re.search(r'(?<![а-яёa-z0-9])' + re.escape(k) + r'(?![а-яёa-z0-9])', text) is not None
    return k in text or k[:4] in text


def pick_agent(card: dict):
    """Возвращает слаг агента или None, если уверенного совпадения нет."""
    text = ((card.get('title') or '') + ' ' + (card.get('description') or '')).lower()

    for kws, slug in HARD:
        if any(_hit(text, k) for k in kws):
            return slug

    # мягкий матч по role каждого агента: ищем его значимые слова в карточке
    agents = E.list_agents()
    best, best_score = None, 0
    for a in agents:
        if a.get('status') != 'live':
            continue  # только live-агенты берут реальные заказы
        role = (a.get('role') or '').lower()
        words = [w for w in re.split(r'[^а-яёa-z0-9-]+', role) if len(w) > 4]
        score = sum(1 for w in set(words) if w in text)
        if score > best_score:
            best, best_score = a['slug'], score
    return best if best_score >= 2 else None


def ingest(card: dict) -> dict:
    """Создаёт заказ из карточки. Возвращает {ok, number, agent, ...}.

    Карточка без подходящего агента не теряется: заводим заказ со статусом
    needinfo и пустым агентом, чтобы он был виден в таблице заказов и его
    можно было доработать вручную (агента назначают позже).
    """
    source = (card.get('source') or 'manual').lower()
    external = (card.get('external_id') or card.get('id') or '')
    slug = (card.get('slug') or pick_agent(card) or '')

    # номер заказа — тот же идемпотентный хеш, что и order.php: source первые 2 + sha1
    import hashlib
    number = source[:2].upper() + '-' + hashlib.sha1(f'{source}:{external}'.encode()).hexdigest()[:8]

    agent = E.find_agent(slug) if slug else None
    if agent and agent.get('status') != 'live':
        agent = None
        slug = ''

    payload = {
        'external_id': external,
        'title': card.get('title', ''),
        'description': card.get('description', ''),
        'price': card.get('price'),
    }
    payload_json = json.dumps(E.clean_json(payload), ensure_ascii=False)
    # Песочница — не production: в orders такие карточки не идут, они живут
    # только в market_projects, откуда их берёт очередь откликов.
    if source == 'sandbox':
        _записать_в_проекты(card, '', agent, вердикт='yes')
        return {'ok': True, 'number': '', 'agent': (agent or {}).get('slug', ''), 'new': True,
                'sandbox': True}
    c = E.db()
    with c.cursor() as cur:
        cur.execute("""INSERT INTO orders (number,source,job,agent_code,client,payload,amount,tokens,status)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)""",
                    (number, source, slug, (agent or {}).get('code', ''), card.get('client', ''),
                     payload_json, card.get('price') or 0, (agent or {}).get('tokens') or 0,
                     'new' if agent else 'needinfo'))
        c.commit()
        inserted = cur.rowcount != 0  # false = дубликат (уже видели)
    c.close()

    # Та же карточка попадает в market_projects: оттуда берётся очередь
    # откликов (/api/win/bids) и хранится переписка по проекту.
    _записать_в_проекты(card, number, agent)

    if not agent:
        return {'ok': True, 'number': number, 'agent': '', 'new': inserted,
                'need_agent': True, 'error': 'агент не назначен — ждёт назначения'}
    return {'ok': True, 'number': number, 'agent': slug, 'new': inserted}


def _sanitize_attachments(source: str, attachments) -> list[dict]:
    """Drop FL's fixed chrome icons while preserving project files and local paths."""
    result=[]
    for item in attachments or []:
        if not isinstance(item,dict):
            continue
        if str(source).lower()=="fl":
            try:
                url=urlsplit(str(item.get('url') or ''))
                if url.hostname and url.hostname.lower()=="st.fl.ru" and url.path.lower().startswith('/images/'):
                    continue
            except Exception:
                pass
        result.append(item)
    return result


def _записать_в_проекты(card: dict, number: str, agent, вердикт: str = 'yes') -> None:
    """Дублирует карточку в market_projects — источник очереди откликов."""
    try:
        c = E.db()
        with c.cursor() as cur:
            raw_card = dict(card)
            raw_card['attachments'] = raw_card.get('attachments') or raw_card.get('attach') or []
            source = (card.get('source') or 'manual').lower()
            external_id = str(card.get('external_id') or card.get('id') or '')[:191]
            cur.execute("SELECT raw_json FROM market_projects WHERE source=%s AND external_id=%s LIMIT 1",(source,external_id))
            previous = cur.fetchone()
            previous_raw = {}
            if previous:
                try:
                    previous_raw=json.loads(previous.get('raw_json') or '{}') if isinstance(previous.get('raw_json'),str) else (previous.get('raw_json') or {})
                    if not isinstance(previous_raw, dict):
                        previous_raw={}
                except Exception:
                    previous_raw={}
            if not raw_card['attachments']:
                raw_card['attachments']=previous_raw.get('attachments') or []
            import customer_store
            incoming_profile=customer_store.normalize_customer_profile(source,card.get('customer_profile'))
            previous_profile=customer_store.normalize_customer_profile(source,previous_raw.get('customer_profile'))
            customer_profile=incoming_profile or previous_profile
            if customer_profile:
                raw_card['customer_profile']=customer_profile
            else:
                raw_card.pop('customer_profile',None)
            raw_card['attachments'] = _sanitize_attachments(source, raw_card['attachments'])
            # вложения: имена+ссылки в конец описания — видит оценщик и карточки
            прик = raw_card.get('attachments') or []
            оп = card.get('description') or ''
            if прик:
                строки = "\n".join("📎 %s — %s" % (a.get('name') or 'файл', a.get('url') or '') for a in прик)
                оп = (оп + "\n\nВложения:\n" + строки).strip()

            cur.execute(
                "INSERT INTO market_projects "
                "(source, external_id, title, description, project_url, client, price, currency, "
                " source_status, status, status_note, raw_json, analysis_json, agent_slug, "
                " order_number, parser_updated_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'open','new',%s,%s,%s,%s,%s,NOW()) "
                "ON DUPLICATE KEY UPDATE "
                "  title=VALUES(title), description=VALUES(description), price=VALUES(price), "
                "  project_url=VALUES(project_url), client=VALUES(client), currency=VALUES(currency),raw_json=VALUES(raw_json), "
                "  source_status=VALUES(source_status), agent_slug=VALUES(agent_slug), "
                "  order_number=VALUES(order_number), parser_updated_at=NOW()",
                (source,
                 external_id,
                 str(card.get('title') or '')[:500],
                 (оп or '')[:6000],
                 str(card.get('url') or '')[:700],
                 str(card.get('client') or '')[:191],
                 float(card.get('price') or 0),
                 str(card.get('currency') or 'RUB')[:12],
                 'ждёт назначения агента' if not agent else '',
                 json.dumps(raw_card, ensure_ascii=False, default=str),
                 json.dumps({'verdict': 'yes', 'summary': 'принято парсером'}, ensure_ascii=False),
                 (agent or {}).get('slug') or '',
                 number))
        c.commit()
        c.close()
        if customer_profile:
            try:
                customer_store.store_for_project(source, external_id, customer_profile)
            except Exception as customer_error:
                print('  (customer profile association failed: %s)' % type(customer_error).__name__)
    except Exception as e:
        print('  (market_projects не обновился: %s)' % e)