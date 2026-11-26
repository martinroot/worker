# -*- coding: utf-8 -*-
"""WZ: обогащение через вторую вкладку (SPA-детали, .description-content)."""
from pathlib import Path

p = Path(r"C:\Users\Administrator\browser-automation\wz-demand.ts")
s = p.read_text(encoding="utf-8")
start = s.find("// Полные тексты: у каждой карточки дёргаем API")
end = s.find('console.log(JSON.stringify({ собрано: данные.length, заказы: данные }, null, 1));', start)
assert start > 0 and end > start
new = '''// Полные тексты: API заказа отдаёт 102 из контекста ленты,
// поэтому открываем отдельную вкладку деталей и читаем .description-content.
const дед = await ctx.newPage();
try {
  for (const з of данные) {
    if (String(з.description || "").length >= 500) continue; // уже полный
    try {
      await дед.goto(String(з.url), { waitUntil: "domcontentloaded", timeout: 45000 });
      await дед.waitForSelector(".description-content", { timeout: 12000 }).catch(() => {});
      const полное = await дед.evaluate(() =>
        ((document.querySelector(".description-content") as HTMLElement)?.innerText || "")
          .replace(/\\s+/g, " ").trim().slice(0, 6000));
      if (полное && полное.length > String(з.description || "").length) з.description = полное;
    } catch { /* заказ закрылся — оставляем карточечный текст */ }
  }
} finally {
  await дед.close().catch(() => {});
}

'''
s = s[:start] + new + s[end:]
p.write_text(s, encoding="utf-8")
print("wz tab enrichment")
