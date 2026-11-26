// Коннектор Workzilla: постоянная вкладка биржи, переключение + чтение DOM.
// AJAX-native: клик по «Новые» (клиентский роутер); полный reload не чаще 10 мин.
//   bun wz-demand.ts [лимит=50]
// Вывод: JSON {собрано, заказы:[{id,title,price,replies,url,attach:[{name,path,url}]}]}
import { existsSync, readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { attachToVisible, shutdown } from "./browser";
import { maybeActivate } from "./tab-activate.ts";

const ЛИМИТ = Number(process.argv[2] || 50);
const STAMP = "C:/Users/Administrator/browser-automation/out/.wz_last_reload";
const КАШ = "C:/Users/Administrator/browser-automation/out/.wz_enriched";
const ФАЙЛЫ = "C:/sites/joblock/files";
const RELOAD_MS = 10 * 60 * 1000;

// кэш обогащения: детали заказа и вложения — 1 раз на заказ, не каждый тик
const обогащено: Set<string> = existsSync(КАШ)
  ? new Set(readFileSync(КАШ, "utf8").split("\n").filter(Boolean))
  : new Set();
const запомнить = (id: string) => { обогащено.add(id); writeFileSync(КАШ, [...обогащено].join("\n")); };

const ctx = await attachToVisible();
// постоянная вкладка биржи: находим по домену, не сбрасываем, показываем оператору
let page = ctx.pages().find(pg => pg.url().includes("client.work-zilla.com"));
if (!page) {
  page = await ctx.newPage();
  await page.goto("https://client.work-zilla.com/freelancer", { waitUntil: "domcontentloaded", timeout: 45000 });
}
await maybeActivate(page);

// жёсткий reload не чаще 10 минут (страховка, если AJAX не отдал новое)
const давно = !existsSync(STAMP) || (Date.now() - Number(readFileSync(STAMP, "utf8")) > RELOAD_MS);
if (давно) {
  try {
    await page.reload({ waitUntil: "domcontentloaded", timeout: 60000 });
  } catch { /* тихо: читаем то, что отдала вкладка */ }
  writeFileSync(STAMP, String(Date.now()));
}
await page.waitForTimeout(3000);

const данные = await page.evaluate((лимит: number) => {
  const карточки = [...document.querySelectorAll<HTMLElement>("[data-order-id]")];
  const out: any[] = [];
  for (const c of карточки) {
    if (out.length >= лимит) break;
    const заг_эл = c.querySelector(".text-wrapper");
    const заголовок = ((заг_эл?.innerText) || (c.innerText || "").split("\n")[0] || "")
      .replace(/\s+/g, " ").trim();
    if (!заголовок) continue;
    const цена_эл = c.querySelector(".param-title");
    let цена = null;
    if (цена_эл && /^\d[\d\s]*$/.test((цена_эл.innerText || "").trim())) {
      цена = (цена_эл.innerText || "").trim();
    } else {
      const текст = (c.innerText || "").replace(/\s+/g, " ").trim();
      const вцена = текст.match(/\d+\s*[днч]\s*\d*\s*ч\s+(\d[\d\s]{0,9})(?=\s|$)/i);
      if (вцена) цена = вцена[1];
    }
    const отклики = ((c.innerText || "").match(/(\d+)\s*(отклик|ответ|заявк|предлож)/i) || [])[1];
    // полное ТЗ: все текстовые узлы карточки, кроме шапки (заголовок/время/цена)
    const куски: string[] = [];
    for (const э of c.querySelectorAll<HTMLElement>("*")) {
      if (э === заг_эл || э.contains(заг_эл) || э.querySelector(".time-title,.param-title,.text-wrapper")) continue;
      if (э.className && String(э.className).match(/time-title|param-title/)) continue;
      if (э.children.length === 0) {
        const t = (э.innerText || "").trim();
        if (t && !t.match(/^\d+[дн]\s*\d+[чм]$/) && t !== (цена_эл?.innerText || "").trim()) куски.push(t);
      }
    }
    const полное = куски.join("\n").replace(/\n{3,}/g, "\n\n").trim();
    const a = c.querySelector("a[href]");
    out.push({
      id: c.dataset.orderId,
      title: заголовок.slice(0, 200),
      description: (полное || заголовок).slice(0, 6000),
      price: цена ? Number(цена.replace(/\s/g, "")) : null,
      replies: отклики ? Number(отклики) : null,
      url: a ? (a as HTMLAnchorElement).href : "",
      attach: [],
    });
  }
  return out;
}, ЛИМИТ);

// Детали: вкладка открывается ОДИН раз на заказ (кэш .wz_enriched).
// Берём полное ТЗ (.description-content) и вложения (ссылки на файлы).
// Для карточек, уже обогащённых в прошлых тиках, вкладка деталей не нужна.
// Создаём ровно одну временную вкладку только когда действительно есть новые ID.
const ждутДеталей = данные.filter(з => !обогащено.has(String(з.id)));
if (ждутДеталей.length) {
  const дед = await ctx.newPage();
  try {
    for (const з of ждутДеталей) {
    try {
      await дед.goto(String(з.url), { waitUntil: "domcontentloaded", timeout: 45000 });
      await дед.waitForSelector(".description-content", { timeout: 12000 }).catch(() => {});
      const полн = await дед.evaluate(() => {
        const с = document.querySelector(".description-content") as HTMLElement | null;
        const полное = (с?.innerText || "").replace(/\s+/g, " ").trim().slice(0, 6000);
        // вложения: внутри контейнера описания и его прямых соседей
        const зона = с?.parentElement || document.body;
        const прикр: { url: string; name: string }[] = [];
        for (const a of [...зона.querySelectorAll("a[href]")]) {
          const h = (a as HTMLAnchorElement).href;
          const имя = (a.innerText || "").trim().slice(0, 120);
          if (h.includes("/away?url=") || /\/(file|files|attachment|download)[\/?]/i.test(h)) {
            прикр.push({ url: h, name: имя || "файл" });
          }
        }
        return { полное, прикр };
      });
      if (полн.полное && полн.полное.length > String(з.description || "").length) {
        з.description = полн.полное;
      }
      // скачиваем вложения (каждый ≤ 12 МБ) в C:/sites/joblock/files/WZ-<id>/
      for (const пр of полн.прикр.slice(0, 8)) {
        try {
          const б64 = await дед.evaluate(async (ссылка: string) => {
            const файл = async (r: Response) => {
              const тип = r.headers.get("content-type") || "";
              const распол = r.headers.get("content-disposition") || "";
              // файл = content-disposition: attachment ИЛИ не-html/css тип
              const это_файл = /attachment/i.test(распол) ||
                (тип && !/^text\/(html|css|plain)|^image\/svg|^font/i.test(тип));
              if (!это_файл) return null;
              const б = new Uint8Array(await r.arrayBuffer());
              if (б.length === 0 || б.length > 12 * 1024 * 1024) return null;
              let строка = "";
              const чанки = 0x8000;
              for (let i = 0; i < б.length; i += чанки)
                строка += String.fromCharCode(...б.subarray(i, i + чанки));
              return { б64: btoa(строка), тип, размер: б.length };
            };
            const r1 = await fetch(ссылка, { credentials: "include" });
            const т1 = r1.headers.get("content-type") || "";
            if (/^text\/html/i.test(т1)) {
              // away-редирект: вытащить цель из HTML
              const т = await r1.text();
              const м = т.match(/location\.replace\("([^"]+)"\)/) ||
                т.match(/http-equiv="refresh"[^>]*url=([^">]+)/i) ||
                т.match(/window\.location\s*=\s*"([^"]+)"/);
              if (!м) return null;
              const цель = м[1].replace(/&amp;/g, "&");
              const r2 = await fetch(цель, { credentials: "include" });
              return файл(r2);
            }
            return файл(r1);
          }, пр.url);
          if (б64 && б64.б64) {
            const пап = `${ФАЙЛЫ}/WZ-${з.id}`;
            mkdirSync(пап, { recursive: true });
            let имя = пр.name || "файл";
            const расш = (б64.тип.split("/")[1] || "bin").replace(/[^a-z0-9]/gi, "").slice(0, 5);
            if (!/\.[a-z0-9]{2,5}$/i.test(имя)) имя += "." + (расш || "bin");
            const путь = `${пап}/${имя.replace(/[\\/:*?"<>|]/g, "_")}`;
            writeFileSync(путь, Buffer.from(б64.б64, "base64"));
            з.attach.push({ name: имя, path: путь, url: пр.url, mime_type: б64.тип, size: б64.размер });
          } else {
            з.attach.push({ name: пр.name, path: "", url: пр.url });
          }
        } catch { з.attach.push({ name: пр.name, path: "", url: пр.url }); }
      }
    } catch { /* заказ закрылся — оставляем карточечный текст */ }
    запомнить(String(з.id));   // деталь посещена: больше не ходим
  }
} finally {
  await дед.close().catch(() => {});
}
}

console.log(JSON.stringify({ собрано: данные.length, заказы: данные }, null, 1));
// вкладка биржи остаётся как есть — AJAX-состояние сохраняется
await shutdown();
