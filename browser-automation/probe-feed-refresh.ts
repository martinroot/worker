import { attachToVisible } from "./browser.ts";
const ctx = await attachToVisible();
const page = ctx.pages().find(p => p.url().includes("client.work-zilla.com/freelancer")) ?? ctx.pages()[0];
if (!page) { console.log(JSON.stringify({ok:false,error:"no page"})); process.exit(0); }
const respP = page.waitForResponse(r => r.url().includes("/list/open"), { timeout: 45000 });
await page.evaluate(() => {
  const a = [...document.querySelectorAll("a")].find(x => (x.textContent || "").trim() === "Новые");
  if (a) a.dispatchEvent(new MouseEvent("click", { bubbles: true }));
});
const resp = await respP;
const body = await resp.text();
let ids = [];
try {
  const d = JSON.parse(body);
  const keys = Object.keys(d);
  const dicts = [];
  const walk = (o, dep) => { if (!o || typeof o !== "object" || dep > 5) return;
    if (Array.isArray(o)) { o.forEach(x => walk(x, dep+1)); return; }
    if ("id" in o && ("subject" in o || "title" in o)) dicts.push(o);
    Object.values(o).forEach(x => walk(x, dep+1)); };
  walk(d, 0);
  ids = dicts.map(x => x.id).filter(Boolean);
  console.log(JSON.stringify({keys, cards:dicts.length, first:ids.slice(0,5)}));
} catch (e) {}
console.log(JSON.stringify({ok:true, url:page.url(), status:resp.status(), bytes:body.length, ids:ids.length, first:ids.slice(0,5)}));
process.exit(0);
