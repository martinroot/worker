# -*- coding: utf-8 -*-
"""Полные тексты со страниц/API заказов: WZ через /api/order|mass-order/v1/{id},
FL через страницу проекта (.fl-project-content__description-text)."""
from pathlib import Path

# --- WZ ---
p = Path(r"C:\Users\Administrator\browser-automation\wz-demand.ts")
s = p.read_text(encoding="utf-8")
anchor = 'console.log(JSON.stringify({ собрано: данные.length, заказы: данные }, null, 1));'
assert s.count(anchor) == 1, "wz anchor"
new = '''// Полные тексты: у каждой карточки дёргаем API заказа (JSON, куки сессии)
await page.evaluate(async (ids: Array<{ id: string; mass: boolean }>) => {
  for (const { id, mass } of ids) {
    try {
      const путь = mass ? "/api/mass-order/v1/" + id : "/api/order/v1/" + id;
      const r = await fetch("https://client.work-zilla.com" + путь, { credentials: "include" });
      const j = JSON.parse(await r.text());
      const д = j?.data || {};
      const з = данные.find((x: any) => x.id === id);
      if (з) {
        if (д.description) з.description = String(д.description).slice(0, 6000);
        if (д.subject) з.title = String(д.subject).slice(0, 200);
        if (д.price || д.budget) з.price = Number(д.price || д.budget) || з.price;
      }
    } catch { /* заказ закрылся — оставляем карточечный текст */ }
  }
}, данные.map((з: any) => ({ id: String(з.id), mass: String(з.url).includes("mass-order") })));

console.log(JSON.stringify({ собрано: данные.length, заказы: данные }, null, 1));'''
s = s.replace(anchor, new)
p.write_text(s, encoding="utf-8")
print("wz api full text")

# --- FL ---
p = Path(r"C:\Users\Administrator\browser-automation\fl-demand.ts")
s = p.read_text(encoding="utf-8")
anchor = 'console.log(JSON.stringify({ собрано: данные.length, заказы: данные }, null, 1));'
assert s.count(anchor) == 1, "fl anchor"
new = '''// Полные тексты: страница проекта, блок .fl-project-content__description-text
await page.evaluate(async (ids: string[]) => {
  for (const id of ids) {
    try {
      const r = await fetch("https://www.fl.ru/projects/" + id + "/", { credentials: "include" });
      const doc = new DOMParser().parseFromString(await r.text(), "text/html");
      const блок = doc.querySelector(".fl-project-content__description-text");
      const полный = ((блок as HTMLElement)?.textContent || "").trim().slice(0, 6000);
      const з = данные.find((x: any) => String(x.id) === id);
      if (з && полный) з.description = полный;
    } catch { /* пропускаем */ }
  }
}, данные.map((з: any) => String(з.id)));

console.log(JSON.stringify({ собрано: данные.length, заказы: данные }, null, 1));'''
s = s.replace(anchor, new)
p.write_text(s, encoding="utf-8")
print("fl page full text")
