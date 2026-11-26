// One-shot Insolvo feed reader. Reuses the visible tab and never submits offers.
// bun insolvo-demand.ts [limit=60]
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { attachToVisible, shutdown } from "./browser";
import { maybeActivate } from "./tab-activate.ts";
import { normalizeInsolvoCard } from "./insolvo-demand-core";

const LIMIT = Math.max(1, Math.min(100, Number(process.argv[2] || 60)));
const FEED_URL = "https://client.insolvo.com/freelancer";
const RELOAD_STAMP = "C:/Users/Administrator/browser-automation/out/.is_last_reload";
const RELOAD_MS = 10 * 60 * 1000;

const ctx = await attachToVisible();
let page = ctx.pages().find((candidate) => {
  try {
    const url = new URL(candidate.url());
    return url.hostname === "client.insolvo.com" && url.pathname.replace(/\/$/, "") === "/freelancer";
  } catch {
    return false;
  }
});
if (!page) {
  page = await ctx.newPage();
  await page.goto(FEED_URL, { waitUntil: "domcontentloaded", timeout: 60_000 });
}
await maybeActivate(page);

const lastReload = existsSync(RELOAD_STAMP) ? Number(readFileSync(RELOAD_STAMP, "utf8")) : null;
if (!Number.isFinite(lastReload) || Date.now() - Number(lastReload) >= RELOAD_MS) {
  try {
    await page.reload({ waitUntil: "domcontentloaded", timeout: 60_000 });
  } catch { /* use the currently rendered feed if reload fails */ }
  writeFileSync(RELOAD_STAMP, String(Date.now()), "utf8");
}
await page.waitForTimeout(3_000);

const rawCards = await page.evaluate((limit: number) => {
  const text = (root: Element, selector: string) => {
    const node = root.querySelector(selector);
    return (node?.textContent || "").replace(/\s+/g, " ").trim();
  };
  return [...document.querySelectorAll<HTMLElement>(".order-in-list[data-order-id]")]
    .slice(0, limit)
    .map((card) => ({
      id: card.dataset.orderId || "",
      title: text(card, ".title .text-wrapper"),
      description: text(card, ".new-order-full-description") || text(card, ".new-order-short-description"),
      price: text(card, ".price-order-in-list .param-title"),
      attachments: [],
    }));
}, LIMIT);

const seen = new Set<string>();
const orders = [];
for (const raw of rawCards) {
  const order = normalizeInsolvoCard(raw);
  if (!order || seen.has(order.id) || !order.title) continue;
  seen.add(order.id);
  orders.push(order);
}
console.log(JSON.stringify({ собрано: orders.length, заказы: orders }, null, 1));
await shutdown();
