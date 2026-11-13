// Съём спроса Workzilla: лента заданий по ключевому слову через видимый Chrome.
//   bun wz-demand.ts "<запрос>" [лимит=50]
import { attachToVisible, shutdown } from "./browser";

const ЗАПРОС = process.argv[2] || "";
const ЛИМИТ = Number(process.argv[3] || 50);

const ctx = await attachToVisible();
const page = await ctx.newPage();
const url = ЗАПРОС
  ? `https://client.work-zilla.com/freelancer?search=${encodeURIComponent(ЗАПРОС)}`
  : "https://client.work-zilla.com/freelancer";
await page.goto(url, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForTimeout(8000);

const данные = await page.evaluate((лимит: number) => {
  const карточки = [...document.querySelectorAll<HTMLElement>("[data-order-id]")];
  const out: any[] = [];
  for (const c of карточки) {
    if (out.length >= лимит) break;
    const текст = (c.innerText || "").replace(/\s+/g, " ").trim();
    if (!текст) continue;
    // цена Workzilla пишется числом в конце карточки (без символа валюты)
    const числа = текст.match(/\d[\d\s]{2,12}(?=\s|$)/g);
    const цена = числа ? числа[числа.length - 1] : null;
    const отклики = (текст.match(/(\d+)\s*(отклик|ответ|заявк|предлож)/i) || [])[1];
    const a = c.querySelector("a[href]");
    out.push({
      id: c.dataset.orderId,
      title: текст.slice(0, 140),
      price: цена ? Number(цена.replace(/\s/g, "")) : null,
      replies: отклики ? Number(отклики) : null,
      url: a ? (a as HTMLAnchorElement).href : "",
    });
  }
  return out;
}, ЛИМИТ);

console.log(JSON.stringify({ запрос: ЗАПРОС, собрано: данные.length, заказы: данные }, null, 1));
await page.close();
await shutdown();
