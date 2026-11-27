import { attachToVisible } from "./browser.ts";
const ctx = await attachToVisible();
let page = ctx.pages().find((p: any) => p.url().includes("kwork.ru/manage_kworks"));
if (!page) page = await ctx.newPage();
await page.goto("https://kwork.ru/manage_kworks", { waitUntil: "domcontentloaded" });
await page.waitForTimeout(5000);
console.log("URL", page.url(), "TITLE", await page.title());
const info = await page.evaluate(() => ({
  text: (document.body.innerText || "").replace(/\s+/g, " ").slice(0, 2500),
  links: Array.from(document.querySelectorAll("a")).map((a: any) => ({ t: (a.innerText || "").trim().slice(0, 70), h: a.getAttribute("href") || "" })).filter((x: any) => x.t || /edit|kwork/.test(x.h)).slice(0, 100),
}));
console.log("TEXT", info.text);
for (const l of info.links) console.log("LINK", l.t, "|", l.h);
process.exit(0);
