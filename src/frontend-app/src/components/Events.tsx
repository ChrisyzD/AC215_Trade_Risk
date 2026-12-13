import { useState } from "react";

import { api } from "../api";
import { plural, stamp } from "../format";
import { useAsync } from "../state";
import type { EventSummary, Story } from "../types";

/* The parts of a news card that are about its event (milestone 5): the event's representative and supporting
 * articles, the storyline it belongs to with its summary and timeline, and the stories no event holds ("other
 * relevant news"). News.tsx places them in its rows and detail; nothing here changes how a card is chosen. */

const PAGE = 5;

const STAGE: Record<string, string> = {
  rumor: "rumoured", threatened: "threatened", proposal: "proposed", passed: "adopted", in_force: "in force",
  suspended_or_lifted: "suspended or lifted", ongoing: "ongoing", resolved: "resolved", started: "started",
};

function stageWord(s: string | null | undefined): string {
  return s ? STAGE[s] ?? s.replace(/_/g, " ") : "";
}

/** A part of the detail, the way News.tsx folds its own: open as a section in a row, folded beside the list. */
function Part({ brief, open, title, children }: { brief?: boolean; open?: boolean; title: React.ReactNode; children: React.ReactNode }) {
  if (!brief) return <section><h4>{title}</h4>{children}</section>;
  return <details className="fold" open={open}><summary><h4>{title}</h4></summary>{children}</details>;
}

/** The event's own line on a card: what happened, as its representative report says; nothing when the title
 *  already says all of it. */
export function eventDeck(s: Story): string | null {
  const d = s.event?.description?.trim();
  if (!d) return null;
  const title = (s.storyline.topic ?? "").replace(/ \([^)]*\)$/, "");
  return d.replace(/\.$/, "") === title ? null : d;
}

/** The article that stands for the event, and every article with a mention in it, five to a page. */
export function EventArticles({ s, brief }: { s: Story; brief?: boolean }) {
  const e = s.event;
  const [page, setPage] = useState(0);
  if (!e) return null;
  const lead = s.storyline.lead ?? s;
  const all = [{ id: lead.id, title: lead.title, source: lead.source, url: lead.url, crawl_time: lead.crawl_time as string | undefined, primary: true }, ...s.similar];
  const pages = Math.max(1, Math.ceil(all.length / PAGE));
  const at = Math.min(page, pages - 1);
  const listed = all.slice(at * PAGE, at * PAGE + PAGE);
  const more = e.supporting_n - all.length;
  return (
    <Part brief={brief} open title={<>Supporting articles ({e.supporting_n.toLocaleString()})</>}>
      <p className="small" style={{ margin: "0 0 8px" }}>
        <span className="muted">Representative report: </span>
        <a href={lead.url} target="_blank" rel="noreferrer">{lead.title}</a> <span className="muted">· {lead.source}{lead.crawl_time ? ` · ${stamp(String(lead.crawl_time))}` : ""}</span>
        {e.best_match !== lead.id && <span className="muted"> · the report matched to your trade is “{s.title}” ({s.source})</span>}
      </p>
      <ul className="reports" aria-label="Supporting articles">
        {listed.map((r) => (
          <li key={r.id}>
            <span className="when">{r.crawl_time ? stamp(r.crawl_time) : ""}</span>
            <span>
              <a href={r.url} target="_blank" rel="noreferrer">{r.title}</a> <span className="muted">· {r.source}</span>
              {r.id === lead.id && <span className="muted"> · representative</span>}
              {r.primary === false && <span className="muted"> · mentions it in passing</span>}
            </span>
          </li>
        ))}
      </ul>
      {pages > 1 && (
        <div className="row" style={{ gap: 10, marginTop: 8, alignItems: "center" }} role="group" aria-label="Pages of supporting articles">
          <button type="button" className="linkish small" disabled={at === 0} onClick={() => setPage(at - 1)}>Previous</button>
          <span className="small muted">Page {at + 1} of {pages}</span>
          <button type="button" className="linkish small" disabled={at >= pages - 1} onClick={() => setPage(at + 1)}>Next</button>
        </div>
      )}
      <p className="small muted" style={{ marginTop: 6 }}>
        {e.primary.toLocaleString()} {plural(e.primary, "article is", "articles are")} mainly about this event
        {e.secondary ? `; ${e.secondary.toLocaleString()} mention it beside another` : ""}. Each article is counted once.
        {more > 0 ? ` The ${all.length} newest are listed.` : ""}
        {e.persistent && e.first_seen ? ` Followed since ${stamp(e.first_seen)}${e.lifecycle === "resolved" ? "; reported resolved" : ""}.` : ""}
      </p>
      {(e.history_n ?? 0) > 0 && (
        <>
          <p className="small muted" style={{ margin: "10px 0 4px" }}>Earlier reports on this event, before the days shown ({e.history_n}):</p>
          <ul className="reports" aria-label="Earlier reports">
            {(e.history ?? []).slice(0, PAGE).map((r) => (
              <li key={r.id}>
                <span className="when">{r.crawl_time ? stamp(r.crawl_time) : ""}</span>
                <span><a href={r.url} target="_blank" rel="noreferrer">{r.title}</a> <span className="muted">· {r.source}</span></span>
              </li>
            ))}
          </ul>
        </>
      )}
    </Part>
  );
}

/** The events linked to this one most closely (at most five, oldest first, this one marked), a summary of them that
 *  cites its events and reports, and the events its reports mention only in passing. Not the whole storyline: chains
 *  of links can make one of a hundred events. */
export function EventStoryline({ s, brief }: { s: Story; brief?: boolean }) {
  const e = s.event;
  const sl = s.storyline;
  const { data, loading } = useAsync<EventSummary | null>(
    () => (e ? api.eventSummary(e.id).catch(() => null) : Promise.resolve(null)), [e?.id]);
  if (!e) return null;
  const events = sl.events ?? [];
  const related = new Set(e.related);
  const linked = e.related_total ?? e.related.length;
  const total = sl.events_total ?? events.length;
  return (
    <Part brief={brief} open title={linked ? `Related events (${e.related.length}${linked > e.related.length ? ` of ${linked}` : ""})` : "Related events"}>
      {data?.method === "llm" && data.sentences.length > 0 && (
        <div className="stack" style={{ gap: 6, marginBottom: 10 }}>
          <p style={{ margin: 0 }}>
            {data.sentences.map((x, i) => (
              <span key={i}>
                {x.text}{" "}
                {x.cites.filter((c) => c.url).slice(0, 3).map((c, k) => (
                  <span key={k}>{k ? " " : ""}<a href={c.url!} target="_blank" rel="noreferrer" className="small" title={c.title}>[{c.kind === "event" ? "event" : c.source ?? "report"}]</a></span>
                ))}
                {" "}
              </span>
            ))}
          </p>
          <p className="small muted" style={{ margin: 0 }}>
            AI-assisted summary of this event{data.events > 1 ? ` and the ${data.events - 1} linked ${plural(data.events - 1, "event")} below` : ""}, written from their reports' descriptions; each sentence links what it rests on. Linked events are similar developments, not causes of one another. Check the reports before you act.
          </p>
        </div>
      )}
      {!linked ? (
        <p className="small muted" style={{ margin: "0 0 8px" }}>No other event is linked to this one yet.</p>
      ) : (
        <>
          {!(data?.method === "llm") && (
            <p className="small muted" style={{ margin: "0 0 8px" }}>
              {loading ? "Summarising…" : `The ${e.related.length} closest linked ${plural(e.related.length, "event")}, in time order (no AI summary yet):`}
            </p>
          )}
          <ol className="reports" aria-label="This event and its closest linked events, oldest first">
            {events.map((x) => {
              const me = x.event_id === e.id;
              return (
                <li key={x.event_id} aria-current={me ? "true" : undefined}>
                  <span className="when">{stamp(x.first_seen)}</span>
                  <span>
                    {me ? <strong>This event</strong> : related.has(x.event_id) ? <span className="muted">Linked</span> : null}
                    {(me || related.has(x.event_id)) && " · "}
                    {x.url ? <a href={x.url} target="_blank" rel="noreferrer">{x.description || x.title}</a> : (x.description || x.title)}
                    <span className="muted"> · {x.reports} {plural(x.reports, "report")}{x.stage ? ` · ${stageWord(x.stage)}` : ""}</span>
                  </span>
                </li>
              );
            })}
          </ol>
          {total > events.length && (
            <p className="small muted" style={{ marginTop: 6 }}>Linked in turn to others: {total.toLocaleString()} events in all. Only the closest are shown.</p>
          )}
        </>
      )}
      {e.also_mentioned.length > 0 && (
        <>
          <p className="small muted" style={{ margin: "12px 0 4px" }}>These reports also mention, in passing:</p>
          <ul className="reports">
            {e.also_mentioned.map((x) => (
              <li key={x.event_id}>
                <span className="when">{x.reports} {plural(x.reports, "report")}</span>
                <span>{x.url ? <a href={x.url} target="_blank" rel="noreferrer">{x.description || x.title}</a> : (x.description || x.title)}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </Part>
  );
}

type Kind = "all" | "policy" | "disruption";

/** Stories no event holds, judged and ranked like the cards above, folded under them with a filter by kind. */
export function OtherNews({ items, render }: { items: Story[]; render: (s: Story) => React.ReactNode }) {
  const [kind, setKind] = useState<Kind>("all");
  if (!items.length) return null;
  const n = (k: Kind) => (k === "all" ? items.length : items.filter((s) => s.category === k).length);
  const listed = kind === "all" ? items : items.filter((s) => s.category === kind);
  return (
    <details className="stack other-news" style={{ gap: 10 }}>
      <summary>
        <span className="section-head" style={{ padding: 0, display: "inline-flex", gap: 10, alignItems: "baseline" }}>
          <h2 className="h2" style={{ display: "inline" }}>Other relevant news</h2>
          <span className="tier-count">{items.length}</span>
          <span className="muted s15">Single reports not yet part of an event</span>
        </span>
      </summary>
      <div className="row" role="group" aria-label="Kind of news" style={{ gap: 6, margin: "10px 0" }}>
        {([["all", "All"], ["policy", "Policy"], ["disruption", "Disruption"]] as const).map(([k, label]) => (
          <button key={k} type="button" className="seg-btn" aria-pressed={kind === k} disabled={!n(k)} onClick={() => setKind(k)}>
            {label} ({n(k)})
          </button>
        ))}
      </div>
      <ul className="updates">
        {listed.map((s) => <li key={s.id}>{render(s)}</li>)}
      </ul>
    </details>
  );
}
