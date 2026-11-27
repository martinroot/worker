import { attachToVisible } from "./browser.ts";

const ctx = await attachToVisible();
let page = ctx.pages().find((p: any) => p.url().includes("kwork.ru/manage_kworks/edit"));
if (!page) page = await ctx.newPage();
await page.goto("https://kwork.ru/edit?id=50990332", { waitUntil: "domcontentloaded" });
await page.waitForTimeout(5000);
console.log("URL", page.url());
console.log("TITLE", await page.title());
const info = await page.evaluate(() => {
  const out: any = { inputs: [], textareas: [], selects: [], buttons: [], editors: [], text: "" };
  document.querySelectorAll("input").forEach((e: any) => {
    out.inputs.push({ n: e.name || "", id: e.id || "", t: e.type || "", ph: e.placeholder || "", v: (e.value || "").slice(0, 120), cls: (e.className || "").slice(0, 80) });
  });
  document.querySelectorAll("textarea").forEach((e: any) => {
    out.textareas.push({ n: e.name || "", id: e.id || "", ph: e.placeholder || "", v: (e.value || "").slice(0, 160), cls: (e.className || "").slice(0, 80) });
  });
  document.querySelectorAll("select").forEach((e: any) => {
    out.selects.push({ n: e.name || "", id: e.id || "", v: e.value || "", opts: Array.from(e.options || []).map((o: any) => (o.text || "").trim()).slice(0, 30) });
  });
  document.querySelectorAll("button, a.kw-button, .kw-button").forEach((e: any) => {
    const t = (e.innerText || e.textContent || "").trim();
    if (t) out.buttons.push({ t: t.slice(0, 80), cls: (e.className || "").slice(0, 80) });
  });
  document.querySelectorAll(".trumbowyg-editor, [contenteditable=true], .vs__dropdown-toggle").forEach((e: any) => {
    out.editors.push({ tag: e.tagName, cls: (e.className || "").slice(0, 100), txt: (e.innerText || "").slice(0, 120) });
  });
  out.text = (document.body.innerText || "").replace(/\s+/g, " ").slice(0, 4500);
  return out;
});
console.log("TEXT", info.text);
console.log("INPUTS", JSON.stringify(info.inputs.slice(0, 60), null, 1));
console.log("TEXTAREAS", JSON.stringify(info.textareas, null, 1));
console.log("SELECTS", JSON.stringify(info.selects, null, 1));
console.log("EDITORS", JSON.stringify(info.editors, null, 1));
console.log("BUTTONS", JSON.stringify(info.buttons.slice(0, 50), null, 1));
process.exit(0);
