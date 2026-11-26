import { attachToVisible } from "./browser.ts";
import { hasWorkzillaOwnResponseMarker, isTargetWorkzillaPage } from "./workzilla-response.ts";
const id = "22573265";
const ctx = await attachToVisible();
let page = ctx.pages().find(p => isTargetWorkzillaPage(p.url(), id));
if (!page) {
  page = await ctx.newPage();
  await page.goto(`https://client.work-zilla.com/freelancer/${id}?from=detail`, { waitUntil: "domcontentloaded", timeout: 60000 });
}
await page.waitForTimeout(6000);
const body = await page.locator("body").innerText().catch(() => "");
const desc = await page.locator(".description-content").first().innerText().catch(() => "");
const agree = await page.locator("a.wz-button.order-button", { hasText: /^Согласиться$/ }).count().catch(() => 0);
console.log(JSON.stringify({
  url: page.url(),
  target: isTargetWorkzillaPage(page.url(), id),
  own_response_marker: hasWorkzillaOwnResponseMarker(body, desc),
  agree_buttons: agree,
  body_len: body.length,
  head: body.replace(/\s+/g, " ").slice(0, 500),
}, null, 1));
process.exit(0);
