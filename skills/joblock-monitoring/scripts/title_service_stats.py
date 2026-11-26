"""Daily review statistics from JobLock project titles.

Usage: python title_service_stats.py [YYYY-MM-DD] [out.json]
Never prints credentials; connects through portal.engine.db().
"""
import json, re, sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

PORTAL = Path('C:/sites/joblock/portal')
REGV = Path('C:/Users/Administrator/browser-automation/reviews/data/registry.db')
sys.path.insert(0, str(PORTAL))
import engine  # noqa: E402

MAPS = ('яндекс карт', 'yandex maps', 'google maps', 'гугл карт', 'google карт',
        '2gis', '2гис', 'на картах', 'карты только', 'отзыв на карте', 'отзывы на картах')


def service_of(title: str):
    t = (title or '').lower()
    out = []
    for name, keys in (
        ('авито', ('авито', 'avito')),
        ('reddit', ('reddit', 'реддит')),
        ('яндекс', ('яндекс', 'yandex')),
        ('google', ('google', 'гугл')),
        ('отзовик', ('отзовик', 'otzovik')),
        ('инстаграм', ('инстаграм', 'instagram')),
        ('ютуб', ('ютуб', 'youtube')),
        ('телеграм', ('телеграм', 'telegram')),
    ):
        if any(k in t for k in keys):
            out.append(name)
    if any(k in t for k in MAPS):
        out.append('карты')
    return out or ['другое']


def black_markers():
    text = (PORTAL / 'mll_filter.py').read_text(encoding='utf-8')
    m = re.search(r'"чёрный"\s*:\s*"([^"]+)"', text)
    return [x.strip().lower() for x in m.group(1).split(',')] if m else []


def main():
    day = sys.argv[1] if len(sys.argv) > 1 else date.today().isoformat()
    out_path = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    markers = black_markers()
    conn = engine.db()
    with conn.cursor() as c:
        c.execute("SELECT id,source,status,title FROM market_projects WHERE DATE(created_at)=%s", (day,))
        rows = c.fetchall()
    conn.close()

    stats = Counter()
    sources = Counter()
    examples = defaultdict(list)
    for r in rows:
        title = r['title'] or ''
        rejected = r['status'] == 'black' or any(m in title.lower() for m in markers)
        for s in service_of(title):
            stats[(s, 'black' if rejected else 'active')] += 1
            sources[(s, r['source'])] += 1
            if len(examples[s]) < 2:
                examples[s].append(title[:70])

    import sqlite3
    reg = sqlite3.connect(REGV)
    reg.row_factory = sqlite3.Row
    accounts = [dict(x) for x in reg.execute(
        "SELECT id,platform,status,daily_limit,used_today FROM accounts WHERE status IN ('active','warming') ORDER BY id")]
    posted = [tuple(x) for x in reg.execute(
        "SELECT account_id,platform,count(*) FROM reviews WHERE date(created_at)=? GROUP BY account_id,platform", (day,))]
    assigned = [tuple(x) for x in reg.execute(
        "SELECT account_id,count(*) FROM assignments WHERE date(created_at)=? GROUP BY account_id", (day,))]
    reg.close()

    result = {
        'day': day, 'projects': len(rows), 'black': sum(v for k, v in stats.items() if k[1] == 'black'),
        'by_service': [{'service': s, 'active': stats[(s, 'active')], 'black': stats[(s, 'black')],
                        'examples': examples[s]} for s in sorted({k[0] for k in stats})],
        'by_source': [{'service': s, 'source': src, 'n': n} for (s, src), n in sorted(sources.items())],
        'accounts': accounts, 'reviews_published': posted, 'assignments_today': assigned,
    }
    text = json.dumps(result, ensure_ascii=False, indent=1)
    if out_path:
        out_path.write_text(text, encoding='utf-8')
        print('WROTE', out_path)
    else:
        print(text)


if __name__ == '__main__':
    main()
