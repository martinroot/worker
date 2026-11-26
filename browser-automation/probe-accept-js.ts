import { attachToVisible } from "./browser.ts";
const ctx = await attachToVisible();
let page = ctx.pages().find(p => p.url().includes("client.work-zilla.com/freelancer/"));
if (!page) { page = await ctx.newPage(); await page.goto("https://client.work-zilla.com/freelancer", { waitUntil: "domcontentloaded" }); }
await page.waitForTimeout(3000);
const hits = await page.evaluate(async () => {
  const urls = performance.getEntriesByType("resource").map(x => x.name)
    .filter(u => u.includes(".js") || u.includes("chunk"));
  const out: string[] = [];
  for (const u of [...new Set(urls)].slice(0, 60)) {
    try {
      const t = await (await fetch(u, { credentials: "include" })).text();
      const re = /\/api\/order\/[a-z0-9\/_]*accept[a-z0-9\/_]*/gi;
      for (const m of t.match(re) || []) out.push(u.split("/").pop() + " :: " + m);
    } catch {}
  }
  return [...new Set(out)];
});
console.log(JSON.stringify({scripts: hits.length, hits: hits.slice(0, 20)}, null, 1));
process.exit(0);
