"""Переназначает агента по уже принятым заказам.

Заказы, принятые до правки списка маркеров, лежали без агента (needinfo).
Здесь мы пересчитываем агента по текущим правилам и обновляем заказ.
Заказы с агентом не трогаем — назначение человека важнее пересчёта.
"""
import json
import sys
from collections import Counter

sys.path.insert(0, r"C:\sites\joblock\portal")
import engine
import ingest

c = engine.db()
cur = c.cursor()
cur.execute("SELECT number, source, job, agent_code, payload, status FROM orders")
rows = cur.fetchall()

ЖИВЫЕ = {a["slug"]: a for a in engine.list_agents() if a.get("status") == "live"}
пересчитано = Counter()
осталось = 0

for r in rows:
    if r["agent_code"]:
        continue
    try:
        p = json.loads(r["payload"] or "{}")
    except ValueError:
        p = {}
    slug = ingest.pick_agent({"title": p.get("title", ""), "description": p.get("description", "")})
    if not slug or slug not in ЖИВЫЕ:
        осталось += 1
        continue
    agent = ЖИВЫЕ[slug]
    cur.execute("UPDATE orders SET job=%s, agent_code=%s, status='new' WHERE number=%s",
                (slug, agent.get("code") or "", r["number"]))
    cur.execute("UPDATE market_projects SET agent_slug=%s WHERE source=%s AND order_number=%s",
                (slug, r["source"], r["number"]))
    пересчитано[slug] += 1

c.commit()
cur.execute("SELECT status, COUNT(*) n FROM orders GROUP BY status")
print("назначено по агентам:", dict(пересчитано))
print("осталось без агента:", осталось)
print("статусы заказов:", cur.fetchall())
c.close()
