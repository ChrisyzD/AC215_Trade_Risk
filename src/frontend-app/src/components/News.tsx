import { useState } from "react";

import { api } from "../api";
import { useAsync } from "../state";
import type { Profile, Story, StoryVerdict } from "../types";

const RELEVANCE = { direct: "Hits your trade", indirect: "Knock-on effect" } as const;
const VERDICTS: { v: StoryVerdict; label: string }[] = [
  { v: "useful", label: "Useful" },
  { v: "not_relevant", label: "Not relevant" },
  { v: "already_knew", label: "Already knew" },
];

/** Recent GDELT stories the fine-tuned model judged to matter to this user, with why, and a way to say it was wrong. */
export function NewsForYou({ profile }: { profile: Profile }) {
  const { data, error, loading } = useAsync(() => api.stories(profile), [JSON.stringify(profile)]);
  if (error) return null;   // the news is extra: the brief stands without it
  return (
    <section className="stack" style={{ gap: 14 }} aria-label="From the news">
      <div className="section-head" style={{ paddingTop: 8 }}>
        <h2 className="h2">From the news, for you</h2>
        {data && (
          <span className="muted s15">
            {data.method === "tuned" ? `${data.checked} recent stories checked against your goods and routes` : "Closest stories by goods and countries"}
          </span>
        )}
      </div>
      {loading && !data && <p className="muted" style={{ margin: 0 }}>Reading the latest stories for you…</p>}
      {data && !data.items.length && (
        <p className="muted" style={{ margin: 0, padding: "0 4px" }}>No recent story touches your goods or routes.</p>
      )}
      {data && data.items.length > 0 && (
        <ul className="list">{data.items.map((s) => <li key={s.id}><StoryRow s={s} profile={profile} /></li>)}</ul>
      )}
      {data?.note && <p className="muted s15" style={{ margin: 0 }}>{data.note}</p>}
    </section>
  );
}

function StoryRow({ s, profile }: { s: Story; profile: Profile }) {
  const [sent, setSent] = useState<StoryVerdict | null>(null);
  const send = (v: StoryVerdict) => {
    setSent(v);
    api.storyFeedback(profile, s, v).catch(() => setSent(null));
  };
  return (
    <article className="stack" style={{ gap: 8, padding: "14px 4px" }}>
      <div className="chips">
        {s.relevance && s.relevance !== "none" && (
          <span className={`chip ${s.relevance === "direct" ? "flag" : "outline"}`}>{RELEVANCE[s.relevance]}</span>
        )}
        {s.urgency === "high" && <span className="chip ink">Act soon</span>}
        {s.stage && <span className="chip inset">{s.stage}</span>}
        <span className="muted s15">{s.source} · {s.crawl_time.slice(0, 16).replace("T", " ")} UTC</span>
      </div>
      <a href={s.url} target="_blank" rel="noreferrer" className="semibold">{s.title || s.summary}</a>
      {s.why ? <p style={{ margin: 0 }}>{s.why}</p> : <p className="muted" style={{ margin: 0 }}>{s.summary}</p>}
      {s.touches && <p className="muted s15" style={{ margin: 0 }}>Touches {s.touches}</p>}
      {s.storyline && s.storyline.reports > 1 && (
        <p className="muted s15" style={{ margin: 0 }}>
          {s.storyline.reports} reports from {s.storyline.sources.length} sources
          {s.storyline.events.some((e) => e.stage) && ` · ${s.storyline.events.map((e) => e.stage).filter(Boolean).join(" → ")}`}
        </p>
      )}
      <div className="chips" role="group" aria-label="Was this useful?">
        {sent ? (
          <span className="muted s15">Thanks. We use this to get better at what matters to you.</span>
        ) : (
          VERDICTS.map(({ v, label }) => (
            <button key={v} type="button" className="chip btn" onClick={() => send(v)}>{label}</button>
          ))
        )}
      </div>
    </article>
  );
}
