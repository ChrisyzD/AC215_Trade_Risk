import { useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api } from "../api";
import { country, fmt, plural } from "../format";
import { useAsync } from "../state";
import type { OfficialEvent, OfficialList, OfficialMeasure, OfficialStage } from "../types";
import { Loading, Problem } from "./Shell";
import { StageRail } from "./visual";

const STAGES: [OfficialStage | "", string][] = [["", "All"], ["proposal", "Proposed"], ["passed", "Decided"], ["in_force", "In force"]];
const EVENT: Record<string, string> = {
  proposal: "Proposed", passed: "Decided", in_force: "In force", ended: "Ended", procedural: "Step", scheduled: "Ahead",
};
const NEXT: Record<string, string> = {
  scheduled_effective: "duties start", scheduled_end: "duties end", comments_close: "comments close", itc_vote: "ITC vote",
};
const EVIDENCE: Record<string, string> = {
  cbp: "CBP's own notices confirm the duties are collected.",
  text: "The start date is the signed text's; no CBP notice for it is in our archive yet.",
  order: "In force from Commerce's order.",
  rule: "In force from the rule's effective date.",
};

function where(m: OfficialMeasure): string {
  if (m.all_partners) return "All trading partners";
  return m.countries.map(country).join(", ") || "Countries not stated";
}

/** Where a measure stands, in one line, from official documents only. */
export function standing(m: OfficialMeasure): string {
  if (m.status === "ended" && m.ended_at) return `Ended ${fmt(m.ended_at)}`;
  if (m.stage === "in_force" && m.in_force_at) return `In force since ${fmt(m.in_force_at)}`;
  if (m.stage === "passed" && m.passed_at)
    return m.effective_at ? `Decided ${fmt(m.passed_at)}; starts ${fmt(m.effective_at)}` : `Decided ${fmt(m.passed_at)}`;
  const since = m.proposed_at ?? m.first_seen_at;
  return since ? `Proposed ${fmt(since)}` : "Proposed";
}

/** One dated document on a measure's line: the dot takes the colour of the stage the document brought. */
function Event({ e }: { e: OfficialEvent }) {
  return (
    <li className={`timeline-row st-${e.stage ?? "procedural"}`}>
      <span className="timeline-date">{fmt(e.date)}</span>
      <span className="timeline-what">
        <span className="timeline-step">{EVENT[e.stage ?? ""] ?? "Step"}</span>
        {e.url ? <a href={e.url} target="_blank" rel="noreferrer">{e.title}</a> : <span>{e.title}</span>}
        <span className="small muted">{e.source_label}{e.note ? ` · ${e.note}` : ""}</span>
      </span>
    </li>
  );
}

/** How far along the four steps an official measure is: the record starts at "proposed", never at a rumour. */
const AT: Record<string, number> = { proposal: 1, passed: 2, in_force: 3 };

function Item({ m }: { m: OfficialMeasure }) {
  const next = m.next_date && m.next_date_kind ? `Next: ${NEXT[m.next_date_kind] ?? m.next_date_kind} ${fmt(m.next_date)}` : null;
  return (
    <article className="measure-item" aria-label={m.title}>
      <div className="chips">
        <span className={`status ${m.status !== "active" ? "info" : m.stage === "in_force" ? "act" : m.stage === "passed" ? "soon" : "watch"}`}><i aria-hidden />{standing(m)}</span>
        {m.status === "active" && AT[m.stage] != null && <StageRail at={AT[m.stage]} />}
        <span className="chip inset">{m.instrument_label}</span>
        {m.rates.length > 0 && <span className="chip rate">{m.rates.slice(0, 3).map((r) => `${r}%`).join(", ")}</span>}
      </div>
      <h3 className="h3">{m.title}</h3>
      <div className="small muted">
        {where(m)}
        {next ? ` · ${next}` : ""}
        {m.stage === "in_force" && m.in_force_evidence ? ` · ${EVIDENCE[m.in_force_evidence] ?? ""}` : ""}
      </div>
      <details>
        <summary className="small">Timeline: {m.timeline.length} {plural(m.timeline.length, "entry", "entries")}</summary>
        <ol className="timeline">{m.timeline.map((e, i) => <Event key={`${e.doc_id}-${i}`} e={e} />)}</ol>
      </details>
    </article>
  );
}

function coverageLine(r: OfficialList): string {
  const csms = r.coverage?.csms as { from?: string } | undefined;
  const parts = [r.built_at ? `Rebuilt ${fmt(r.built_at)}, ${r.built_at.slice(11, 16)} UTC.` : ""];
  if (csms?.from) parts.push(`CBP messages since ${fmt(csms.from)} (CBP's feed keeps only the last 100, so older ones are not in it).`);
  return parts.filter(Boolean).join(" ");
}

/** US measures from 2025 on, read from the official documents: each a dated, linked timeline. */
export function OfficialRecord() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const instrument = params.get("instrument") ?? "";
  const origin = params.get("country") ?? "";
  const stage = (params.get("stage") ?? "") as OfficialStage | "";
  // active by default; "ended" or "all" in the address when chosen
  const status: "active" | "ended" | "" = params.get("status") === "all" ? "" : params.get("status") === "ended" ? "ended" : "active";
  const [text, setText] = useState(q);
  const [limit, setLimit] = useState(30);

  const set = (k: string, v: string) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v);
    else next.delete(k);
    setParams(next, { replace: true });
    setLimit(30);
  };
  const res = useAsync<OfficialList>(
    () => api.official({ q, instrument, country: origin, stage, status, limit }),
    [q, instrument, origin, stage, status, limit],
  );
  const r = res.data;

  return (
    <>
      <section className="stack" style={{ gap: 16, paddingTop: 16 }}>
        <div className="eyebrow">Explore</div>
        <h1 className="h1">US trade measures, 2025 to today.</h1>
        <p className="lede">
          Read from the official record only: the Federal Register, the White House, CBP's messages to importers and the
          USITC. Each step is dated and links to the document. Rebuilt every hour.
        </p>
      </section>
      <form className="form" role="search" onSubmit={(e) => { e.preventDefault(); set("q", text.trim()); }}>
        <div className="field">
          <label htmlFor="official-q">Words in the title</label>
          <div className="row" style={{ gap: 10 }}>
            <input id="official-q" className="input grow" style={{ flex: "1 1 320px" }} value={text}
              onChange={(e) => setText(e.target.value)} placeholder="polysilicon, Canada, steel fencing" />
            <button type="submit" className="btn-hero">Search</button>
            {q && <button type="button" className="btn-outline" onClick={() => { setText(""); set("q", ""); }}>Clear</button>}
          </div>
        </div>
        <div className="row" style={{ gap: 12, alignItems: "flex-end" }}>
          <div className="field" style={{ flex: "1 1 220px" }}>
            <label htmlFor="official-instrument" className="small">Legal basis</label>
            <select id="official-instrument" className="input sm" value={instrument} onChange={(e) => set("instrument", e.target.value)}>
              <option value="">Any</option>
              {Object.entries(r?.labels ?? {}).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </select>
          </div>
          <div className="field" style={{ flex: "1 1 180px" }}>
            <label htmlFor="official-country" className="small">Country</label>
            <select id="official-country" className="input sm" value={origin} onChange={(e) => set("country", e.target.value)}>
              <option value="">Any</option>
              {[...(r?.facets.countries ?? [])].sort((a, b) => country(a).localeCompare(country(b))).map((c) => (
                <option key={c} value={c}>{country(c)}</option>
              ))}
            </select>
          </div>
          <div className="row" role="group" aria-label="Stage" style={{ gap: 6 }}>
            {STAGES.map(([k, label]) => (
              <button key={k || "all"} type="button" className="seg-btn" aria-pressed={stage === k} onClick={() => set("stage", k)}>{label}</button>
            ))}
          </div>
          <div className="row" role="group" aria-label="Active or ended" style={{ gap: 6 }}>
            {([["active", "Active"], ["ended", "Ended"], ["", "Both"]] as const).map(([k, label]) => (
              <button key={k || "both"} type="button" className="seg-btn" aria-pressed={status === k}
                onClick={() => set("status", k === "active" ? "" : k === "ended" ? "ended" : "all")}>{label}</button>
            ))}
          </div>
        </div>
      </form>
      {res.error && <Problem message={res.error} />}
      {!r && !res.error && <Loading label="Reading the record" />}
      {r && r.source === "none" && (
        <p className="muted">The official record has not been built on this server yet (registry official-build).</p>
      )}
      {r && r.source === "official" && (
        <section className="stack" style={{ gap: 14 }}>
          <div className="section-head">
            <h2 className="h2">{r.total} {plural(r.total, "measure")}</h2>
            <span className="muted s15">{coverageLine(r)}</span>
          </div>
          {r.items.length > 0 ? (
            <ul className="list">{r.items.map((m) => <li key={m.measure_id}><Item m={m} /></li>)}</ul>
          ) : (
            <p className="muted">Nothing matches. Try fewer words, or another legal basis.</p>
          )}
          {r.total > r.items.length && (
            <button type="button" className="btn-outline" style={{ alignSelf: "flex-start" }} onClick={() => setLimit(limit + 30)}>Show more</button>
          )}
        </section>
      )}
    </>
  );
}
