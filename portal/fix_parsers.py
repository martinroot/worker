# -*- coding: utf-8 -*-
"""Фикс парсеров WZ/FL: чистый title из DOM-узла заголовка, полное описание
(лист-карточки держат полный текст; срез расширен), цена из блока."""
from pathlib import Path

# --- WZ ---
p = Path(r"C:\Users\Administrator\browser-automation\wz-demand.ts")
s = p.read_text(encoding="utf-8")
old = '''    const текст = (c.innerText || "").replace(/\\s+/g, " ").trim();
    if (!текст) continue;
    // цена Workzilla пишется числом в конце карточки (без символа валюты)
    // цена стоит сразу после длительности "1д 0ч" в шапке карточки
    const вцена = текст.match(/\\d+\\s*[днч]\\s*\\d*\\s*ч\\s+(\\d[\\d\\s]{0,9})(?=\\s|$)/i);
    const числа = текст.match(/\\d[\\d\\s]{2,12}(?=\\s|$)/g);
    const цена = вцена ? вцена[1] : (числа ? числа[числа.length - 1] : null);
    const отклики = (текст.match(/(\\d+)\\s*(отклик|ответ|заявк|предлож)/i) || [])[1];
    const a = c.querySelector("a[href]");
    out.push({
      id: c.dataset.orderId,
      title: текст.slice(0, 140),
      description: текст.slice(0, 1200),
      price: цена ? Number(цена.replace(/\\s/g, "")) : null,
      replies: отклики ? Number(отклики) : null,
      url: a ? (a as HTMLAnchorElement).href : "",
    });'''
assert s.count(old) == 1, "wz anchor"
new = '''    const заг_эл = c.querySelector(".text-wrapper");
    const заголовок = ((заг_эл?.innerText) || (c.innerText || "").split("\\n")[0] || "")
      .replace(/\\s+/g, " ").trim();
    if (!заголовок) continue;
    const цена_эл = c.querySelector(".param-title");
    let цена = null;
    if (цена_эл && /^\\d[\\d\\s]*$/.test((цена_эл.innerText || "").trim())) {
      цена = (цена_эл.innerText || "").trim();
    } else {
      const текст = (c.innerText || "").replace(/\\s+/g, " ").trim();
      const вцена = текст.match(/\\d+\\s*[днч]\\s*\\d*\\s*ч\\s+(\\d[\\d\\s]{0,9})(?=\\s|$)/i);
      if (вцена) цена = вцена[1];
    }
    const отклики = ((c.innerText || "").match(/(\\d+)\\s*(отклик|ответ|заявк|предлож)/i) || [])[1];
    // полное ТЗ: все текстовые узлы карточки, кроме шапки (заголовок/время/цена)
    const куски: string[] = [];
    for (const э of c.querySelectorAll<HTMLElement>("*")) {
      if (э === заг_эл || э.contains(заг_эл) || э.querySelector(".time-title,.param-title,.text-wrapper")) continue;
      if (э.className && String(э.className).match(/time-title|param-title/)) continue;
      if (э.children.length === 0) {
        const t = (э.innerText || "").trim();
        if (t && !t.match(/^\\d+[дн]\\s*\\d+[чм]$/) && t !== (цена_эл?.innerText || "").trim()) куски.push(t);
      }
    }
    const полное = куски.join("\\n").replace(/\\n{3,}/g, "\\n\\n").trim();
    const a = c.querySelector("a[href]");
    out.push({
      id: c.dataset.orderId,
      title: заголовок.slice(0, 200),
      description: (полное || заголовок).slice(0, 6000),
      price: цена ? Number(цена.replace(/\\s/g, "")) : null,
      replies: отклики ? Number(отклики) : null,
      url: a ? (a as HTMLAnchorElement).href : "",
    });'''
s = s.replace(old, new)
p.write_text(s, encoding="utf-8")
print("wz fixed")

# --- FL ---
p = Path(r"C:\Users\Administrator\browser-automation\fl-demand.ts")
s = p.read_text(encoding="utf-8")
old = '''    const текст = (c.innerText || "").replace(/\\s+/g, " ").trim();
    if (!текст) continue;'''
assert s.count(old) == 1, "fl anchor1"
new = '''    const заг_эл = c.querySelector("a.pt-1, .b-post__titlelink, a[href*='/projects/']");
    const заголовок = ((заг_эл?.innerText) || (c.innerText || "").split("\\n")[0] || "")
      .replace(/\\s+/g, " ").trim();
    const текст = (c.innerText || "").replace(/\\s+/g, " ").trim();
    if (!текст) continue;'''
s = s.replace(old, new)
old2 = "      title: текст.slice(0, 160),"
assert s.count(old2) == 1, "fl anchor2"
s = s.replace(old2, "      title: (заголовок || текст.slice(0, 160)).slice(0, 200),")
p.write_text(s, encoding="utf-8")
print("fl fixed")
