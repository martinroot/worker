"""Проверка подбора агента на реальных карточках из базы.

Берём все заказы, прогоняем pick_agent и считаем, сколько получают агента.
Правило проверки: агент должен существовать и быть live.
"""
import json
import sys
from collections import Counter

sys.path.insert(0, r"C:\sites\joblock\portal")
import engine
import ingest

c = engine.db()
cur = c.cursor()
cur.execute("SELECT number, source, payload FROM orders")
rows = cur.fetchall()
c.close()

ЖИВЫЕ = {a["slug"] for a in engine.list_agents() if a.get("status") == "live"}

счётчик = Counter()
примеры = []
for r in rows:
    try:
        p = json.loads(r["payload"] or "{}")
    except ValueError:
        p = {}
    card = {"title": p.get("title", ""), "description": p.get("description", "")}
    slug = ingest.pick_agent(card)
    if slug and slug in ЖИВЫЕ:
        счётчик[slug] += 1
    else:
        счётчик["— без агента —"] += 1
        if len(примеры) < 12:
            примеры.append((r["source"], p.get("title", "")[:70]))

всего = len(rows)
с_агентом = sum(v for k, v in счётчик.items() if k != "— без агента —")
print(f"всего заказов: {всего}")
print(f"агент подобран: {с_агентом} ({с_агентом * 100 // max(всего, 1)}%)")
print("распределение:")
for k, v in счётчик.most_common():
    print(f"  {k}: {v}")
print("\nпримеры без агента:")
for s, t in примеры:
    print(f"  [{s}] {t}")
