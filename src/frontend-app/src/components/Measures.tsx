import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { country, fmt, joinNames, plural, stamp, topicText } from "../format";
import type { MeasureCase, MeasureMatch, MeasureStoryline, UserMeasure, UserMeasures } from "../types";
import { dueText, dueWord, firstRated, LandedFull, ModelValues, NextQuestions, nextText, nextWord, passedText, passedWord, q2Text } from "./record";
import { Hit, Seal, StageRail } from "./visual";

/* "Your measures" (step 2 of docs/official-verification/PLAN_V2.md): the first page starts from the official US
 * measures on the reader's goods, whether or not any news is about them. A ledger, not cards: one surface per group,
 * a row per measure, and on each row's left the official date it turns on (the next one ahead, or since when it has
 * been in force). The news about a measure hangs under it. */

type Name = (label: string, first?: boolean) => string;
type Tone = "act" | "soon" | "watch";

/** A measure's place among the things the page lets the reader pick: apart from a storyline's id. */
export const measureKey = (id: string) => `m:${id}`;

const AT: Record<string, number> = { proposal: 1, passed: 2, in_force: 3 };
const EVIDENCE: Record<string, string> = {
  cbp: "CBP's own notices confirm the duties are collected.",
  text: "The start date is the signed text's; no CBP notice for it is in our archive yet.",
  order: "In force from Commerce's order.",
  rule: "In force from the rule's effective date.",
};

/** A Federal Register title cut to what a reader takes in at a glance; the whole title is on the tooltip. */
export function short(title: string, n = 110): string {
  return title.length <= n ? title : `${title.slice(0, title.lastIndexOf(" ", n)).replace(/[,;:]$/, "")}…`;
}

/** A measure's title cut in the middle: a Federal Register title says what sets it apart at its end ("... With
 *  Respect to Motor Vehicles", "... (antidumping duty)"), so the end is kept. */
export function middle(title: string, n = 150): string {
  if (title.length <= n) return title;
  const tail = title.slice(title.indexOf(" ", title.length - Math.min(52, Math.floor(n / 3))) + 1);
  const head = title.slice(0, title.lastIndexOf(" ", n - tail.length - 3)).replace(/[,;:]$/, "");
  return `${head} … ${tail}`;
}

/** A few words of a title, to find the measure in Explore's list of the official record. */
export function exploreLink(title: string): string {
  const words = title.replace(/[^A-Za-z0-9 ]/g, " ").split(/\s+/).filter((w) => w.length > 3).slice(0, 6).join(" ");
  return `/explore?q=${encodeURIComponent(words)}&status=all`;
}

const cap = (t: string) => (t ? t[0].toUpperCase() + t.slice(1) : t);

export function measureTone(m: UserMeasure): Tone {
  return m.stage === "in_force" ? "act" : m.stage === "passed" ? "soon" : "watch";
}

const isRule = (m: { instrument?: string }) => m.instrument === "export_control";

type Standing = Pick<MeasureCase, "stage" | "passed_at" | "effective_at">;
const STEP: Record<string, string> = { proposal: "Proposed", passed: "Decided", in_force: "In force" };
const KIND: Record<string, string> = { AD: "Antidumping duty", CVD: "Countervailing duty" };

/** One case of a row, by its kind and countries: "Antidumping duty, China". */
function caseName(c: MeasureCase): string {
  return `${KIND[c.kind ?? ""] ?? "Case"}, ${joinNames(c.countries.map(country))}`;
}

/** Where one measure stands, in the record's own steps. A start still ahead is a start, never "in force from". */
function standingOf(m: Standing): string {
  if (m.stage === "in_force") return m.effective_at ? `In force since ${fmt(m.effective_at)}` : "In force";
  if (m.stage === "passed") {
    const decided = `Decided${m.passed_at ? ` ${fmt(m.passed_at)}` : ""}`;
    return m.effective_at ? `${decided}; starts ${fmt(m.effective_at)}` : `${decided}; no start date yet`;
  }
  return "Proposed";
}

/** Where a row stands. A row of several cases says the step they share, with its dates only when they share those
 *  too, or the steps they are at; each case's own standing is in the row's detail. */
export function measureStanding(m: UserMeasure): string {
  const cs = m.cases ?? [];
  if (cs.length < 2) return standingOf(m);
  const steps = ["proposal", "passed", "in_force"].filter((st) => cs.some((c) => c.stage === st));
  if (steps.length > 1) return steps.map((st, i) => (i ? STEP[st].toLowerCase() : STEP[st])).join(" and ");
  return cs.every((c) => c.passed_at === cs[0].passed_at && c.effective_at === cs[0].effective_at) ? standingOf(cs[0]) : STEP[steps[0]];
}

function rateText(rates: number[]): string {
  if (!rates.length) return "";
  if (rates.length <= 2) return rates.map((r) => `${r}%`).join(", ");
  return `${Math.min(...rates)}% to ${Math.max(...rates)}%`;
}

function where(m: UserMeasure): string {
  if (m.all_partners) return "All trading partners";
  return joinNames(m.countries.map(country)) || "Countries not stated";
}

type Meets = { text: string; how: string; goods: MeasureMatch["goods"] };

/** The reader's lanes the measure meets, the closest first, and how: lanes that differ only in the country are one
 *  line ("your auto parts from Mexico and Canada"). An alert gives the lanes without the measure's count of headings. */
export function meets(m: Pick<UserMeasure, "match" | "also"> & { n_headings?: number }, name: Name): Meets[] {
  const groups = new Map<string, { mt: MeasureMatch; partners: string[] }>();
  for (const mt of [m.match, ...m.also]) {
    const partner = mt.lane.side === "sell" ? mt.lane.dest : mt.lane.origin;
    const k = [mt.lane.good, mt.lane.side, mt.goods, mt.headings.join(",")].join("|");
    const g = groups.get(k) ?? { mt, partners: [] };
    if (partner && !g.partners.includes(partner)) g.partners.push(partner);
    groups.set(k, g);
  }
  return [...groups.values()].map(({ mt, partners }) => {
    const names = joinNames(partners.map(country));
    const text = `your ${name(mt.lane.good)}${mt.lane.side === "sell" ? ` to ${names}` : mt.lane.side === "compete" ? ", sold against imports" : names ? ` from ${names}` : ""}`;
    const hs = `HS ${joinNames(mt.headings)} ${mt.headings.length === 1 ? "is" : "are"}`;
    const how = mt.goods === "hs4" ? `${hs} on its list of goods`
      : mt.goods === "hs4_shared" ? `${hs} on the list of a document it shares with other measures`
      : mt.goods === "words" ? `named in words${m.n_headings == null ? ", not by an HS heading of yours" : m.n_headings === 1 ? "; your HS heading is not the one it lists" : m.n_headings ? `; your HS heading is not among the ${m.n_headings} it lists` : "; its documents list no HS heading"}`
      : `its documents state no goods: matched on ${names || "the country"} and the legal basis`;
    return { text, how, goods: mt.goods };
  });
}

/** The official date a row turns on: the next one ahead for a measure in process, or since when it is in force. With
 *  none ahead, a determination whose notice is awaited (due, never "passed"), then the last date that went by with no
 *  document since, drawn as no longer ahead. */
function When({ m }: { m: UserMeasure }) {
  const date = (iso: string) => {
    const [d, mon, y] = fmt(iso).split(" ");
    return <><span className="d">{d} {mon}</span><span className="y">{y}</span></>;
  };
  if (m.stage === "in_force") {
    // several cases: since the first of them was in force
    const since = [m.effective_at, ...(m.cases ?? []).map((c) => c.effective_at)].filter((x): x is string => !!x).sort()[0];
    return <div className="mrow-when"><span className="k">In force since</span>{since ? date(since) : <span className="n">date not read</span>}</div>;
  }
  if (m.next_date) return <div className="mrow-when ahead"><span className="k">{cap(nextWord(m, isRule(m)))}</span>{date(m.next_date)}</div>;
  if (m.due_date) return <div className="mrow-when due"><span className="k">{dueWord(m)}</span>{date(m.due_date)}<span className="n">{m.due_date_note ?? "no notice printed yet"}</span></div>;
  if (m.passed_date) return <div className="mrow-when none passed"><span className="k">{passedWord(m)}</span>{date(m.passed_date)}<span className="n">no document since</span></div>;
  return <div className="mrow-when none"><span className="k">Next date</span><span className="n">none set</span></div>;
}

/** One measure as a row of the ledger. Beside a side panel it is picked, not opened. */
export function MeasureRow({ m, name, picked, onPick, children }: { m: UserMeasure; name: Name; picked?: boolean; onPick?: () => void; children?: ReactNode }) {
  const tone = measureTone(m);
  const [first, ...more] = meets(m, name);
  const news = m.storylines[0];
  const doc = m.documents[0];
  return (
    <details className={`mrow tone-${tone}${onPick ? " pick" : ""}${onPick && picked ? " sel" : ""}`} open={onPick ? false : undefined}>
      <summary onClick={onPick ? (e) => { e.preventDefault(); onPick(); } : undefined} aria-current={onPick && picked ? "true" : undefined}>
        <When m={m} />
        <div className="mrow-main">
          <div className="upd-meta">
            <span className={`status ${tone}`}><Seal />{measureStanding(m)}</span>
            <StageRail at={AT[m.stage]} />
            <span>{m.instrument_label}</span>
            {m.cases && <span className="chip outline">{m.cases.length} cases · {joinNames(m.countries.map(country))}</span>}
            {m.rates.length > 0 && <span className="chip rate">{rateText(m.rates)}</span>}
          </div>
          <h4 className="mrow-title" title={m.title}>{middle(m.title)}</h4>
          <p className={`upd-you${first.goods === "hs4" || first.goods === "hs4_shared" ? "" : " quiet"}`}>
            <Hit /><span className="lbl">On</span>{first.text} <span className="upd-loose">· {first.how}</span>
            {more.length > 0 && <span className="upd-loose"> · also {joinNames(more.map((x) => x.text))}</span>}
          </p>
          {doc && (
            <p className="upd-official" title={doc.title}>
              <span className="lbl">Latest document</span>{fmt(doc.date)} <span className="muted">· {doc.source_label} ·</span> {doc.title}
            </p>
          )}
          {news ? (
            <p className="upd-latest" title={news.latest[0]?.title ?? undefined}>
              <span className="lbl">News</span>{m.reports.toLocaleString()} {plural(m.reports, "report")}, latest {fmt(news.last_seen.replace(" ", "T"))}
              {news.latest[0]?.title && <span className="muted"> · {news.latest[0].title}</span>}
            </p>
          ) : (
            <p className="upd-latest none"><span className="lbl">News</span><span className="muted">None about it in these reports</span></p>
          )}
          <span className="upd-open"><span className="closed">Documents and news</span><span className="opened">Close</span></span>
        </div>
      </summary>
      {!onPick && children}
    </details>
  );
}

/** A measure in full: how it meets the reader's trade, where it stands with the dates and the rate its documents
 *  give, the documents themselves, and the news about it. `card` gives what the page holds on one of its storylines
 *  for this reader (why it matters, what to check), when it holds anything. */
export function MeasureDetail({ m, name, card }: { m: UserMeasure; name: Name; card?: (sl: MeasureStoryline) => ReactNode }) {
  const lanes = meets(m, name);
  const loose = lanes.every((l) => l.goods === "words" || l.goods === "unstated");
  const inForce = m.stage === "in_force";
  const older = m.n_documents - m.documents.length;
  const due = dueText(m, true);
  const gone = passedText(m);
  // in a row of cases, a value a model read says whose it is
  const whose = m.cases ? (id: string) => {
    const c = m.cases!.find((x) => x.measure_id === id);
    return c ? `${caseName(c)[0].toLowerCase()}${caseName(c).slice(1)}` : null;
  } : undefined;
  return (
    <div className="upd-detail m-detail">
      <section role="group" aria-label="How it meets your trade">
        <h4>How it meets your trade</h4>
        <ul className="m-lanes">
          {lanes.map((l) => <li key={l.text + l.how}><Hit /><span><span className="semibold">{cap(l.text)}</span> <span className="muted">· {l.how}</span></span></li>)}
        </ul>
        {loose && <p className="small muted" style={{ marginTop: 8 }}>Not matched on an HS heading. Read the document for the goods it covers before you rely on this.</p>}
      </section>
      {m.cases && (
        <section role="group" aria-label="Cases on this product">
          <h4>{m.cases.length} cases on this product, one row</h4>
          <ul className="m-cases">
            {m.cases.map((c) => (
              <li key={c.measure_id}>
                <span>
                  <span className="semibold">{caseName(c)}</span>{" "}
                  <span className="muted">· {[standingOf(c), c.next_date ? `next: ${nextText(c)}` : "", dueText(c) ? `notice awaited: ${dueText(c)}` : "",
                    passedText(c) ? `date passed: ${passedText(c)}` : ""].filter(Boolean).join(" · ")}</span>
                  {c.landed?.text && <span className="small" style={{ display: "block" }}>{c.landed.text}</span>}
                </span>
                <Link to={exploreLink(c.title)} className="small">Its timeline</Link>
              </li>
            ))}
          </ul>
        </section>
      )}
      <section role="group" aria-label="Where the measure stands">
        <h4>Where it stands, from its documents</h4>
        <dl className="kv">
          <dt>Legal basis</dt><dd>{m.instrument_label}</dd>
          <dt>Applies to</dt><dd>{where(m)}</dd>
          <dt>Step reached</dt><dd>{measureStanding(m)}</dd>
          {!inForce && <><dt>Next official date</dt><dd>{nextText(m, isRule(m)) ?? "None set in its documents"}</dd></>}
          {due && <><dt>Notice awaited</dt><dd>{due}</dd></>}
          {gone && <><dt>Date passed</dt><dd>{gone}</dd></>}
          {(inForce || m.rates.length > 0) && <><dt>Rate</dt><dd>{m.rates.length ? m.rates.map((r) => `${r}%`).join(", ") : "Not read from its documents"}</dd></>}
          {m.landed?.text && <><dt>Announced, then decided</dt><dd><LandedFull landed={m.landed} /></dd></>}
          <dt>HS headings</dt>
          <dd>
            {m.n_headings ? `${m.headings.join(", ")}${m.n_headings > m.headings.length ? ` and ${m.n_headings - m.headings.length} more` : ""}` : "None listed in its own documents"}
            {m.n_headings_shared > 0 && <span className="muted">; {m.n_headings_shared}{m.n_headings ? " more" : ""} on documents it shares with other measures</span>}
          </dd>
          {inForce && (
            <>
              <dt>Latest CBP message</dt>
              <dd>
                {m.cbp ? <>{fmt(m.cbp.date)}: {m.cbp.url ? <a href={m.cbp.url} target="_blank" rel="noreferrer">{short(m.cbp.title)}</a> : short(m.cbp.title)}</> : "None for it in our archive"}
                {m.in_force_evidence && EVIDENCE[m.in_force_evidence] && <span className="small muted" style={{ display: "block" }}>{EVIDENCE[m.in_force_evidence]}</span>}
              </dd>
            </>
          )}
        </dl>
      </section>
      <NextQuestions
        asked={m.cases ? m.cases.map((c) => ({ key: c.measure_id, label: caseName(c), questions: c.questions })) : [{ key: m.measure_id, label: null, questions: m.questions }]}
        same={(n) => `The same for each of its ${n} cases.`} />
      <ModelValues read={m.read} full whose={whose} />
      <section role="group" aria-label="Official documents">
        <h4>Official documents, newest first ({m.documents.length} of {m.n_documents})</h4>
        <ul className="reports">
          {m.documents.map((d) => (
            <li key={`${d.date}${d.title}`}>
              <span className="when">{fmt(d.date)}</span>
              <span>{d.url ? <a href={d.url} target="_blank" rel="noreferrer" title={d.title}>{short(d.title)}</a> : short(d.title)} <span className="muted">· {d.source_label}</span></span>
            </li>
          ))}
        </ul>
        <p className="small" style={{ marginTop: 8 }}>
          <Link to={exploreLink(m.cases ? m.title.replace(/\s*\([^)]*\)$/, "") : m.title)}>
            {m.cases ? `The cases' whole timelines${older > 0 ? `, with ${older} older ${plural(older, "document")}` : ""}` : older > 0 ? `Its whole timeline, with ${older} older ${plural(older, "document")}` : "Its timeline in the official record"}
          </Link>
        </p>
      </section>
      <section role="group" aria-label="News about it">
        <h4>News about it</h4>
        {m.storylines.length === 0 && (
          <p className="muted">No report we hold is about this measure. It is listed because the official record has it: an official step often comes with no news before it.</p>
        )}
        {m.storylines.map((sl) => (
          <div key={sl.storyline} className="m-story">
            <p>
              <span className="semibold">{topicText(sl.title)}</span>{" "}
              <span className="muted">· {sl.reports.toLocaleString()} {plural(sl.reports, "report")} from {sl.sources_n} {plural(sl.sources_n, "source")}, latest {fmt(sl.last_seen.replace(" ", "T"))}</span>
            </p>
            <ul className="reports">
              {sl.latest.map((r) => (
                <li key={r.id}>
                  <span className="when">{stamp(r.crawl_time)}</span>
                  <span>{r.url ? <a href={r.url} target="_blank" rel="noreferrer">{r.title ?? r.url}</a> : r.title} <span className="muted">· {r.source}</span></span>
                </li>
              ))}
            </ul>
            {card?.(sl)}
          </div>
        ))}
        {m.n_storylines > m.storylines.length && <p className="small muted">And {m.n_storylines - m.storylines.length} more groups of reports about it.</p>}
        {m.storylines.length > 0 && <p className="small muted">Linked by rules, on what the reports themselves name: the measure, its legal basis, goods, a rate or a date. Check the documents before you act.</p>}
      </section>
    </div>
  );
}

const GROUPS = [
  { key: "in_process", id: "measures-process", title: "In official process", note: "Proposed or decided, not in force. The nearest official date first.",
    none: "No measure in process in the official record is on your goods." },
  { key: "in_force", id: "measures-force", title: "In force", note: "The most recently changed first.",
    none: "No measure in force in the official record is on your goods." },
] as const;

/** The reader's measures in two groups. `detail` is what a row opens to where there is no side panel. */
export function YourMeasures({ data, name, picked, onPick, detail }: {
  data: UserMeasures; name: Name; picked?: string | null; onPick?: (key: string) => void; detail: (m: UserMeasure) => ReactNode;
}) {
  return (
    <section className="stack measures" style={{ gap: 18 }} aria-label="Your measures" id="your-measures">
      <div className="section-head" style={{ padding: 0 }}>
        <h2 className="h2 lead-h">Your measures</h2>
        <span className="muted s15">
          Official US measures on your goods, read from the Federal Register, the White House, USTR, CBP and the USITC{data.as_of ? ` as of ${fmt(data.as_of)}` : ""}.
          Each is listed whether or not any news is about it.
        </span>
      </div>
      {GROUPS.map((g) => {
        const { items, total } = data[g.key];
        return (
          <section key={g.key} id={g.id} className={`stack tier-group mgroup ${g.key}`} style={{ gap: 10 }} aria-label={g.title}>
            <div className="section-head tier-head" style={{ padding: 0 }}>
              <i className="tier-mark" aria-hidden="true" />
              <h3 className="h2">{g.title}</h3>
              <span className="tier-count" aria-label={`${total} ${plural(total, "measure")}`}>{total}</span>
              <span className="muted s15">{g.note}</span>
            </div>
            {items.length > 0 ? (
              <ul className="ledger">
                {items.map((m) => (
                  <li key={m.measure_id} id={`upd-${measureKey(m.measure_id)}`}>
                    <MeasureRow m={m} name={name} picked={picked === measureKey(m.measure_id)} onPick={onPick ? () => onPick(measureKey(m.measure_id)) : undefined}>
                      {detail(m)}
                    </MeasureRow>
                  </li>
                ))}
              </ul>
            ) : <p className="ledger-none muted">{g.none}</p>}
            {total > items.length && <p className="small muted" style={{ margin: 0 }}>{total - items.length} more are not shown here.</p>}
          </section>
        );
      })}
    </section>
  );
}

/** A measure in one line of text, for the page copied into an email. */
export function measureText(m: UserMeasure, name: Name): string {
  const [first] = meets(m, name);
  const doc = m.documents[0];
  const q = firstRated(m.questions);
  return `- [Official: ${measureStanding(m).replace(/^./, (c) => c.toLowerCase())}] ${m.title} (${m.cases ? `${m.cases.length} cases, from ${joinNames(m.countries.map(country))}` : m.instrument_label}). On ${first.text}: ${first.how}.`
    + `${m.stage !== "in_force" && m.next_date ? ` Next official date: ${nextText(m, isRule(m))}.` : ""}`
    + `${dueText(m) ? ` Notice awaited: ${dueText(m)}.` : ""}${passedText(m) ? ` Date passed: ${passedText(m)}.` : ""}`
    + `${m.landed?.text ? ` ${m.landed.text}` : ""}`
    + `${q ? ` ${q2Text(q)}` : ""}`
    + `${doc ? ` Latest document: ${fmt(doc.date)}, ${doc.source_label}${doc.url ? `, ${doc.url}` : ""}.` : ""}`
    + ` ${m.reports ? `${m.reports} news ${plural(m.reports, "report")} about it` : "No news about it"}.`;
}
