import { attachToVisible } from "./browser.ts";
import { readFileSync, appendFileSync } from "node:fs";

const file = "C:/Users/Administrator/browser-automation/kwork-edit-payload.json";
const payload = JSON.parse(readFileSync(file, "utf-8"));
const dry = process.env.DRY === "1";
const only = process.env.ID || "";
const limit = Number(process.env.LIMIT || 0);
const start = Number(process.env.START || 0);
const items = (only ? payload.filter((x: any) => x.id === only) : payload.slice(start)).slice(0, limit || undefined);

const ctx = await attachToVisible();
let page = ctx.pages().find((p: any) => /kwork\.ru\/edit\?id=/.test(p.url())) ?? await ctx.newPage();

for (const item of items) {
  await page.goto(`https://kwork.ru/edit?id=${item.id}`, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(3500);

  // Root + rubric + type. All identifiers are ASCII; Russian values arrive as arguments.
  await page.evaluate((it: any) => {
    const root = document.querySelector("select:not([name])") as HTMLSelectElement;
    root.value = it.root;
    root.dispatchEvent(new Event("change", { bubbles: true }));
    const cat = document.querySelector("select[name=category_id]") as HTMLSelectElement;
    cat.value = it.cat;
    cat.dispatchEvent(new Event("change", { bubbles: true }));
  }, item);
  await page.waitForTimeout(1500);
  if (item.type && item.type.v) {
    await page.evaluate((wanted: string) => {
      const radios = Array.from(document.querySelectorAll("input[type=radio][name^=attribute]")) as any[];
      const hit = radios.find((r: any) => r.value === wanted);
      if (hit) { hit.checked = true; hit.dispatchEvent(new Event("change", { bubbles: true })); hit.click(); }
    }, String(item.type.v));
    await page.waitForTimeout(3000);
  }
  // Category-specific required attributes: choose the first visible option in
  // every radio/checkbox group that is still empty (CMS, counters, etc.).
  const filler = await page.evaluate(() => {
    const groups: Record<string, any[]> = {};
    document.querySelectorAll("input[type=radio],input[type=checkbox]").forEach((e: any) => {
      const n = e.name || "";
      if (!n || /translate|bundle|option-active|username|csrf/i.test(n)) return;
      // include hidden attribute options: their chosen dropdown hides them
      (groups[n] ||= []).push(e);
    });
    for (const arr of Object.values(groups)) {
      if (arr.some((e: any) => e.checked)) continue;
      const first = arr[0];
      const label = first.id ? document.querySelector(`label[for="${first.id}"]`) as any : null;
      if (label) {
        label.click();
        first.dispatchEvent(new Event("change", { bubbles: true }));
        first.dispatchEvent(new Event("input", { bubbles: true }));
      }
      else { first.checked = true; first.dispatchEvent(new Event("change", { bubbles: true })); first.click(); }
    }
    return Object.entries(groups).map(([n, arr]: any) => [n, arr.length, arr.filter((e: any) => e.checked).length]);
  });
  await page.waitForTimeout(300);

  const strip = (s: string) => s.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
  const bundleText = await page.evaluate((it: any) => {
    const eds = Array.from(document.querySelectorAll(".js-step-bundle [contenteditable=true]")) as any[];
    const emit = (e: any, v: string) => {
      e.textContent = v;
      for (const t of ["input", "change", "keyup", "blur"]) e.dispatchEvent(new Event(t, { bubbles: true }));
    };
    if (eds[0]) emit(eds[0], "10000 знаков");
    const pkg = ["Базовый вариант: результат по ТЗ, 1 правка.", "Расширенный: больше товаров/страниц, 2 правки.", "Максимальный: полный комплект, 3 правки."];
    for (let i = 0; i < 3; i++) if (eds[1 + i]) emit(eds[1 + i], pkg[i]);
    if (eds[4]) emit(eds[4], "Доп. материал");
    if (eds[5]) emit(eds[5], "Дополнительная единица услуги");
    if (eds[6]) emit(eds[6], "Срочность");
    if (eds[7]) emit(eds[7], "Ускоренное выполнение заказа");
    const setTa = (n: string, v: string) => { const e = document.querySelector(`textarea[name="${n}"],input[name="${n}"]`) as any; if (e) { e.value = v; e.dispatchEvent(new Event("input", { bubbles: true })); e.dispatchEvent(new Event("change", { bubbles: true })); } };
    setTa("volume", "10000 знаков");
    setTa("bundle_standard_description", pkg[0]);
    setTa("bundle_medium_description", pkg[1]);
    setTa("bundle_premium_description", pkg[2]);
    return eds.map((e: any) => (e.textContent || "").slice(0, 40));
  }, { volume: item.volume });
  await page.locator(".js-kwork-title-editor").fill(strip(item.title));
  await page.locator(".trumbowyg-editor").nth(0).fill(strip(item.description));
  await page.locator(".trumbowyg-editor").nth(1).fill(strip(item.instruction));
  await page.evaluate((fields: any) => {
    const set = (name: string, value: string) => {
      const ta = document.querySelector(`textarea[name="${name}"]`) as any;
      if (ta) { ta.value = value; ta.dispatchEvent(new Event("input", { bubbles: true })); ta.dispatchEvent(new Event("change", { bubbles: true })); }
    };
    set("title", fields.title);
    set("description", fields.description);
    set("instruction", fields.instruction);
  }, { title: item.title, description: strip(item.description), instruction: strip(item.instruction) });

  await page.evaluate((it: any) => {
    const set = (sel: string, v: string) => {
      document.querySelectorAll(sel).forEach((e: any) => {
        e.value = v;
        e.dispatchEvent(new Event("change", { bubbles: true }));
        e.dispatchEvent(new Event("input", { bubbles: true }));
      });
    };
    set('select[name="work_time"]', String(it.days));
    set('select[name^="typicalPriceSelect["]', String(it.price));
    set('select[name^="bundle_free_price_value[priceStandard]"]', String(it.price));
    const bump = (sel: string, shift: number) => {
      const s = document.querySelector(sel) as HTMLSelectElement;
      if (!s) return;
      const vals = Array.from(s.options).map((o: any) => String(o.value));
      const i = Math.max(0, vals.indexOf(String(it.price)));
      set(sel, vals[Math.min(i + shift, vals.length - 1)]);
    };
    bump('select[name^="bundle_free_price_value[priceMedium]"]', 2);
    bump('select[name^="bundle_free_price_value[pricePremium]"]', 4);
    set('select[name="min_volume_price"]', String(it.price));
    set('select[name="bundle_standard_duration"]', String(it.days));
    set('select[name="bundle_medium_duration"]', String(it.days));
    set('select[name="bundle_premium_duration"]', String(it.days));
  }, item);
  await page.waitForTimeout(500);

  const readback = await page.evaluate(() => {
    const val = (s: string) => (document.querySelector(s) as any)?.value ?? "";
    const checked = Array.from(document.querySelectorAll("input[type=radio][name^=attribute]:checked")) as any[];
    const btn = document.querySelector(".js-save-kwork") as any;
    return {
      title: val('textarea[name="title"]'),
      descriptionLength: val('textarea[name="description"]').length,
      instructionLength: val('textarea[name="instruction"]').length,
      volume: val('input[name="volume"]'),
      root: (document.querySelector("select:not([name])") as any)?.value ?? "",
      cat: val('select[name="category_id"]'),
      type: checked.map((r: any) => r.value),
      price: val('select[name^="typicalPriceSelect["]'),
      days: val('select[name="work_time"]'),
      saveDisabled: btn ? btn.classList.contains("disabled") : null,
    };
  });

  let result: any = { id: item.id, title: item.title, dry, readback, filler, ok: false };
  if (!dry) {
    try {
      await page.locator(".js-save-kwork").click({ timeout: 10000 });
      await page.waitForTimeout(4000);
      result.afterClick = await page.evaluate(() => ({
        url: location.href,
        errors: Array.from(document.querySelectorAll("[class*=error],[class*=invalid],.kw-toast,[class*=toast]"))
          .filter((e: any) => e.getClientRects().length > 0)
          .map((e: any) => (e.innerText || "").replace(/\s+/g, " ").trim())
          .filter(Boolean).slice(0, 20),
        tail: (document.body.innerText || "").replace(/\s+/g, " ").slice(-900),
      }));
      const needDemo = (result.afterClick.errors || []).some((e: string) => /демо[- ]?отчет|демо[- ]?отчёт/i.test(e));
      if (needDemo) {
        try {
          await page.locator('input[type=file][accept=".pdf"]').setInputFiles("C:/Users/Administrator/browser-automation/demo-report.pdf");
          await page.waitForTimeout(2500);
          await page.locator(".js-save-kwork").click({ timeout: 10000 });
          await page.waitForTimeout(4000);
          result.afterDemo = await page.evaluate(() => ({
            url: location.href,
            errors: Array.from(document.querySelectorAll("[class*=error],[class*=invalid],.kw-toast,[class*=toast]"))
              .filter((e: any) => e.getClientRects().length > 0)
              .map((e: any) => (e.innerText || "").replace(/\s+/g, " ").trim())
              .filter(Boolean).slice(0, 20),
          }));
        } catch (e: any) { result.demoError = String(e).slice(0, 200); }
      }
      const coverErrors = (result.afterDemo?.errors || result.afterClick.errors || []) as string[];
      if (coverErrors.some((e) => /не менее 5 примеров/i.test(e))) {
        try {
          const files = [1,2,3,4,5].map((i) => `C:/Users/Administrator/browser-automation/portfolio-${i}.png`);
          for (const idx of [2, 3]) {
            const inp = page.locator('input[type=file]').nth(idx);
            for (const f of files) {
              await inp.setInputFiles(f);
              await page.waitForTimeout(900);
            }
          }
          await page.waitForTimeout(2000);
          await page.locator(".js-save-kwork").click({ timeout: 10000 });
          await page.waitForTimeout(4000);
        } catch (e: any) { result.portfolioError = String(e).slice(0, 200); }
      }
      if (coverErrors.some((e) => /обложк|изображен|товарн.*знак/i.test(e))) {
        try {
          await page.locator('input[name="first-kwork-photo[]"]').setInputFiles("C:/Users/Administrator/browser-automation/kwork-cover.png");
          await page.waitForTimeout(2500);
          await page.locator(".js-save-kwork").click({ timeout: 10000 });
          await page.waitForTimeout(4000);
          result.afterCover = await page.evaluate(() => ({
            errors: Array.from(document.querySelectorAll("[class*=error],[class*=invalid],.kw-toast,[class*=toast]"))
              .filter((e: any) => e.getClientRects().length > 0)
              .map((e: any) => (e.innerText || "").replace(/\s+/g, " ").trim())
              .filter(Boolean).slice(0, 20),
          }));
        } catch (e: any) { result.coverError = String(e).slice(0, 200); }
      }
      await page.goto(`https://kwork.ru/edit?id=${item.id}`, { waitUntil: "domcontentloaded" });
      await page.waitForTimeout(3500);
      const after = await page.evaluate(() => ({
        title: (document.querySelector('textarea[name="title"]') as any)?.value ?? "",
        cat: (document.querySelector('select[name="category_id"]') as any)?.value ?? "",
        descriptionLength: ((document.querySelector('textarea[name="description"]') as any)?.value ?? "").length,
      }));
      result.after = after;
      result.ok = after.title === item.title && after.cat === String(item.cat);
    } catch (e: any) {
      result.error = String(e).slice(0, 300);
    }
  }
  appendFileSync("C:/Users/Administrator/browser-automation/kwork-edit-results.jsonl", JSON.stringify(result) + "\n", "utf-8");
  console.log(result.ok || dry ? "OK" : "FAIL", item.id, result.title.slice(0, 50), JSON.stringify(result.readback), result.error || "");
}
process.exit(0);
