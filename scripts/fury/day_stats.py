"""Статистика за день по заголовкам проектов + блеклист + аккаунты пула."""
import json, re, sqlite3, sys
from collections import Counter, defaultdict
from pathlib import Path
sys.path.insert(0, 'C:/sites/joblock/portal')
import engine

DAY = '2026-11-23'
SERVICES = {
    'яндекс': ['яндекс', 'yandex'],
    'карты': ['карты', 'карт', '2gis', '2гис', 'google maps', 'гугл карт'],
    'авито': ['авито', 'avito'],
    'reddit': ['reddit', 'реддит'],
    'google': ['google', 'гугл'],
    'отзовик': ['отзовик', 'otzovik'],
    'инстаграм': ['инстаграм', 'instagram'],
    'ютуб': ['ютуб', 'youtube'],
    'телеграм': ['телеграм', 'telegram'],
    'кwork': ['kwork', 'кворк'],
}
BLACK_MARKERS = ['скам', 'фишинг', 'партнёрск', 'партнерск', 'отзывы на картах',
                 'простое задание', 'оформление дебетовой', 'новичкам', 'звонок']

conn = engine.db()
with conn.cursor() as c:
    c.execute("SELECT id,source,status,title,price,created_at,analysis_json FROM market_projects WHERE DATE(created_at)=%s", (DAY,))
    rows = c.fetchall()
conn.close()

def service_of(text):
    t = (text or '').lower()
    found = []
    if any(k in t for k in ('авито', 'avito')): found.append('авито')
    if any(k in t for k in ('reddit', 'реддит')): found.append('reddit')
    if any(k in t for k in ('яндекс', 'yandex')): found.append('яндекс')
    if any(k in t for k in ('google', 'гугл')): found.append('google')
    if any(k in t for k in ('отзовик', 'otzovik')): found.append('отзовик')
    if any(k in t for k in ('инстаграм', 'instagram')): found.append('инстаграм')
    if any(k in t for k in ('ютуб', 'youtube')): found.append('ютуб')
    if any(k in t for k in ('телеграм', 'telegram')): found.append('телеграм')
    maps_context = any(k in t for k in (
        'яндекс карт', 'yandex maps', 'google maps', 'гугл карт', 'google карт',
        '2gis', '2гис', 'на картах', 'карты только', 'отзыв на карте', 'отзывы на картах',
    ))
    if maps_context: found.append('карты')
    return found or ['другое']

stats = Counter()
by_source = Counter()
examples = defaultdict(list)
black_hits = Counter()
for r in rows:
    title = r['title'] or ''
    t = title.lower()
    svcs = service_of(title)
    is_black = r['status'] == 'black' or any(m in t for m in BLACK_MARKERS)
    for s in svcs:
        stats[(s, 'black' if is_black else 'active')] += 1
        by_source[(s, r['source'])] += 1
        if len(examples[s]) < 2:
            examples[s].append(title[:65])
    if is_black:
        black_hits['status_or_marker'] += 1

con = sqlite3.connect('C:/Users/Administrator/browser-automation/reviews/data/registry.db')
con.row_factory = sqlite3.Row
acc = [dict(x) for x in con.execute("select id,login,status,daily_limit,used_today,day from accounts where status in ('active','warming') order by id")]
posted = [tuple(x) for x in con.execute("select account_id,platform,count(*) from reviews where date(created_at)=? group by account_id,platform", (DAY,))]
jobs_today = [tuple(x) for x in con.execute("select service,count(*) from jobs where date(created_at)=? group by service", (DAY,))]
con.close()

yand_active = stats[('яндекс','active')] + stats[('карты','active')]
per_account = [{'id': a['id'], 'status': a['status'], 'limit': a['daily_limit'],
                'used_today': a['used_today'], 'posted_today': sum(n for aid,plat,n in posted if aid==a['id']),
                'share_yandex_maps_if_even': round(yand_active/len(acc)) if acc else 0}
               for a in acc]
out = {'day': DAY, 'projects_total': len(rows),
       'by_service': [{'service': s, 'black': stats[(s,'black')], 'active': stats[(s,'active')], 'examples': examples[s]}
                      for s in sorted({k[0] for k in stats})],
       'by_source': [{'service': s, 'source': src, 'n': n} for (s,src),n in sorted(by_source.items())],
       'black_total': sum(v for (s,k),v in stats.items() if k=='black'),
       'accounts': per_account, 'reviews_posted_today': posted, 'jobs_today': jobs_today,
       'yandex_maps_active': yand_active}
Path('C:/Users/Administrator/AppData/Local/Temp/fury-install/reviews_day_stats.json').write_text(
    json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')

print('DAY',DAY,'PROJECTS',len(rows),'BLACK',out['black_total'])
for x in out['by_service']:
    print(f"  {x['service']:<12} active={x['active']:<4} black={x['black']:<4} eg={x['examples'][0] if x['examples'] else ''}")
print('ACCOUNTS active',len(acc),'posted_today',posted,'jobs_today',jobs_today)
print('FILE','C:/Users/Administrator/AppData/Local/Temp/fury-install/reviews_day_stats.json')
