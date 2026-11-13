// Разведка: лента заданий на /freelancer — карточки, поиск, пагинация.
import { attachToVisible, shutdown } from "./browser";
const ctx = await attachToVisible();
const page = await ctx.newPage();
await page.goto("https://client.work-zilla.com/freelancer", { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForTimeout(8000);
const d = await page.evaluate(() => ({
  url: location.href,
  карточки: [...document.querySelectorAll("[data-order-id]")].length,
  текст: document.body.innerText.replace(/\s+/g, " ").slice(0, 900),
  поиск: [...document.querySelectorAll("input")].slice(0, 8)
    .map(i => ({ name: i.name, placeholder: i.placeholder, cls: String(i.className).slice(0, 60) }))
    .filter(x => x.placeholder || /search|фильт|найд/i.test(x.name)),
}));
console.log(JSON.stringify(d, null, 1));
await page.close();
await shutdown();
