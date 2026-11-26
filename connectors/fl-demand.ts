// Коннектор fl.ru: постоянная вкладка биржи, переключение + чтение DOM.
// AJAX-native: полный reload не чаще, чем раз в 10 минут (иначе только чтение).
//   bun fl-demand.ts [лимит=60]
// Вывод: JSON {собрано, заказы:[{id,title,price,replies,url}]}
import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { attachToVisible, shutdown } from "./browser";
import { maybeActivate } from "./tab-activate.ts";
import { collectAttachments } from "./marketplace-attachments";
import { pendingDetailIds, readCachedDetail, recordDetailFailure, type MarketplaceDetailCache } from "./marketplace-detail-cache";

const ЛИМИТ = Number(process.argv[2] || 60);
const STAMP = "C:/Users/Administrator/browser-automation/out/.fl_last_reload";
const RELOAD_MS = 10 * 60 * 1000;
const DETAIL_CACHE_PATH = "C:/Users/Administrator/browser-automation/out/.fl_detail_cache.json";
const DETAIL_TTL_MS = 30 * 24 * 60 * 60 * 1000;
const DETAIL_BATCH_SIZE = 5;
const DETAIL_FAILURE_BACKOFF_MS = 10 * 60 * 1000;
let detailCache: MarketplaceDetailCache = {};
mkdirSync("C:/Users/Administrator/browser-automation/out", { recursive: true });
if (existsSync(DETAIL_CACHE_PATH)) {
  try {
    const parsed = JSON.parse(readFileSync(DETAIL_CACHE_PATH, "utf8"));
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) detailCache = parsed as MarketplaceDetailCache;
  } catch { detailCache = {}; }
}

const ctx = await attachToVisible();
// постоянная вкладка биржи: находим по домену, не сбрасываем, показываем оператору
let page = ctx.pages().find(pg => pg.url().includes("fl.ru"));
if (!page) {
  page = await ctx.newPage();
  await page.goto("https://www.fl.ru/projects/", { waitUntil: "domcontentloaded", timeout: 45000 });
}
await maybeActivate(page);

// жёсткий reload не чаще 10 минут
const давно = !existsSync(STAMP) || (Date.now() - Number(readFileSync(STAMP, "utf8")) > RELOAD_MS);
if (давно) {
  try {
    await page.reload({ waitUntil: "domcontentloaded", timeout: 60000 });
  } catch { /* тихо: читаем то, что отдала вкладка */ }
  writeFileSync(STAMP, String(Date.now()));
}
await page.waitForTimeout(3000);

const данные = await page.evaluate((лимит: number) => {
  const out: any[] = [];
  const карточки = [...document.querySelectorAll<HTMLElement>("[id^=project-item]")];
  for (const c of карточки) {
    if (out.length >= лимит) break;
    const заг_эл = c.querySelector("a.pt-1, .b-post__titlelink, a[href*='/projects/']");
    const заголовок = ((заг_эл?.innerText) || (c.innerText || "").split("\n")[0] || "")
      .replace(/\s+/g, " ").trim();
    const текст = (c.innerText || "").replace(/\s+/g, " ").trim();
    if (!текст) continue;
    // бюджет в DOM отдельным блоком .b-post__price ("40 000 ₽" / "по договоренности")
    const цена_эл = c.querySelector(".b-post__price");
    const цена_текст = цена_эл ? (цена_эл.innerText || "").replace(/ /g, " ").trim() : "";
    const цена = цена_текст.includes("договор")
      ? null
      : ((цена_текст.match(/\d[\d\s]{0,11}/) || [])[0] ?? null);
    const отклики = (текст.match(/(\d+)\s*(отклик|предложени)/i) || [])[1];
    const a = c.querySelector("a[href*='/projects/']");
    out.push({
      id: (c.id || "").replace("project-item", ""),
      title: (заголовок || текст.slice(0, 160)).slice(0, 200),
      description: текст.slice(0, 1200),
      price: цена ? Number(цена.replace(/[\s ]/g, "")) : null,
      replies: отклики ? Number(отклики) : null,
      url: a ? (a as HTMLAnchorElement).href : "",
      attach: [],
    });
  }
  return out;
}, ЛИМИТ);

const detailIds = pendingDetailIds(данные.map((з: any) => String(з.id)), detailCache, Date.now(), DETAIL_TTL_MS, DETAIL_BATCH_SIZE);
const полные: Record<string, {description:string;html:string}> = detailIds.length
  ? await page.evaluate(async (ids: string[]) => {
      const results: Record<string, {description:string;html:string}> = {};
      for (const id of ids) {
        try {
          const response = await fetch("https://www.fl.ru/projects/" + id + "/", { credentials: "include" });
          if (!response.ok) continue;
          const htmlText = await response.text();
          const doc = new DOMParser().parseFromString(htmlText, "text/html");
          const block = doc.querySelector(".fl-project-content__description-text");
          const description = ((block as HTMLElement)?.textContent || "").trim().slice(0, 6000);
          if (description) results[id] = { description, html: htmlText };
        } catch { /* пер-заказный backoff будет применён ниже */ }
      }
      return results;
    }, detailIds)
  : {};
const ordersById = new Map(данные.map((з: any) => [String(з.id), з]));
for (const id of detailIds) {
  const full = полные[id];
  const order: any = ordersById.get(id);
  if (full?.description && order) {
    let attachments: any[] = [];
    try {
      const projectUrl = order.url || `https://www.fl.ru/projects/${id}/`;
      attachments = await collectAttachments(page, full.html, projectUrl, "FL", `FL-${id}`);
    } catch { /* полный текст остаётся пригодным; вложения можно повторно снять при TTL refresh */ }
    detailCache[id] = { fetched_at: Date.now(), description: full.description, attachments };
  } else {
    recordDetailFailure(detailCache, id, Date.now(), DETAIL_FAILURE_BACKOFF_MS);
  }
}
const cacheNow = Date.now();
writeFileSync(DETAIL_CACHE_PATH + ".tmp", JSON.stringify(detailCache), "utf8");
renameSync(DETAIL_CACHE_PATH + ".tmp", DETAIL_CACHE_PATH);
const enriched: any[] = [];
for (const order of данные) {
  const id = String(order.id);
  const entry = detailCache[id];
  if (!entry?.description || cacheNow - entry.fetched_at >= DETAIL_TTL_MS) continue;
  enriched.push(readCachedDetail(order, detailCache, cacheNow, DETAIL_TTL_MS));
}

console.log(JSON.stringify({ лента_найдено: данные.length, собрано: enriched.length, заказы: enriched }, null, 1));
// вкладка биржи остаётся как есть — AJAX-состояние сохраняется
await shutdown();
