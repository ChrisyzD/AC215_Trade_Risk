import { useState } from "react";

import { api } from "../api";
import { utcTime } from "../format";
import { useAsync } from "../state";
import type { Profile, Story, StoryVerdict } from "../types";
import { LiveStrip, useLive } from "./Live";

const RELEVANCE = { direct: "Hits your trade", indirect: "Knock-on effect" } as const;
const NEXT: Record<string, string> = { proposal: "formally proposed", passed: "adopted", in_force: "in force" };
const DRIVER: Record<string, string> = {
  higher_claimed: "a report already says it moved", date_within_14d: "a date within two weeks was given",
  date_stated: "a date was given", log_last24h: "more reports today", growth: "reports picking up", log_sources: "more sources",
};

function horizon(days: number): string {
  return days % 7 === 0 ? `${days / 7} weeks` : `${days} days`;
}

/** The storyline's odds, prediction-market style: the level, the move since yesterday, and why it moved. */
function Odds({ o }: { o: NonNullable<Story["storyline"]["odds"]> }) {
  const pct = (x: number) => `${Math.round(x * 100)}%`;
  const move = o.p_day_ago == null ? 0 : Math.round((o.p - o.p_day_ago) * 100);
  const why = o.drivers.map((d) => DRIVER[d]).filter(Boolean);
  return (
    <p className="s15" style={{ margin: 0 }}>
      <b>{pct(o.p)}</b> chance it is {NEXT[o.next] ?? o.next} within {horizon(o.days)}
      {move !== 0 && <span className="muted"> ({move > 0 ? "up" : "down"} {Math.abs(move)} points since yesterday{why.length ? `: ${why.join(", ")}` : ""})</span>}
      <span className="muted"> · typical for this stage: {pct(o.base)}</span>
    </p>
  );
}
const VERDICTS: { v: StoryVerdict; label: string }[] = [
  { v: "useful", label: "Useful" },
  { v: "not_relevant", label: "Not relevant" },
  { v: "already_knew", label: "Already knew" },
];

/** Recent GDELT stories the fine-tuned model judged to matter to this user, with why, and a way to say it was wrong. */
export function NewsForYou({ profile }: { profile: Profile }) {
  const { live, now, settled } = useLive(profile);
  // The stories are asked for once the feed's state is known (or its request has failed), and again when a new
  // batch arrives; the list stays on screen while it loads. Waiting for the feed avoids asking twice on first load,
  // which would send every shortlisted story to the model twice before either answer is cached.
  const newest = live?.latest?.batch ?? null;
  const { data, error, loading } = useAsync(
    () => (settled ? api.stories(profile) : new Promise<never>(() => {})), [JSON.stringify(profile), newest, settled]);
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
      <LiveStrip live={live} now={now} />
      {loading && !data && <p className="muted" style={{ margin: 0 }}>Reading the latest stories for you…</p>}
      {data && !data.items.length && (
        <p className="muted" style={{ margin: 0, padding: "0 4px" }}>No recent story touches your goods or routes.</p>
      )}
      {data && data.items.length > 0 && (
        <ul className="list">{data.items.map((s) => <li key={s.id}><StoryRow s={s} profile={profile} newest={newest} /></li>)}</ul>
      )}
      {data?.note && <p className="muted s15" style={{ margin: 0 }}>{data.note}</p>}
    </section>
  );
}

function StoryRow({ s, profile, newest }: { s: Story; profile: Profile; newest: string | null }) {
  // the storyline got a report in the newest batch
  const fresh = newest != null && s.storyline != null && Date.parse(s.storyline.last_seen.replace(" ", "T")) >= Date.parse(newest);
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
        {fresh && <span className="chip outline">Updated {utcTime(newest)}</span>}
        {s.stage && <span className="chip inset">{s.stage}</span>}
        <span className="muted s15">{s.source} · {s.crawl_time.slice(0, 16).replace("T", " ")} UTC</span>
      </div>
      <a href={s.url} target="_blank" rel="noreferrer" className="semibold">{s.title || s.summary}</a>
      {s.why ? <p style={{ margin: 0 }}>{s.why}</p> : <p className="muted" style={{ margin: 0 }}>{s.summary}</p>}
      {s.touches && <p className="muted s15" style={{ margin: 0 }}>Touches {s.touches}</p>}
      {s.storyline?.odds && <Odds o={s.storyline.odds} />}
      {s.consider && s.consider.length > 0 && (
        <details>
          <summary className="s15 semibold">What a trader would look at</summary>
          <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>{s.consider.map((c) => <li key={c} className="s15">{c}</li>)}</ul>
        </details>
      )}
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
