const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const DAYS_LONG = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

/** "2023-09-04" as a UTC date, so no time zone shifts the day. */
export function parse(iso: string): Date {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
}

export function iso(d: Date): string {
  return d.toISOString().slice(0, 10);
}

export function addDays(isoDate: string, days: number): string {
  const d = parse(isoDate);
  d.setUTCDate(d.getUTCDate() + days);
  return iso(d);
}

export function daysBetween(a: string, b: string): number {
  return Math.round((parse(b).getTime() - parse(a).getTime()) / 86400000);
}

/** How long ago, in the largest unit that fits: "just now", "3 min ago", "2 h ago", "5 days ago". */
export function ago(seconds: number): string {
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  const d = Math.floor(seconds / 86400);
  return `${d} day${d === 1 ? "" : "s"} ago`;
}

/** A length of time in the largest unit that fits: "under a minute", "4 min", "2 h", "3 days". */
export function span(seconds: number): string {
  if (seconds < 60) return "under a minute";
  if (seconds < 3600) return `${Math.round(seconds / 60)} min`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)} h`;
  const d = Math.round(seconds / 86400);
  return `${d} day${d === 1 ? "" : "s"}`;
}

/** "2026-11-28T14:45:00+00:00" -> "14:45 UTC" */
export function utcTime(isoTime: string): string {
  return `${isoTime.slice(11, 16)} UTC`;
}

/** "4 Sep 2023"; "4 Sep" when ``ref`` is in the same year. */
export function fmt(isoDate: string, ref?: string): string {
  const d = parse(isoDate);
  const s = `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
  return ref && parse(ref).getUTCFullYear() === d.getUTCFullYear() ? s : `${s} ${d.getUTCFullYear()}`;
}

/** A span of days, saying the month and the year once where the two share them: "26 to 27 Sep 2026",
 *  "28 Sep to 3 Oct 2026", "30 Dec 2026 to 2 Jan 2027"; one day alone is that day. */
export function fmtRange(a: string, b: string): string {
  const A = parse(a), B = parse(b);
  if (A.getUTCFullYear() !== B.getUTCFullYear()) return `${fmt(a)} to ${fmt(b)}`;
  if (A.getUTCMonth() !== B.getUTCMonth()) return `${fmt(a, b)} to ${fmt(b)}`;
  return A.getUTCDate() === B.getUTCDate() ? fmt(b) : `${A.getUTCDate()} to ${fmt(b)}`;
}

/** "Mon 4 Sep 2023" */
export function fmtDay(isoDate: string, ref?: string): string {
  return `${DAYS[parse(isoDate).getUTCDay()]} ${fmt(isoDate, ref)}`;
}

/** "Monday 2 January 2023" */
export function fmtLong(isoDate: string): string {
  const d = parse(isoDate);
  return `${DAYS_LONG[d.getUTCDay()]} ${d.getUTCDate()} ${MONTHS_LONG[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
}

export function monthName(isoDate: string, short = true): string {
  const m = parse(isoDate).getUTCMonth();
  return short ? MONTHS[m] : MONTHS_LONG[m];
}

export function mondayOf(isoDate: string): string {
  const d = parse(isoDate);
  const back = (d.getUTCDay() + 6) % 7;
  return addDays(isoDate, -back);
}

export function pct(p: number | null | undefined): string {
  return p == null ? "–" : `${Math.round(p * 100)}%`;
}

export function pctNum(p: number): number {
  return Math.round(p * 100);
}

const WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve"];
export function countWord(n: number, capital = true): string {
  const w = n < WORDS.length ? WORDS[n] : String(n);
  return capital ? w : w.toLowerCase();
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return n === 1 ? one : many;
}

const ORD = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth"];
export function ordinal(i: number): string {
  return ORD[i] ?? `${i + 1}th`;
}

export function joinNames(names: string[]): string {
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/** The first few names, then a count of the rest: "Canada, Mexico, China, Japan, South Korea and 2 more". */
export function someNames(names: string[], most = 5): string {
  return names.length <= most ? joinNames(names) : `${names.slice(0, most).join(", ")} and ${names.length - most} more`;
}

const REGION = typeof Intl !== "undefined" && "DisplayNames" in Intl ? new Intl.DisplayNames(["en"], { type: "region" }) : null;
const COUNTRY: Record<string, string> = { US: "the US", EU: "the EU", GB: "the UK", AE: "the UAE", KR: "South Korea", RU: "Russia", IR: "Iran" };

/** "CA" -> "Canada", "US" -> "the US". An unknown code is returned as it is. */
export function country(code: string): string {
  if (COUNTRY[code]) return COUNTRY[code];
  try {
    return REGION?.of(code) ?? code;
  } catch {
    return code;
  }
}

/** Text from the API with its `{CODE}` marks written out as country names. */
export function named(t: string): string {
  return t.replace(/\{([A-Z]{2})\}/g, (_, c: string) => country(c));
}

/** A topic from the API as a title: "sanctions by {US} on {IR}" -> "Sanctions by the US on Iran". */
export function topicText(t: string): string {
  const s = named(t);
  return s ? s[0].toUpperCase() + s.slice(1) : s;
}

/** "2026-09-27 23:45:00+00:00" -> "27 Sep 2026, 23:45 UTC". Always with the year: these lines get forwarded. */
export function stamp(isoTime: string): string {
  const t = isoTime.replace(" ", "T");
  return `${fmt(t)}, ${t.slice(11, 16)} UTC`;
}
