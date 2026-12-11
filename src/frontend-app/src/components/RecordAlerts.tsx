import { Link } from "react-router-dom";

import { country, fmt, fmtDay, joinNames, plural, stamp } from "../format";
import type { AlertMeasure, RecordAlert, RecordAlerts as Alerts } from "../types";
import { Info } from "./Info";
import { exploreLink, measureKey, meets, middle, short } from "./Measures";
import { Hit, Seal, StageRail } from "./visual";

/* Alerts from the official record (step 5 of docs/official-verification/PLAN_V2.md). The same ledger as "Your
 * measures": one surface, a row per alert, and on each row's left the day the record gained it. A row says what the
 * document brought, to which measure, which of the reader's lanes it is on, the document itself, and the news that
 * followed it when there is any. Nothing opens: an alert is short enough to read whole. How the measure meets the
 * lane (the HS heading, a shared document) is in the measure's own view, one press away; a match that is not on an
 * HS heading still says so here. */

type Name = (label: string, first?: boolean) => string;
type What = Pick<RecordAlert, "kinds" | "step" | "by_date" | "instrument" | "start" | "start_before">;

const AT: Record<string, number> = { proposal: 1, passed: 2, in_force: 3 };
const CASE_STEP: Record<string, string> = {
  preliminary: "Commerce's preliminary determination", passed: "Commerce's final determination",
  itc_final: "USITC's final vote: affirmative", in_force: "Duty order published", ended: "Case ended",
};
const KIND: Record<string, string> = { AD: "Antidumping duty", CVD: "Countervailing duty" };

/** The cases of one alert, by kind: "Antidumping duty on Mexico and Canada; countervailing duty on Mexico". */
export function casesText(ms: Pick<AlertMeasure, "kind" | "countries">[]): string {
  const by = new Map<string, string[]>();
  for (const m of ms) by.set(m.kind ?? "", [...(by.get(m.kind ?? "") ?? []), ...m.countries.filter((c) => !by.get(m.kind ?? "")?.includes(c))]);
  return [...by].map(([kind, cs], i) => {
    const word = KIND[kind] ?? "Case";
    return `${i ? word.toLowerCase() : word} on ${joinNames(cs.map(country))}`;
  }).join("; ");
}

function stepText(a: What): string {
  if (a.instrument === "adcvd" && a.step) return CASE_STEP[a.step];
  if (a.step === "in_force") return a.by_date ? "In force: its start date was reached" : "In force";
  if (a.step === "ended") return a.by_date ? "Ended: its end date was reached" : "Ended";
  return "Decided";
}

/** What the moment brought, the plan's order: the first is the alert's headline. */
export function brought(a: What): string[] {
  return a.kinds.map((k) =>
    k === "first_document" ? "First official document"
      : k === "step" ? stepText(a)
      : k === "start_date" ? (a.start_before && a.start ? `Start moved from ${fmt(a.start_before)} to ${fmt(a.start)}` : `Start date set: ${a.start ? fmt(a.start) : "see the document"}`)
      : k === "cbp" ? "CBP message to the trade"
      : "Now covers your goods");
}

function tone(a: Pick<RecordAlert, "stage" | "ended">): "act" | "soon" | "watch" | "info" {
  return a.ended ? "info" : a.stage === "in_force" ? "act" : a.stage === "passed" ? "soon" : "watch";
}

/** Where an alert's measure can be opened: its row on the first page while it is listed there, else the record. */
function measureLink(m: Pick<AlertMeasure, "row" | "title">, home: string): string {
  return m.row ? `${home}#upd-${measureKey(m.row)}` : exploreLink(m.title);
}

function AlertRow({ a, name, home }: { a: RecordAlert; name: Name; home: string }) {
  const [head, ...more] = brought(a);
  const [first, ...also] = meets(a, name);
  const [dow, d, mon, y] = fmtDay(a.at).split(" ");
  const several = a.measures.length > 1;
  const cases = several && a.title != null;
  const t = tone(a);
  return (
    <article className={`arow mrow tone-${t}`} aria-label={`${head}: ${a.title ?? `${a.measures.length} of your measures`}`}>
      <div className="mrow-when">
        <span className="k">{dow}</span>
        <span className="d">{d} {mon}</span>
        <span className="y">{y}</span>
      </div>
      <div className="mrow-main">
        <div className="upd-meta">
          <span className={`status ${t}`}><Seal />{head}</span>
          {more.map((x) => <span key={x} className="chip outline">{x}</span>)}
          {!a.ended && <StageRail at={AT[a.stage]} />}
          {(!several || cases) && <span>{a.instrument_label}</span>}
          {cases && <span className="chip outline">{a.measures.length} cases · {joinNames(a.countries.map(country))}</span>}
        </div>
        {several && !cases ? (
          <>
            <h3 className="mrow-title">{a.measures.length} of your measures</h3>
            <ul className="a-measures">
              {a.measures.map((m) => (
                <li key={m.measure_id}>
                  <Link to={measureLink(m, home)} title={m.title}>{short(m.title, 90)}</Link> <span className="muted">· {m.instrument_label}</span>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <h3 className="mrow-title" title={a.title ?? undefined}>{middle(a.title ?? "")}</h3>
        )}
        {cases && <p className="small muted" style={{ margin: 0 }}>{casesText(a.measures)}</p>}
        <p className={`upd-you${first.goods === "hs4" || first.goods === "hs4_shared" ? "" : " quiet"}`}>
          <Hit /><span className="lbl">On</span>{first.text}
          {first.caveat && <span className="upd-loose"> · {first.caveat}</span>}
          {also.length > 0 && <span className="upd-loose"> · also {joinNames(also.map((x) => x.text))}</span>}
        </p>
        <ul className="a-docs">
          {a.documents.map((doc) => (
            <li key={`${doc.date}${doc.title}`} title={doc.title}>
              <span className="lbl">{a.by_date ? "States the date" : "Document"}</span>
              <span>
                {fmt(doc.date)} <span className="muted">· {doc.source_label} ·</span>{" "}
                {doc.url ? <a href={doc.url} target="_blank" rel="noreferrer">{short(doc.title, 120)}</a> : short(doc.title, 120)}
              </span>
            </li>
          ))}
        </ul>
        {/* an alert no report followed says nothing about news: the document is the alert */}
        {a.news.reports > 0 && (
          <div className="a-news" role="group" aria-label="News since">
            <p>
              <span className="lbl">News since</span>
              {a.news.reports.toLocaleString()} {plural(a.news.reports, "report")} from {a.news.sources_n} {plural(a.news.sources_n, "source")}
              <Info label="How reports are linked to a measure">
                Linked by rules, on what the reports themselves name: the measure, its legal basis, goods, a rate or a date.
                Check the document before you act.
              </Info>
            </p>
            <ul className="reports">
              {a.news.latest.map((r) => (
                <li key={r.id}>
                  <span className="when">{stamp(r.crawl_time)}</span>
                  <span>{r.url ? <a href={r.url} target="_blank" rel="noreferrer">{r.title ?? r.url}</a> : r.title} <span className="muted">· {r.source}</span></span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {(!several || cases) && (
          <Link className="upd-open" to={measureLink({ row: a.row, title: cases ? (a.product ?? a.title ?? "") : (a.title ?? "") }, home)}>
            {a.row ? "Where it stands now, among your measures" : "Its timeline in the official record"}
          </Link>
        )}
      </div>
    </article>
  );
}

/** The alerts as one ledger, the newest first, and what raised none. */
export function RecordAlertsList({ data, name, home }: { data: Alerts; name: Name; home: string }) {
  return (
    <section className="stack" style={{ gap: 12 }} aria-label="Alerts from the official record">
      {data.items.length > 0 && (
        <ul className="ledger alerts">
          {data.items.map((a) => <li key={a.id}><AlertRow a={a} name={name} home={home} /></li>)}
        </ul>
      )}
      {data.total > data.items.length && <p className="small muted" style={{ margin: 0 }}>{data.total - data.items.length} older alerts are not shown.</p>}
      {data.quiet > 0 && (
        <p className="small muted" style={{ margin: 0, maxWidth: "76ch" }}>
          {data.quiet.toLocaleString()} other {plural(data.quiet, "document")} on your measures in the same weeks raised no alert
          <Info label="What raises no alert">A postponement, a hearing notice, a correction, or a step published a second time.</Info>
        </p>
      )}
    </section>
  );
}
