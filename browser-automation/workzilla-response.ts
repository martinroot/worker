export type ResponseMode = "off" | "test" | "live";
export type ResponseAction = "blocked" | "fill-only" | "submit";
export type ResponseArgs = {
  responseMode: ResponseMode;
  globalMode: "off" | "test" | "live";
  ownerApproved: boolean;
  fillOnly: boolean;
};
export type ResponseResult = {
  status: "blocked" | "closed" | "test_prepared" | "accepted" | "rejected" | "uncertain";
  submitted: boolean;
  accept?: number | null;
  reason?: string;
};

type SendResult = { accept: number | null; readback: boolean };
type LocatorLike = {
  first(): LocatorLike;
  count(): Promise<number>;
  fill(text: string): Promise<void>;
};
type PageLike = { locator(selector: string): LocatorLike };

export function parseResponseArgs(args: string[]): ResponseArgs {
  const value = (prefix: string, fallback: "off" | "test" | "live") => {
    const found = args.find(arg => arg.startsWith(prefix))?.slice(prefix.length);
    return found === "off" || found === "test" || found === "live" ? found : fallback;
  };
  return {
    responseMode: value("--response-mode=", "test"),
    globalMode: value("--global-mode=", "test"),
    ownerApproved: args.includes("--owner-approved"),
    fillOnly: args.includes("--fill-only"),
  };
}

export function responseAction(mode: unknown, globalMode: unknown, ownerApproved: boolean): ResponseAction {
  if (!ownerApproved) return "blocked";
  if (mode === "test" && (globalMode === "test" || globalMode === "live")) return "fill-only";
  if (mode === "live" && globalMode === "live") return "submit";
  return "blocked";
}

export function hasWorkzillaOwnResponseMarker(text: string, descriptionText = ""): boolean {
  const body = String(text || "");
  const description = String(descriptionText || "");
  const statusText = description ? body.split(description).join("") : body;
  return /(?:вы\s+уже\s+откликнулись|(?:ваш|мой)\s+отклик\s+(?:отправлен|принят|опубликован)|отклик\s+(?:отправлен|принят|опубликован)|вы\s+отправили\s+отклик|предложение\s+отправлено)/i.test(statusText);
}

export function isTargetWorkzillaPage(url: string, externalId: string): boolean {
  if (!/^\d+$/.test(String(externalId || ""))) return false;
  try {
    const parsed = new URL(url);
    return parsed.hostname === "client.work-zilla.com"
      && new RegExp(`^/freelancer/${externalId}/?$`).test(parsed.pathname);
  } catch {
    return false;
  }
}

export function selectResponsePage<T extends { url(): string }>(pages: T[], externalId: string): {
  target: T | null;
  duplicates: T[];
} {
  const matches = pages.filter(page => isTargetWorkzillaPage(page.url(), externalId));
  return { target: matches[0] ?? null, duplicates: matches.slice(1) };
}

export async function fillThenMaybeSend(
  page: PageLike,
  text: string,
  mode: unknown,
  globalMode: unknown,
  ownerApproved: boolean,
  sendAttempt: (page: PageLike) => Promise<SendResult>,
): Promise<ResponseResult> {
  const action = responseAction(mode, globalMode, ownerApproved);
  if (action === "blocked") return { status: "blocked", submitted: false };
  const field = page.locator('textarea[placeholder*="Поздоровайтесь"]').first();
  if (!(await field.count())) return { status: "closed", submitted: false };
  await field.fill(text);
  if (action === "fill-only") return { status: "test_prepared", submitted: false };
  let result: SendResult;
  try {
    result = await sendAttempt(page);
  } catch {
    // Клик мог дойти — причина фиксируется в контракте; повтор НЕ запускаем.
    return { status: "uncertain", submitted: true, accept: null,
             reason: "send_attempt_exception" };
  }
  if (result.accept === 0 && result.readback) {
    return { status: "accepted", submitted: true, accept: 0 };
  }
  if (result.accept !== null && result.accept !== 0) {
    return { status: "rejected", submitted: true, accept: result.accept };
  }
  return { status: "uncertain", submitted: true, accept: result.accept,
           reason: result.accept === 0 ? "readback_failed" : "accept_missing" };
}
