import { attachToVisible } from "./browser.ts";
import { writeFileSync } from "node:fs";

const specs = [
  ["SEO аудит сайта: технический отчёт и план работ", "17", "44", "SEO аудит"],
  ["Внутренняя оптимизация: мета, заголовки, структура", "17", "43", "Полная оптимизация"],
  ["Семантическое ядро: сбор и кластеризация запросов", "17", "71", "С нуля"],
  ["Настройка Метрики и счётчиков, отчёты", "17", "56", "Метрики и счетчики"],
  ["Лендинг под ключ: адаптив, форма, аналитика", "11", "37", "Новый сайт"],
  ["Верстка по макету: HTML/CSS, адаптив", "11", "79", "Верстка по макету"],
  ["Доработка сайта: блок, форма, интеграция API", "11", "38", "Доработка сайта"],
  ["Исправление ошибок на сайте: баги, консоль, CRM", "11", "38", "Исправление ошибок"],
  ["Парсер открытых данных в таблицу (без персональных)", "11", "41", "Парсеры"],
  ["Telegram-бот: меню, кнопки, рассылка", "11", "41", "Чат-боты"],
  ["ИИ-агент для автоматизации бизнес-процессов", "11", "41", "ИИ-агенты"],
  ["Скрипт автоматизации: API, таблицы, мессенджеры", "11", "41", "Скрипты"],
  ["ИИ-видео по ТЗ: Seedance, Kling, Veo", "7", "300", ""],
  ["Ролики для соцсетей: Reels и Shorts, монтаж", "7", "76", "Ролики для соцсетей"],
  ["Проморолик товара: сценарий и видео", "7", "76", "Проморолик"],
  ["Озвучка текста: голоса Eleven Labs", "7", "20", "Озвучка и дикторы"],
  ["Посты для соцсетей: контент-план и тексты", "45", "46", ""],
  ["Музыка для ролика: Suno и Mureka", "7", "23", "Написание музыки"],
  ["SEO-тексты и статьи: GPT и Claude", "5", "303", "ИИ-генерация статей"],
  ["Нейрофотосессия и ИИ-иллюстрации для продукта", "15", "306", "Нейрофотосессия"],
];

const ctx = await attachToVisible();
const page = ctx.pages().find((p: any) => p.url().includes("/edit?id=")) ?? await ctx.newPage();
const result: any[] = [];

for (const [title, root, cat, wantedType] of specs) {
  const options = await page.evaluate(({ root, cat }: any) => {
    const r = document.querySelector("select:not([name])") as HTMLSelectElement;
    r.value = root;
    r.dispatchEvent(new Event("change", { bubbles: true }));
    const s = document.querySelector("select[name=category_id]") as HTMLSelectElement;
    s.value = cat;
    s.dispatchEvent(new Event("change", { bubbles: true }));
    return Array.from(document.querySelectorAll("input[type=radio][name^=attribute]")).map((e: any) => ({
      v: e.value,
      t: (e.parentElement?.innerText || "").replace(/\s+/g, " ").trim(),
    }));
  }, { root, cat });
  await page.waitForTimeout(1500);
  const opts = await page.evaluate(() => Array.from(document.querySelectorAll("input[type=radio][name^=attribute]")).map((e: any) => ({
    v: e.value,
    t: (e.parentElement?.innerText || "").replace(/\s+/g, " ").trim(),
  })));
  let chosen = opts.find((o: any) => wantedType && o.t.includes(wantedType)) ?? opts[0] ?? null;
  result.push({ title, root, cat, wantedType, type: chosen, available: opts });
  console.log(title, "|", chosen?.t ?? "NO_TYPE", "|", opts.length);
}

writeFileSync("C:/Users/Administrator/browser-automation/kwork-edit-plan.json", JSON.stringify(result, null, 2), "utf-8");
console.log("SAVED_PLAN", result.length);
process.exit(0);
