const DATE = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const DATE_LONG = new Intl.DateTimeFormat("en-GB", {
  weekday: "long",
  day: "numeric",
  month: "long",
  year: "numeric",
  timeZone: "UTC",
});
const DATETIME = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "UTC",
});

const asDate = (iso: string) => new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso);

export const fmtDate = (iso: string | null | undefined) => (iso ? DATE.format(asDate(iso)) : "—");
export const fmtDateLong = (iso: string) => DATE_LONG.format(asDate(iso)).replace(",", "");
export const fmtDateTime = (iso: string) => `${DATETIME.format(asDate(iso))} UTC`;
export const pct = (p: number | null | undefined) => (p === null || p === undefined ? "—" : `${Math.round(p * 100)}%`);
export const num = (x: number | null | undefined, digits = 2) => (x === null || x === undefined ? "—" : x.toFixed(digits));

export function daysBetween(fromIso: string, toIso: string): number {
  return Math.round((asDate(toIso).getTime() - asDate(fromIso).getTime()) / 86_400_000);
}

export function addDays(iso: string, n: number): string {
  const d = asDate(iso);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
