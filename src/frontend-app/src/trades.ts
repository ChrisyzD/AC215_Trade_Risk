import type { Profile } from "./types";

/** The trades described in this browser, newest first: someone who looks after several clients switches between them
 *  instead of retyping. Each is kept whole, so switching does not read the sentence again. */
const KEY = "trw.trades.v2";

export function savedTrades(): Profile[] {
  try {
    const all = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(all) ? all.filter((p) => p && typeof p.raw_text === "string") : [];
  } catch {
    return [];
  }
}

export function saveTrade(p: Profile): Profile[] {
  const next = [p, ...savedTrades().filter((x) => x.raw_text !== p.raw_text)].slice(0, 8);
  localStorage.setItem(KEY, JSON.stringify(next));
  return next;
}

export function forgetTrade(text: string): Profile[] {
  const next = savedTrades().filter((x) => x.raw_text !== text);
  localStorage.setItem(KEY, JSON.stringify(next));
  return next;
}
