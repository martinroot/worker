import { attachToVisible } from "./browser.ts";

const ctx = await attachToVisible();
let page = ctx.pages().find((p: any) => p.url().includes("kwork.ru/categories"));
if (!page) {
  page = ctx.pages().find((p: any) => p.url() === "chrome://newtab/") ?? await ctx.newPage();
}
await page.goto("https://kwork.ru/categories", { waitUntil: "domcontentloaded" });
await page.waitForTimeout(6000);
console.log("URL", page.url());
console.log("TITLE", await page.title());
const info = await page.evaluate(() => ({
  text: (document.body.innerText || "").replace(/\s+/g, " ").slice(0, 5000),
  links: Array.from(document.querySelectorAll("a"))
    .map((a: any) => ({ t: (a.innerText || "").trim().slice(0, 80), h: a.getAttribute("href") || "" }))
    .filter((x: any) => /category|uslugi|projects|kwork\/c/.test(x.h) && x.t)
    .slice(0, 120),
}));
console.log("TEXT", info.text);
for (const l of info.links) console.log("LINK", l.t, "|", l.h);
process.exit(0);
