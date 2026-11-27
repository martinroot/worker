import { attachToVisible } from "./browser.ts";
const ctx = await attachToVisible();
const page = ctx.pages().find((p: any) => p.url().includes("/edit?id=")) ?? await ctx.newPage();
const roots = await page.evaluate(() => {
  const s = document.querySelector("select:not([name])") as HTMLSelectElement;
  return Array.from(s.options).map((o: any) => [o.value, (o.text || "").trim()]);
});
console.log("ROOTS", JSON.stringify(roots));
for (const [id, name] of roots) {
  const r = await page.evaluate((rootId: string) => {
    const s = document.querySelector("select:not([name])") as HTMLSelectElement;
    s.value = rootId;
    s.dispatchEvent(new Event("change", { bubbles: true }));
    const sub = document.querySelector("select[name=category_id]") as HTMLSelectElement;
    return Array.from(sub.options).map((o: any) => [o.value, (o.text || "").trim()]);
  }, String(id));
  await page.waitForTimeout(600);
  console.log("ROOT", id, name, JSON.stringify(r));
}
process.exit(0);
