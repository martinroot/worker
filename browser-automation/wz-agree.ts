// Click Workzilla's "Согласиться" button on an order page. No reply text.
import { attachToVisible } from "./browser.ts";

const raw = String(process.argv[2] || "").trim();
const match = raw.match(/(?:WZ-)?(\d+)/i);
if (!match) {
  console.log(JSON.stringify({ ok: false, error: "invalid_order_id" }));
  process.exit(0);
}
const id = match[1];
const url = `https://client.work-zilla.com/freelancer/${id}`;

const client = await attachToVisible();
let page = client.pages().find((p: any) => p.url().includes(`/freelancer/${id}`));
if (!page) {
  page = await client.newPage();
  await page.goto(url, { waitUntil: "domcontentloaded", timeout: 60_000 });
  await page.waitForTimeout(3000);
}

let accept: number | null = null;
const listener = async (response: any) => {
  if (!/\/api\/order\/v5\/freelancer\/accept/.test(response.url())) return;
  try {
    const body = await response.json();
    accept = typeof body?.result === "number" ? body.result : null;
  } catch {
    accept = null;
  }
};
page.on("response", listener);

let clicked = false;
let error = "";
try {
  const message = page.locator("textarea.resizable-textarea.with-textarea-button").first();
  if ((await message.count()) > 0) {
    await message.fill("Здравствуйте! Готов взять задачу.");
  }
  const button = page.locator("a.wz-button.order-button", { hasText: /^Согласиться$/ }).first();
  if ((await button.count()) > 0) {
    await button.click({ timeout: 15_000 });
    clicked = true;
    await page.waitForTimeout(4000);
  } else {
    error = "button_not_found";
  }
} catch (e) {
  error = String(e).slice(0, 180);
} finally {
  page.off("response", listener);
}

let bodyText = "";
try {
  bodyText = await page.locator("body").innerText();
} catch {}
const unavailable = /Задание больше недоступно/.test(bodyText);
if (unavailable) {
  error = "order_unavailable";
}
const verified = accept === 0 || (clicked && !/Согласиться на задание/.test(bodyText));
console.log(JSON.stringify({
  ok: clicked && (accept === null || accept === 0) && !unavailable,
  id,
  clicked,
  accept,
  verified,
  error,
  url: page.url(),
}));
process.exit(0);
