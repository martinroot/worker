/** Read-only authenticated Profi.ru order-feed reader for the visible Chrome tab. */

export type ProfiTag = { label: string; text: string };
export type ProfiRawCard = {
  id?: string;
  title?: string;
  description?: string;
  budgetText?: string;
  posted?: string;
  customerActivity?: string;
  tags?: ProfiTag[];
};

const BASE_URL = "https://profi.ru";
const FEED_PATH = "/backoffice/n.php";

function clean(value: unknown): string {
  return String(value ?? "").replace(/[\u00a0\u202f]/g, " ").replace(/\r/g, "\n")
    .split("\n").map(line => line.replace(/[ \t]+/g, " ").trim())
    .filter(Boolean).join("\n").trim();
}

/** Parse only explicit ruble values from the budget field, never the brief text. */
export function parseBudget(value: unknown): number | null {
  const text = clean(value);
  const match = text.match(/(\d[\d \u00a0\u202f]*(?:[.,]\d+)?)\s*(?:(?:до|[-–—])\s*\d[\d \u00a0\u202f]*(?:[.,]\d+)?\s*)?(?:₽|руб(?:\.|лей|ля)?)/i);
  if (!match) return null;
  const number = Number(match[1].replace(/[ \u00a0\u202f]/g, "").replace(",", "."));
  return Number.isFinite(number) ? number : null;
}

export function extractBudgetLabel(value: unknown): string {
  const text = clean(value).replace(/\s+/g, " ");
  const match = text.match(/(?:(?:от|до)\s*)?\d[\d \u00a0\u202f]*(?:[.,]\d+)?(?:\s*(?:до|[-–—])\s*\d[\d \u00a0\u202f]*(?:[.,]\d+)?\s*)?(?:₽|руб(?:\.|лей|ля)?)/i);
  return match ? match[0].replace(/\s+/g, " ").trim() : "";
}

export function parsePosted(value: unknown): string {
  const lines = clean(value).split("\n");
  return lines.find(line => /минут|час|дн|вчера|сегодня|назад/i.test(line)) || "";
}

export function parseCustomerActivity(value: unknown): string {
  const lines = clean(value).split("\n").map(line => line.toLowerCase());
  if (lines.some(line => /^клиент изучает цены$/.test(line))) return "reviewing_prices";
  return "";
}

/** Convert one visible order card to the JobLock ingest contract. */
export function normalizeProfiCard(raw: ProfiRawCard): Record<string, unknown> | null {
  const id = clean(raw.id);
  if (!/^\d+$/.test(id)) return null;
  const title = clean(raw.title) || `Заказ Profi.ru ${id}`;
  const brief = clean(raw.description);
  const requirements = [...new Set((raw.tags || []).map(tag => clean(tag.text || tag.label)).filter(Boolean))];
  const description = [brief, requirements.length ? `Условия и параметры:\n${requirements.join("\n")}` : ""]
    .filter(Boolean).join("\n\n").slice(0, 6000);
  const budgetText = extractBudgetLabel(raw.budgetText).slice(0, 160);
  const customerActivity = parseCustomerActivity(raw.customerActivity);
  return {
    source: "profi_ru",
    source_status: "open",
    external_id: `PR-${id}`,
    title: title.slice(0, 500),
    description,
    price: parseBudget(budgetText),
    currency: "RUB",
    url: `${BASE_URL}${FEED_PATH}?o=${encodeURIComponent(id)}`,
    budget_text: budgetText,
    posted: parsePosted(raw.posted).slice(0, 120),
    ...(customerActivity ? { customer_activity: customerActivity } : {}),
    tags: requirements,
    requirements,
    attachments: [],
  };
}

const DOM_SNAPSHOT_EXPRESSION = `(() => {
  const targetUrl = new URL(location.href);
  if (targetUrl.pathname !== ${JSON.stringify(FEED_PATH)} || targetUrl.searchParams.has("o")) {
    return { ok: false, error: "profi tab is not on the order feed route", count: 0, orders: [] };
  }
  const anchors = Array.from(document.querySelectorAll("a[data-testid]"))
    .filter(a => (a.getAttribute("data-testid") || "").endsWith("_order-snippet"));
  const orders = anchors.map(a => {
    const testId = a.getAttribute("data-testid") || "";
    const id = (a.id || testId.slice(0, testId.indexOf("_"))).trim();
    const titleNode = a.querySelector("h3");
    const descriptionNode = a.querySelector("p");
    const metaNode = a.children[1] || null;
    const footerNode = a.children[3] || null;
    const budgetLeaves = metaNode ? Array.from(metaNode.querySelectorAll("*"))
      .filter(e => e.children.length === 0 && /₽|руб/i.test(e.textContent || "")) : [];
    const budgetText = budgetLeaves.map(e => e.textContent || "").join(" ").trim();
    const footerText = (footerNode?.innerText || "").trim();
    const footerLines = footerText.split(String.fromCharCode(10)).map(line => line.trim()).filter(Boolean);
    const posted = footerLines.find(line => /минут|час|дн|вчера|сегодня|назад/i.test(line)) || "";
    const customerActivity = footerLines.find(line => /^клиент изучает цены$/i.test(line)) || "";
    const tags = Array.from(a.querySelectorAll("li[aria-label]"))
      .map(li => ({ label: li.getAttribute("aria-label") || "", text: (li.innerText || "").trim() }))
      .filter(tag => tag.label || tag.text);
    const rawHref = new URL(a.href, location.href);
    return {
      id, title: (titleNode?.innerText || "").trim(),
      description: (descriptionNode?.innerText || "").trim(), budgetText,
      posted: footerText, customerActivity, tags,
      hrefIdMatches: rawHref.searchParams.get("o") === id,
    };
  });
  return { ok: true, route: targetUrl.pathname, count: orders.length, orders };
})()`;

function sendCdp(ws: WebSocket, method: string, params: Record<string, unknown> = {}): Promise<any> {
  const id = ++(ws as any).__hermesCdpId;
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => {
      (ws as any).__hermesPending?.delete(id);
      reject(new Error(`CDP ${method} timed out`));
    }, 12000);
    const pending: Map<number, (message: any) => void> = (ws as any).__hermesPending;
    pending.set(id, (message: any) => {
      clearTimeout(timeout);
      if (message.error) reject(new Error(`CDP ${method} failed`));
      else resolve(message.result || {});
    });
    ws.send(JSON.stringify({ id, method, params }));
  });
}

async function readVisibleProfiTab(): Promise<any> {
  const response = await fetch("http://127.0.0.1:9222/json/list", { signal: AbortSignal.timeout(8000) });
  if (!response.ok) throw new Error(`CDP target list HTTP ${response.status}`);
  const targets = await response.json() as any[];
  const target = targets.find(item => {
    if (item.type !== "page" || typeof item.url !== "string") return false;
    try {
      const url = new URL(item.url);
      return (url.hostname === "profi.ru" || url.hostname === "www.profi.ru")
        && url.pathname === FEED_PATH && !url.searchParams.has("o");
    } catch { return false; }
  });
  if (!target?.webSocketDebuggerUrl) throw new Error("authenticated Profi.ru feed tab not found in visible Chrome");

  const ws = new WebSocket(target.webSocketDebuggerUrl);
  (ws as any).__hermesCdpId = 0;
  (ws as any).__hermesPending = new Map();
  const pending: Map<number, (message: any) => void> = (ws as any).__hermesPending;
  ws.onmessage = event => {
    const message = JSON.parse(String(event.data));
    if (message.id && pending.has(message.id)) pending.get(message.id)!(message);
  };
  await new Promise<void>((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error("visible Profi CDP connection timed out")), 8000);
    ws.onopen = () => { clearTimeout(timeout); resolve(); };
    ws.onerror = () => { clearTimeout(timeout); reject(new Error("visible Profi CDP connection failed")); };
  });
  try {
    await sendCdp(ws, "Page.bringToFront");
    const evaluated = await sendCdp(ws, "Runtime.evaluate", {
      expression: DOM_SNAPSHOT_EXPRESSION, returnByValue: true, awaitPromise: true,
    });
    if (evaluated.exceptionDetails) throw new Error("Profi order DOM evaluation failed");
    const snapshot = evaluated.result?.value;
    if (!snapshot?.ok) throw new Error(snapshot?.error || "Profi order feed unavailable");
    if (!snapshot.orders?.length) throw new Error("no order cards in authenticated Profi feed DOM");
    if (snapshot.orders.some((card: any) => !card.hrefIdMatches)) {
      throw new Error("Profi card ID does not match its canonical detail link");
    }
    return snapshot;
  } finally {
    ws.close();
  }
}

export async function collectProfiOrders(): Promise<Record<string, unknown>> {
  const snapshot = await readVisibleProfiTab();
  const orders = snapshot.orders.map((card: ProfiRawCard) => normalizeProfiCard(card)).filter(Boolean);
  return { ok: true, count: orders.length, orders };
}

async function main(): Promise<void> {
  try {
    const result = await collectProfiOrders();
    if (process.argv.includes("--stats")) {
      const orders = result.orders as Record<string, any>[];
      process.stdout.write(JSON.stringify({ ok: true, count: orders.length,
        uniqueIds: new Set(orders.map(order => order.external_id)).size,
        withTitle: orders.filter(order => !!order.title).length,
        withDescription: orders.filter(order => !!order.description).length,
        withBudget: orders.filter(order => order.price !== null).length,
        withRequirements: orders.filter(order => order.requirements?.length).length,
        withPosted: orders.filter(order => !!order.posted).length,
        postedHasNewline: orders.some(order => String(order.posted || "").includes(String.fromCharCode(10)) || String(order.posted || "").includes("\\n")) }));
    } else {
      process.stdout.write(JSON.stringify(result));
    }
  } catch (error) {
    const message = error instanceof Error ? error.message : "Profi parser failed";
    process.stdout.write(JSON.stringify({ ok: false, error: message, count: 0, orders: [] }));
    process.exitCode = 1;
  }
}

if (import.meta.main) await main();
