import { useState } from "react";
import { Link } from "react-router-dom";

import { country, fmt, joinNames, plural, stamp } from "../format";
import { opening } from "../motion";
import type { VerifyCheck, VerifyLooked, VerifyMeasure, VerifyNote, VerifyResult, VerifyStep, VerifyVerdict } from "../types";
import { Info } from "./Info";
import { exploreLink, middle, short } from "./Measures";
import { datesText, LandedLine, ModelValues } from "./record";
import { Seal, StageRail, Tally } from "./visual";

/* The answer of the verify agent (docs/official-verification/PLAN_VERIFY.md), as one sheet: the verdict, the report
 * as it was read, each official measure with the record's own facts and the report's rate, date and stage beside
 * them, and how the check was made. A measure's facts come from the record. What the model wrote in its own words
 * (its reading of the claim, a note on a document, its reason) is marked as the model's wherever it is shown. */

type Tone = "official" | "reported" | "none" | "unclear";

/** The verdict in a word or two, and the tone it is drawn in: sky for what the record confirms, grey for talk. */
export const VERDICT: Record<VerifyVerdict, { word: string; tone: Tone }> = {
  official: { word: "Official", tone: "official" },
  reported_only: { word: "Reported only", tone: "reported" },
  outside_record: { word: "Outside the record", tone: "none" },
  not_us: { word: "Not a US measure", tone: "none" },
  no_specific_measure: { word: "Nothing to check", tone: "none" },
  unclear: { word: "Not finished", tone: "unclear" },
};

const AT: Record<string, number> = { proposal: 1, passed: 2, in_force: 3 };
const WHAT: Record<VerifyCheck["what"], string> = { rate: "Duty rate", start: "Start", stage: "Stage" };
const RESULT: Record<VerifyCheck["result"], { label: string; tone: string }> = {
  agrees: { label: "Agrees", tone: "ok" },
  differs: { label: "Differs", tone: "act" },
  record_silent: { label: "Not in the record", tone: "info" },
  report_ahead: { label: "Report ahead of the record", tone: "watch" },
  record_ahead: { label: "Record further along", tone: "info" },
};

const cap = (t: string) => (t ? t[0].toUpperCase() + t.slice(1) : t);

/** Days written the page's way inside a sentence of the API: "Its start is 2026-06-04." -> "Its start is 4 Jun 2026." */
export function days(text: string): string {
  return text.replace(/\b\d{4}-\d{2}-\d{2}\b/g, (d) => fmt(d));
}

/** Where a measure stands, in the record's own steps. A start still ahead is a start, never "in force from". */
export function standing(m: Pick<VerifyMeasure, "stage" | "status" | "passed_at" | "effective_at" | "ended_at">): string {
  if (m.status === "ended") return m.ended_at ? `Ended ${fmt(m.ended_at)}` : "Ended";
  if (m.stage === "in_force") return m.effective_at ? `In force since ${fmt(m.effective_at)}` : "In force";
  if (m.stage === "passed") {
    const decided = `Decided${m.passed_at ? ` ${fmt(m.passed_at)}` : ""}`;
    return m.effective_at ? `${decided}; starts ${fmt(m.effective_at)}` : `${decided}; no start date yet`;
  }
  return "Proposed or under investigation";
}

function tone(m: Pick<VerifyMeasure, "stage" | "status">): "act" | "soon" | "watch" | "info" {
  return m.status === "ended" ? "info" : m.stage === "in_force" ? "act" : m.stage === "passed" ? "soon" : "watch";
}

/** On whom a measure falls: the first few countries by name, the rest counted. */
export function onWhom(m: Pick<VerifyMeasure, "countries" | "all_partners">, most = 5): string {
  if (m.all_partners) return "All trading partners";
  if (!m.countries.length) return "Countries not stated";
  const names = m.countries.map(country);
  return names.length <= most ? joinNames(names) : `${names.slice(0, most).join(", ")} and ${names.length - most} more`;
}

function reportValue(c: VerifyCheck): string {
  return c.what === "start" ? fmt(c.report) : c.what === "stage" ? cap(c.report) : c.report;
}

/** The report's own words, marked as such. A long passage is cut at a word: what is shown is still the report's. */
function Quote({ children, most = 220 }: { children: string; most?: number }) {
  return <q className="vf-q" title={children.length > most ? children : undefined}>{short(children, most)}</q>;
}

/** The report's rate, start and stage beside the record's: a row each, with the report's own words under its value. */
function Compare({ checks }: { checks: VerifyCheck[] }) {
  return (
    <table className="vf-compare">
      <caption className="sr-only">What the report says beside what the official record holds</caption>
      <thead>
        <tr><th scope="col"><span className="sr-only">What</span></th><th scope="col">The report says</th><th scope="col">The official record holds</th><th scope="col"><span className="sr-only">Result</span></th></tr>
      </thead>
      <tbody>
        {checks.map((c) => (
          <tr key={c.what} className={`is-${c.result}`}>
            <th scope="row">{WHAT[c.what]}</th>
            <td data-label="The report says"><b>{reportValue(c)}</b> <Quote>{c.quote}</Quote></td>
            <td data-label="The official record holds">{days(c.record)}</td>
            <td><span className={`status ${RESULT[c.result].tone}`}><i />{RESULT[c.result].label}</span></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Notes({ notes }: { notes: VerifyNote[] }) {
  return (
    <ul className="vf-notes" aria-label="From its documents">
      {notes.map((n) => (
        <li key={`${n.doc_id}${n.quote}`}>
          <blockquote>{n.quote}</blockquote>
          <p className="vf-cite">
            {n.doc_url ? <a href={n.doc_url} target="_blank" rel="noreferrer">{short(n.doc_title ?? n.doc_id, 110)}</a> : short(n.doc_title ?? n.doc_id, 110)}
            {n.doc_date && <span className="muted"> · {fmt(n.doc_date)}</span>}
          </p>
          {n.says && <p className="vf-says"><span className="lbl">Model's note</span>{n.says}</p>}
        </li>
      ))}
    </ul>
  );
}

const DOCS = 4;

function MeasureRow({ m, i, n, notes, feed }: { m: VerifyMeasure; i: number; n: number; notes: VerifyNote[]; feed: boolean }) {
  const title = m.title ?? m.measure_id;
  const older = m.n_documents - Math.min(DOCS, m.documents.length);
  const t = tone(m);
  const dates = m.status === "ended" ? [] : datesText(m, m.instrument === "export_control");
  return (
    <section className={`vf-row vf-measure tone-${t}`} aria-label={`Official measure: ${title}`}>
      <div className="vf-key">
        <span className="k">{n > 1 ? `Measure ${i + 1} of ${n}` : "Official measure"}</span>
        <span className="w">{m.status === "ended" ? "Ended" : m.stage === "in_force" ? "In force" : m.stage === "passed" ? "Decided" : "Proposed"}</span>
        {m.next_date ? <span className="y">next date {fmt(m.next_date)}</span>
          : m.due_date ? <span className="y">notice awaited since {fmt(m.due_date)}</span> : null}
      </div>
      <div className="vf-main">
        <div className="upd-meta">
          {m.status !== "ended" && <StageRail at={AT[m.stage]} />}
          <span>{standing(m)}</span>
          {m.instrument_label && <span className="chip outline">{m.instrument_label}</span>}
          <span>{onWhom(m)}</span>
        </div>
        <h3 className="mrow-title" title={title}><Link to={exploreLink(title)}>{middle(title)}</Link></h3>
        {m.product && <p className="small muted" style={{ margin: 0 }}>Goods: {short(m.product, 160)}</p>}
        {m.evidence
          ? <p className="vf-tie"><span className="lbl">{feed ? "In our summary of the report" : "The report's words"}</span><Quote>{m.evidence}</Quote></p>
          : <p className="vf-tie quiet"><span className="lbl">Linked by our rules</span>No words of the report were checked for this measure.</p>}
        {m.checks.length > 0 && <Compare checks={m.checks} />}
        {notes.length > 0 && <Notes notes={notes} />}
        <ul className="a-docs">
          {m.documents.slice(0, DOCS).map((d) => (
            <li key={`${d.date}${d.title}`} title={d.title ?? undefined}>
              <span className="lbl">Document</span>
              <span>
                {d.date ? fmt(d.date) : "No date"} <span className="muted">· {d.source_label} ·</span>{" "}
                {d.url ? <a href={d.url} target="_blank" rel="noreferrer">{short(d.title ?? "", 120)}</a> : short(d.title ?? "", 120)}
              </span>
            </li>
          ))}
        </ul>
        <LandedLine landed={m.landed} />
        <ModelValues read={m.read} />
        <p className="small" style={{ margin: 0 }}>
          {dates.length > 0 && <span className="muted">{dates.map((x) => `${x[0].toUpperCase()}${x.slice(1)}. `).join("")}</span>}
          <Link to={exploreLink(title)}>{older > 0 ? `Its whole timeline, with ${older} older ${plural(older, "document")}` : "Its timeline in the official record"}</Link>
        </p>
      </div>
    </section>
  );
}

/** On a reported-only answer: the measures the check opened and did not tie to the report, listed quietly, as the
 *  record holds them. A report of a new step on a measure that exists gets "reported only" while the measure itself is
 *  official, and the run has often opened that measure; it also opens measures that are not the one (counts in
 *  api-service tests/eval/verify/README.md). So the wording says what the list is and leaves the judgement to the
 *  reader. Fixed words, built from the run's own steps: no model writes them. */
export function Looked({ items }: { items: VerifyLooked[] }) {
  const one = items.length === 1;
  return (
    <section className="vf-row" aria-label="Measures the check looked at">
      <div className="vf-key"><span className="k">Measures the check looked at</span></div>
      <div className="vf-main">
        <p className="vf-explain">
          {one ? "The check opened this measure of the official record and did not tie the report to it."
            : `The check opened these ${items.length} measures of the official record and tied the report to none of them.`}
          <Info label="What this list means">
            If the report is about a new step on {one ? "it" : "one of them"}, such as a new rate, a later start or more
            goods, the measure is official and the step is not yet.
          </Info>
        </p>
        <ul className="vf-looked">
          {items.map((m) => {
            const title = m.title ?? m.measure_id;
            const dates = m.status === "ended" ? [] : datesText(m, m.instrument === "export_control");
            return (
              <li key={m.measure_id}>
                <Link className="t" to={exploreLink(title)} title={title}>{middle(title, 140)}</Link>
                <span className="small muted">{[m.instrument_label, standing(m), onWhom(m), ...dates].filter(Boolean).join(" · ")}</span>
                {m.landed?.text && <span className="small muted">{m.landed.text}</span>}
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}

/** The steps of a check, as they happen and afterwards: what was fetched, searched, opened and read. */
export function Trail({ steps, live = false }: { steps: VerifyStep[]; live?: boolean }) {
  return (
    <ol className={`vf-trail${live ? " live" : ""}`}>
      {steps.map((s, i) => (
        <li key={i} className={s.ok ? undefined : "failed"}>
          <span className="l">{s.label}</span>
          {s.detail && <span className="d">{s.detail}</span>}
        </li>
      ))}
      {live && <li className="now" aria-live="polite"><span className="l">{steps.length ? "Working on the next step" : "Starting"}</span></li>}
    </ol>
  );
}

const STOPPED: Record<string, string> = {
  turns: "it reached its limit of steps", budget: "it reached its cost limit", time: "it ran out of time",
  no_call: "the model stopped answering in the form asked", error: "a model call failed",
};

export function Answer({ r, reportLink }: { r: VerifyResult; reportLink?: string }) {
  const v = VERDICT[r.verdict];
  const rep = r.report;
  const where = [rep.source, rep.seen ? fmt(rep.seen) : null].filter(Boolean).join(" · ");
  const loose = r.notes.filter((n) => !r.measures.some((m) => m.measure_id === n.measure_id));
  const said = new Set(r.measures.map((m) => m.evidence));       // a passage quoted for a measure is not shown twice
  // an answer on the page as it opens (a link to a check already made) comes in with the page, as before step 3
  const [arriving] = useState(opening);
  return (
    <article className={`vf-sheet tone-${v.tone}${arriving ? " arriving" : ""}`} aria-label={`Answer: ${v.word}`}>
      <section className="vf-row vf-verdict">
        <div className="vf-key">
          <span className="k">Verdict</span>
          <span className="w">{v.tone === "official" && <Seal />}{v.word}</span>
          <span className="y">record as of {fmt(r.record.as_of)}</span>
        </div>
        <div className="vf-main">
          <h2 className="vf-headline">{r.headline}</h2>
          {r.explain && <p className="vf-explain">{r.explain}</p>}
          {r.verdict_by === "reading" && <p className="vf-explain">{r.reason} No model was asked again: paste the report's text to have it read afresh.</p>}
          {r.outside && <p className="vf-explain muted">{r.outside}</p>}
          <p className="vf-caution">Read by a model. Check the document before acting.</p>
        </div>
      </section>

      <section className="vf-row" aria-label="The report">
        <div className="vf-key"><span className="k">The report</span>{where && <span className="y">{where}</span>}</div>
        <div className="vf-main">
          <p className="vf-report-title">
            {rep.url ? <a href={rep.url} target="_blank" rel="noreferrer">{rep.title || rep.url}</a> : (rep.title || "Pasted text")}
          </p>
          {rep.claim && (
            <p className="vf-tie">
              <span className="lbl">It says</span>{rep.claim.what}{" "}
              {rep.claim.quote && !said.has(rep.claim.quote) && <Quote>{rep.claim.quote}</Quote>}
            </p>
          )}
          <p className="small muted" style={{ margin: 0 }}>
            {rep.origin === "feed" ? "A report of our feed, checked from our summary of it, not its full text."
              : rep.origin === "link" ? "The page was fetched once and read by the model."
              : "The pasted text was read by the model."}
            {rep.origin === "feed" && (
              <Info label="What was read">The check read the report's title and the summary our pipeline wrote of it: the words quoted on this page are that summary's.</Info>
            )}
            {reportLink && <> <Link to={reportLink}>Check another report</Link></>}
          </p>
        </div>
      </section>

      {r.measures.map((m, i) => (
        <MeasureRow key={m.measure_id} m={m} i={i} n={r.measures.length} feed={rep.origin === "feed"} notes={r.notes.filter((n) => n.measure_id === m.measure_id)} />
      ))}
      {loose.length > 0 && (
        <section className="vf-row" aria-label="From the documents">
          <div className="vf-key"><span className="k">From the documents</span></div>
          <div className="vf-main"><Notes notes={loose} /></div>
        </section>
      )}

      {r.verdict === "reported_only" && (
        <section className="vf-row" aria-label="What would make it official">
          <div className="vf-key"><span className="k">What would make it official</span></div>
          <div className="vf-main">
            {r.first_document && <p className="vf-explain">{r.first_document}</p>}
            {r.history && (
              <div className="vf-history">
                <Tally k={r.history.k} n={r.history.n} />
                <p>
                  <b>{r.history.k.toLocaleString()} of {r.history.n.toLocaleString()}</b> reports like this got an official document within {r.history.window_days} days.
                  <Info label="How this is counted">A count of {r.history.similar}, not a chance for this one.</Info>
                </p>
              </div>
            )}
          </div>
        </section>
      )}
      {r.verdict === "reported_only" && r.looked_at && r.looked_at.length > 0 && <Looked items={r.looked_at} />}

      <details className="vf-row vf-how">
        <summary>
          <span className="vf-key"><span className="k">How this was checked</span></span>
          <span className="vf-main">
            <span className="upd-open"><span className="closed">Show the {r.trail.length} {plural(r.trail.length, "step")}</span><span className="opened">Hide the steps</span></span>
          </span>
        </summary>
        <div className="vf-how-body">
          {r.trail.length > 0 ? <Trail steps={r.trail} /> : <p className="small muted" style={{ margin: 0 }}>No step was taken: the answer follows from the reading we already held.</p>}
          {r.verdict_by === "model" && r.reason && <p className="vf-says"><span className="lbl">Model's reason</span>{r.reason}</p>}
          {r.run && r.run.stop !== "finished" && <p className="small" style={{ margin: 0 }}>The check stopped early: {STOPPED[r.run.stop] ?? r.run.stop}.</p>}
          {r.dropped.length > 0 && (
            <div className="small">
              <p style={{ margin: "0 0 4px" }}>Left out of the answer, because a check on it failed:</p>
              <ul className="vf-dropped">{r.dropped.map((d) => <li key={d}>{d}</li>)}</ul>
            </div>
          )}
          <p className="small muted" style={{ margin: 0 }}>
            The official record as of {stamp(r.record.as_of)}: {r.record.measures.toLocaleString()} US measures.
            {r.run ? ` ${r.run.turns} model ${plural(r.run.turns, "call")}, ${Math.round(r.run.seconds)} s.` : ""}
            {" "}Ids are checked against the record and quotes against the report and the documents; a measure's stage, dates and documents are the record's.
          </p>
        </div>
      </details>
    </article>
  );
}
