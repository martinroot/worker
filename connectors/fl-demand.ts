// Коннектор fl.ru: снапшот ленты проектов через видимый Chrome (CDP :9222).
//   bun fl-demand.ts [лимит=60]
// Вывод: JSON {собрано, заказы:[{id,title,price,replies,url}]}
import { attachToVisible, shutdown } from "./browser";

const ЛИМИТ = Number(process.argv[2] || 60);
const ctx = await attachToVisible();
const page = await ctx.newPage();
await page.goto("https://www.fl.ru/projects/", { waitUntil: "domcontentloaded", timeout: 60000 });
await page.waitForTimeout(8000);

const данные = await page.evaluate((лимит: number) => {
  const out: any[] = [];
  const карточки = [...document.querySelectorAll<HTMLElement>("[id^=project-item]")];
  for (const c of карточки) {
    if (out.length >= лимит) break;
    const текст = (c.innerText || "").replace(/\s+/g, " ").trim();
    if (!текст) continue;
    const цена = (текст.match(/(\d[\d\s]{2,12})\s*(₽|руб|rur)/i) || [])[1];
    const отклики = (текст.match(/(\d+)\s*(отклик|предложени)/i) || [])[1];
    const a = c.querySelector("a[href*='/projects/']");
    out.push({
      id: (c.id || "").replace("project-item", ""),
      title: текст.slice(0, 160),
      price: цена ? Number(цена.replace(/\s/g, "")) : null,
      replies: отклики ? Number(отклики) : null,
      url: a ? (a as HTMLAnchorElement).href : "",
    });
  }
  return out;
}, ЛИМИТ);

console.log(JSON.stringify({ собрано: данные.length, заказы: данные }, null, 1));
await page.close();
await shutdown();
