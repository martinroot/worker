/**
 * Держит окно Chrome открытым — замена serve.ts для фонового запуска.
 *
 * serve.ts ждёт Enter на stdin, а у фонового процесса stdin нет: он мгновенно
 * получает конец потока, закрывает браузер и уносит с собой сессию. Здесь
 * окно просто живёт, пока процесс не убьют.
 *
 * Отдельно — про память. Chrome на сервере ведёт себя как хозяин: каждая
 * вкладка это отдельный процесс на полторы-две сотни мегабайт, плюс кеш,
 * плюс GPU-слой, которого на сервере всё равно нет. За ночь он вырастал
 * настолько, что система убивала наши скрипты по очереди. Поэтому запускаем
 * его с потолками: меньше процессов рендеринга, меньше кеша, никакой графики.
 *
 * Потолки пересчитаны под 8 ГБ (было 4 ГБ, и тогда 320 МБ на вкладку были
 * вынуждены). Теперь запас есть, но и растить Chrome без нужды незачем:
 * рендереров 3, кеш 100 МБ, heap вкладки 512 МБ. Мусорные виджеты
 * (Stripe, аналитика) глушит browser.ts — они стоили больше всех.
 *
 *   bun hold.ts
 */
import { getVisibleContext } from "./browser";

const ctx = await getVisibleContext({
  args: [
    "--start-maximized",
    "--remote-debugging-port=9222",     // к этому окну подключаются остальные скрипты
    "--hide-crash-restore-bubble",
    "--no-default-browser-check",
    "--disable-blink-features=AutomationControlled",
    // потолки памяти: на сервере нет ни графики, ни нужды в десяти вкладках
    "--renderer-process-limit=3",
    "--disk-cache-size=104857600",       // 100 МБ: на 4 ГБ было 50, на 8 ГБ этого хватает
    "--media-cache-size=10485760",
    "--disable-gpu",
    "--disable-software-rasterizer",
    "--disable-extensions",
    "--js-flags=--max-old-space-size=512",
  ],
  ignoreDefaultArgs: ["--enable-automation"],
});

const page = ctx.pages()[0] ?? (await ctx.newPage());
await page.goto("https://client.work-zilla.com/freelancer/current-orders").catch(() => {});
console.log(`окно открыто, порт 9222 слушает, вкладок ${ctx.pages().length}`);
await new Promise(() => {});
