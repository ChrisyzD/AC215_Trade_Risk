import { useState, type ReactNode } from "react";

import { country, fmt, joinNames, plural } from "../format";
import type { AwaitedDates, ForecastQuestion, Landed, ModelRead, ReadDate, ReadRate, ReadSource } from "../types";
import { Head, Info } from "./Info";
import { Meter } from "./visual";

/* What the page says about an official measure besides its stage, wherever a measure is shown (a row of the first
 * page, a card, Explore, Check a report): its official dates (the next, a notice due, a date that went by), how it
 * landed against what the reports had announced, Q2 as a fact about past measures, and the values a model read from
 * its documents, kept apart from the record's own and opening to the document's words. */

const cap = (t: string) => (t ? t[0].toUpperCase() + t.slice(1) : t);

/** A probability as the page writes it: a whole percentage, never 0 or 100. */
export function chance(p: number): string {
  return p < 0.01 ? "under 1%" : p > 0.99 ? "over 99%" : `${Math.round(p * 100)}%`;
}

/* ---- official dates ---- */

/** Our words for a kind of date, short enough for a chip or a status. */
const SHORT: Record<string, string> = {
  scheduled_effective: "duties start", scheduled_end: "duties end", comments_close: "comments close",
  hearing: "public hearing", hearing_requests_close: "requests to appear close", itc_vote: "USITC vote",
  itc_hearing: "USITC hearing", itc_conference: "USITC staff conference", itc_determination: "USITC determination due",
  commerce_preliminary: "preliminary determination due", commerce_final: "final determination due",
};

type Dated = Partial<AwaitedDates>;

/** What the next official date is the date of: the record's own words ("Commerce's final determination due"), or ours
 *  where it gives none, or ours always where the words must be `short`. An export rule has no duties to start. */
export function nextWord(m: Dated, rule = false, short = false): string {
  const kind = m.next_date_kind ?? "";
  if (rule && kind === "scheduled_effective") return "rule starts";
  if (rule && kind === "scheduled_end") return "rule ends";
  return (short && SHORT[kind]) || m.next_date_label || SHORT[kind] || "next step";
}

/** "23 Nov 2026, Commerce's preliminary determination due" */
export function nextText(m: Dated, rule = false): string | null {
  return m.next_date ? `${fmt(m.next_date)}, ${nextWord(m, rule)}` : null;
}

/** A determination whose day is over while its notice can still be printed: due, never "passed". "30 Nov 2026,
 *  USITC determination due: no notice printed yet", with how long it may still come when `until`. */
export function dueText(m: Dated, until = false): string | null {
  if (!m.due_date) return null;
  const more = until && m.due_until ? ` (it may still be printed until ${fmt(m.due_until)})` : "";
  return `${fmt(m.due_date)}, ${m.due_date_label ?? "a determination due"}: ${m.due_date_note ?? "no notice printed yet"}${more}`;
}

/** An official date that went by with no document since: "21 Jul 2026, comments closed: no document since". */
export function passedText(m: Dated): string | null {
  return m.passed_date ? `${fmt(m.passed_date)}, ${m.passed_date_label ?? "an official date"}: no document since` : null;
}

/** The dates a measure turns on, as lines of a sentence: next, due, passed (the ones it has). */
export function datesText(m: Dated, rule = false): string[] {
  const next = nextText(m, rule);
  const due = dueText(m);
  const gone = passedText(m);
  return [next ? `next official date: ${next}` : "", due ? `notice awaited: ${due}` : "", gone ? `date passed: ${gone}` : ""].filter(Boolean);
}

/** The labels of a measure's due and passed dates, for the left column of a row: "USITC determination due". */
export function dueWord(m: Dated): string {
  return cap(m.due_date_label ?? "a determination due");
}
export function passedWord(m: Dated): string {
  return cap(m.passed_date_label ?? "an official date");
}

/* ---- announced against decided ---- */

/** How a decided measure landed against what the reports had announced, in the API's own sentence. Nothing when there
 *  is no line (none is written before three days after the decision). */
export function LandedLine({ landed }: { landed?: Landed | null }) {
  if (!landed?.text) return null;
  return <p className="landed small"><span className="lbl">Announced, then decided</span>{landed.text}</p>;
}

/** The same in a measure's own view: the sentence, and what it rests on. */
export function LandedFull({ landed }: { landed: Landed }) {
  const a = landed.announced;
  const doc = landed.decided.document;
  return (
    <>
      {landed.text}
      <span className="small muted" style={{ display: "block" }}>
        Announced: what {a.reports.toLocaleString()} {plural(a.reports, "report")} said before the decision. Decided: its own documents
        {doc?.url ? <>, first <a href={doc.url} target="_blank" rel="noreferrer">{doc.source ?? "the notice"}{doc.date ? ` of ${fmt(doc.date)}` : ""}</a></> : ""}.
      </span>
    </>
  );
}

/* ---- what may happen next: Q2 ---- */

/** A measure's Q2 in its windows, nearest first. */
export function q2s(qs: ForecastQuestion[] | undefined): ForecastQuestion[] {
  return (qs ?? []).filter((q) => q.question === "q2").sort((a, b) => (a.window_days ?? 0) - (b.window_days ?? 0));
}

/** A rate is given only where enough past measures stood at the step; without one, `k` and `n` are not shown either. */
export function rated(q: ForecastQuestion): boolean {
  return q.enough !== false && q.p != null;
}

/** The nearest window that has a rate: what a card's closed row shows. */
export function firstRated(qs: ForecastQuestion[] | undefined): ForecastQuestion | null {
  return q2s(qs).find(rated) ?? null;
}

/** One Q2 in a line of text: "In force by 22 Nov 2026: very unlikely, 6%. Section 232 measure proposed, no start set:
 *  13 measures have stood at this step since 2025; ..." */
export function q2Text(q: ForecastQuestion): string {
  const head = rated(q) ? `${q.text}: ${q.word!.toLowerCase()}, ${chance(q.p!)}` : q.text;
  return [`${head}.`, q.step && q.said ? `${q.step}: ${q.said}` : q.said ?? ""].filter(Boolean).join(" ");
}

const sig = (qs: ForecastQuestion[]) => JSON.stringify(qs.map((q) => [q.text, q.step, q.said, rated(q), q.p, q.word]));

export type Asked = { key: string; label: string | null; questions: ForecastQuestion[] };

/** One measure's windows: the step first, then for each window its rate where there is one and the sentence about
 *  past measures ("this step" in it is the step above). Windows on different steps say each its own; two windows
 *  without a rate that say the same are one line. */
function Windows({ qs }: { qs: ForecastQuestion[] }) {
  const steps = [...new Set(qs.map((q) => q.step ?? ""))];
  const step = steps.length === 1 ? steps[0] : "";
  const same = qs.length > 1 && qs.every((q) => !rated(q) && q.said === qs[0].said && q.step === qs[0].step && q.by);
  const rows = same ? [{ ...qs[0], text: `${qs[0].text} or ${fmt(qs[qs.length - 1].by!)}` }] : qs;
  // beside a window with a rate, one without keeps the column of the meter, so the dates line up
  const meters = rows.some(rated);
  return (
    <>
      {step && <p className="q2-step"><span className="lbl">This step</span>{step}</p>}
      <ul className="questions">
        {rows.map((q) => (
          <li key={`${q.measure_id}-${q.window_days}`} className={rated(q) || meters ? undefined : "unrated"}>
            {rated(q) ? <Meter p={q.p!} wide /> : meters && <span className="q2-none small muted">No rate</span>}
            <span className="q2-q">{q.text}{rated(q) ? `: ${q.word!.toLowerCase()}, ${chance(q.p!)}` : ""}</span>
            {!step && q.step && <span className="q2-step"><span className="lbl">This step</span>{q.step}</span>}
            {q.said && <span className="small muted">{q.said}</span>}
          </li>
        ))}
      </ul>
    </>
  );
}

/** What may happen next (PLAN_V2: the one forecast the page gives): for each measure not yet in force, Q2 in its two
 *  windows, as a fact about past measures at its step. Measures whose questions read the same are said once. */
export function NextQuestions({ asked, same, many = 4 }: { asked: Asked[]; same?: (n: number) => string; many?: number }) {
  const groups: { qs: ForecastQuestion[]; who: Asked[] }[] = [];
  for (const a of asked) {
    const qs = q2s(a.questions);
    if (!qs.length) continue;
    const g = groups.find((x) => sig(x.qs) === sig(qs));
    if (g) g.who.push(a);
    else groups.push({ qs, who: [a] });
  }
  if (!groups.length) return null;
  const shown = groups.slice(0, many);
  return (
    <section role="group" aria-label="What may happen next">
      <Head label="How this is counted" info={<>
        Counted on the official record since 2025, week by week: how often past measures at the same step were in force
        within the window. A past rate, not a model of this measure; none is given where fewer than 10 measures stood
        at the step.
      </>}>What may happen next</Head>
      {shown.map((g) => (
        <div key={g.who[0].key} className="q2">
          {/* whose questions these are, where they are not every measure's (or case's) asked about */}
          {(groups.length > 1 || g.who.length < asked.length) && <p className="q2-who">{joinNames(g.who.map((a) => a.label ?? "").filter(Boolean))}</p>}
          <Windows qs={g.qs} />
          {groups.length === 1 && g.who.length > 1 && g.who.length === asked.length && same && <p className="small muted">{same(g.who.length)}</p>}
        </div>
      ))}
      {groups.length > shown.length && <p className="small muted">And {groups.length - shown.length} more for the other measures.</p>}
    </section>
  );
}

/* ---- how reports are linked to a measure ---- */

/** How a report comes to be linked to an official measure, said wherever linked reports are listed: a stored answer
 *  of the linking job (src/api-service/src/trade_risk_api/v2/links.py), else the rules (official.link). */
export const LINKED_HOW = "A model is shown each new report about a US measure with the official measures it could be about, "
  + "and says which of them, if any, it is about; that answer is kept. A report it has not answered yet is linked by rules, "
  + "on what the report itself names: the measure, its legal basis, goods, a rate or a date.";

/* ---- values read by a model ---- */

/** The hand-over's words for a kind of date; `other` says only what the model wrote. */
const READ_KIND: Record<string, string> = {
  effective: "applies from", in_transit_cutoff: "in-transit cutoff", end: "ends", hearing: "hearing",
  comments_close: "comments or briefs due", hearing_requests_close: "requests to appear due", determination_due: "determination due",
};

const clip = (t: string, n: number) => (t.length <= n ? t : `${t.slice(0, t.lastIndexOf(" ", n))}…`);

/** One value: its words, opening to the document's own words and a link to the document. */
function Value({ x, children }: { x: ReadSource; children: ReactNode }) {
  return (
    <details className="mv">
      <summary title="Read by a model: open for the document's words">{children}</summary>
      <div className="mv-cite">
        <blockquote>{x.quote}</blockquote>
        <p className="vf-cite">
          Read by a model from {x.url ? <a href={x.url} target="_blank" rel="noreferrer">{x.source_label ?? "the document"}, {fmt(x.date_of_document)}</a>
            : `${x.source_label ?? "the document"}, ${fmt(x.date_of_document)}`}
        </p>
      </div>
    </details>
  );
}

function rateWords(r: ReadRate, whose?: (id: string) => string | null): string {
  const of = whose?.(r.measure_id);
  return `${r.applies_to ? `${r.applies_to}: ` : ""}${r.rate}%${r.status === "proposes" ? ", proposed" : ""}${of ? ` (${of})` : ""}`;
}

/** `said`: the kind its label already names ("Start", "latest end"), so its own word ("applies from", "ends") is
 *  not said again where the document's words follow. */
function DateWords({ d, lead, said }: { d: ReadDate; lead?: string; said?: string }) {
  const kind = d.kind === said && d.what ? undefined : READ_KIND[d.kind];
  return (
    <>
      {lead && <span className="muted">{lead} </span>}
      <b>{fmt(d.date)}</b>{d.time ? `, ${d.time}` : ""}: {kind ?? clip(d.what, 90)}
      {kind && d.what && <span className="muted"> · {clip(d.what, 90)}</span>}
    </>
  );
}

/** How good a model's reading is, and the review note, behind a mark: beside the heading of a measure's own view, or
 *  beside what opens the values. */
export function ReadInfo({ read }: { read: ModelRead }) {
  return (
    <Info label="How good a model's reading is">
      A model read these where our rules hold no such value; each is checked to be in the document's words, which open under it.
      On 80 test documents, all of its rates, 96% of its countries and 89.7% of its dates were right. A date is what its
      document said that day: a later notice may have moved it, and the record's own dates stand.
      {read.review.length > 0 && ` A model read other ${joinNames(read.review)} in one of its documents; the record's are shown.`}
    </Info>
  );
}

/** The values a model read that the rules do not hold (docs/official-verification/HANDOVER_READING.md), apart from the
 *  record's own and marked as the model's. Compact on a card or a check: two or three rates and countries, the soonest
 *  dates ahead, the newest start and end, the rest counted. `full` in a measure's own view: all of them, and behind
 *  the heading's mark how good they are and the review note (`title` false where what opens them is their heading and
 *  carries the mark). `whose` names a value's case in a row of several. Display only: nothing here filters, sorts,
 *  matches or counts measures. */
export function ModelValues({ read, full = false, whose, title = true }: {
  read?: ModelRead | null; full?: boolean; whose?: (measureId: string) => string | null; title?: boolean;
}) {
  const [allRates, setAllRates] = useState(false);
  if (!read) return null;
  const { rates, countries, dates } = read;
  const ahead = full ? dates.ahead : dates.ahead.slice(0, 3);
  const starts = full ? dates.starts : dates.starts.slice(0, 1);
  const ends = full ? dates.ends : dates.ends.slice(0, 1);
  if (!rates.length && !countries.length && !ahead.length && !starts.length && !ends.length) return null;
  const showRates = full && allRates ? rates : rates.slice(0, 3);
  const showCountries = full ? countries : countries.slice(0, 3);
  // the model's dates left out here: the ones the API does not send, and on a card the ones beyond the first few
  const notShown = dates.more + (dates.ahead.length - ahead.length) + (dates.starts.length - starts.length) + (dates.ends.length - ends.length);
  const list = (
    <dl className={full ? "kv mread-kv" : "mread-kv"}>
      {rates.length > 0 && (
        <>
          <dt>{plural(rates.length, "Rate")}</dt>
          <dd>
            {showRates.map((r) => <Value key={`${r.measure_id}-${r.applies_to}-${r.rate}`} x={r}>{rateWords(r, whose)}</Value>)}
            {rates.length > showRates.length && (full
              ? <button type="button" className="linkish small" onClick={() => setAllRates(true)}>Show all {rates.length}</button>
              : <span className="muted">{rates.length - showRates.length} more</span>)}
          </dd>
        </>
      )}
      {countries.length > 0 && (
        <>
          <dt>{plural(countries.length, "Country", "Countries")}</dt>
          <dd>
            {showCountries.map((c) => <Value key={c.country} x={c}>{cap(country(c.country))}</Value>)}
            {countries.length > showCountries.length && <span className="muted">{countries.length - showCountries.length} more</span>}
          </dd>
        </>
      )}
      {full ? (
        <>
          {ahead.length > 0 && <><dt>Dates ahead</dt><dd className="mv-dates">{ahead.map((d) => <Value key={`${d.kind}${d.date}`} x={d}><DateWords d={d} /></Value>)}</dd></>}
          {starts.length > 0 && <><dt>{plural(starts.length, "Start")}</dt><dd className="mv-dates">{starts.map((d) => <Value key={`${d.kind}${d.date}`} x={d}><DateWords d={d} said="effective" /></Value>)}</dd></>}
          {ends.length > 0 && <><dt>{plural(ends.length, "End")}</dt><dd className="mv-dates">{ends.map((d) => <Value key={`${d.kind}${d.date}`} x={d}><DateWords d={d} said="end" /></Value>)}</dd></>}
        </>
      ) : (ahead.length + starts.length + ends.length > 0) && (
        <>
          <dt>Dates</dt>
          <dd className="mv-dates">
            {ahead.map((d) => <Value key={`${d.kind}${d.date}`} x={d}><DateWords d={d} /></Value>)}
            {starts.map((d) => <Value key={`${d.kind}${d.date}`} x={d}><DateWords d={d} lead="latest start" said="effective" /></Value>)}
            {ends.map((d) => <Value key={`${d.kind}${d.date}`} x={d}><DateWords d={d} lead="latest end" said="end" /></Value>)}
          </dd>
        </>
      )}
    </dl>
  );
  const more = notShown > 0 && <p className="small muted">And {notShown} more {plural(notShown, "date")} read from its documents{full ? ": past deadlines, hearings and USITC steps" : ""}.</p>;
  if (!full) {
    return (
      <div className="mread" role="group" aria-label="Read by a model from its documents">
        <span className="lbl">Read by a model</span>
        {list}
        {more}
      </div>
    );
  }
  return (
    <section className="mread full" role="group" aria-label="Read by a model from its documents">
      {title && <div className="h4i"><h4>Read by a model from its documents</h4><ReadInfo read={read} /></div>}
      {list}
      {more}
    </section>
  );
}

/** How many values a model read that a measure's own view shows, by field: for a summary line. */
export function readCount(read?: ModelRead | null): string {
  if (!read) return "";
  const d = read.dates.ahead.length + read.dates.starts.length + read.dates.ends.length;
  return [
    read.rates.length ? `${read.rates.length} ${plural(read.rates.length, "rate")}` : "",
    read.countries.length ? `${read.countries.length} ${plural(read.countries.length, "country", "countries")}` : "",
    d ? `${d} ${plural(d, "date")}` : "",
  ].filter(Boolean).join(", ");
}
