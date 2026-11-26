# -*- coding: utf-8 -*-
"""Фикс замыкания: descriptions возвращаются из evaluate и мержатся снаружи."""
from pathlib import Path

p = Path(r"C:\Users\Administrator\browser-automation\wz-demand.ts")
s = p.read_text(encoding="utf-8")
start = s.find("// Полные тексты: у каждой карточки дёргаем API")
end = s.find('console.log(JSON.stringify({ собрано: данные.length, заказы: данные }, null, 1));', start)
assert start > 0 and end > start
new = '''// Полные тексты: у каждой карточки дёргаем API заказа (JSON, куки сессии)
const обогащение = await page.evaluate(async (цели: Array<{ id: string; mass: boolean }>) => {
  const res: Record<string, { description?: string; title?: string; price?: number | null }> = {};
  for (const { id, mass } of цели) {
    try {
      const путь = mass ? "/api/mass-order/v1/" + id : "/api/order/v1/" + id;
      const r = await fetch("https://client.work-zilla.com" + путь, { credentials: "include" });
      const j = JSON.parse(await r.text());
      const д = j?.data || {};
      const п: { description?: string; title?: string; price?: number | null } = {};
      if (д.description) п.description = String(д.description).slice(0, 6000);
      if (д.subject) п.title = String(д.subject).slice(0, 200);
      if (д.price || д.budget) п.price = Number(д.price || д.budget) || null;
      res[id] = п;
    } catch { /* заказ закрылся — оставляем карточечный текст */ }
  }
  return res;
}, данные.map((з: any) => ({ id: String(з.id), mass: String(з.url).includes("mass-order") })));
for (const з of данные) {
  const о = обогащение[String(з.id)];
  if (о) {
    if (о.description) з.description = о.description;
    if (о.title) з.title = о.title;
    if (о.price) з.price = о.price;
  }
}

'''
s = s[:start] + new + s[end:]
p.write_text(s, encoding="utf-8")
print("wz closure fixed")

p = Path(r"C:\Users\Administrator\browser-automation\fl-demand.ts")
s = p.read_text(encoding="utf-8")
start = s.find("// Полные тексты: страница проекта")
end = s.find('console.log(JSON.stringify({ собрано: данные.length, заказы: данные }, null, 1));', start)
assert start > 0 and end > start
new = '''// Полные тексты: страница проекта, блок .fl-project-content__description-text
const полные = await page.evaluate(async (ids: string[]) => {
  const res: Record<string, string> = {};
  for (const id of ids) {
    try {
      const r = await fetch("https://www.fl.ru/projects/" + id + "/", { credentials: "include" });
      const doc = new DOMParser().parseFromString(await r.text(), "text/html");
      const блок = doc.querySelector(".fl-project-content__description-text");
      res[id] = ((блок as HTMLElement)?.textContent || "").trim().slice(0, 6000);
    } catch { /* пропускаем */ }
  }
  return res;
}, данные.map((з: any) => String(з.id)));
for (const з of данные) {
  const полный = полные[String(з.id)];
  if (полный) з.description = полный;
}

'''
s = s[:start] + new + s[end:]
p.write_text(s, encoding="utf-8")
print("fl closure fixed")
