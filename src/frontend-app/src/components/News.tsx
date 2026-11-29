import { useState } from "react";

import { api } from "../api";
import { fmt, utcTime } from "../format";
import { useAsync } from "../state";
import type { Odds, OddsBand, Profile, Story, StoryVerdict } from "../types";
import { LiveStrip, useLive } from "./Live";

const RELEVANCE = { direct: "Hits your trade", indirect: "Knock-on effect" } as const;
const NEXT: Record<string, string> = { proposal: "formally proposed", passed: "adopted", in_force: "in force" };
const BAND: Record<OddsBand, string> = {
  much_more: "Much more likely than usual", more: "More likely than usual", usual: "About as likely as usual",
  less: "Less likely than usual",
};
const NOW: Record<string, string> = { rumor: "rumoured", proposal: "proposed", passed: "adopted" };
const STAGES: Record<string, string> = { rumor: "rumoured measures", proposal: "proposals", passed: "adopted measures" };

/** "about 1 in 90": a rate as a count, which is read more accurately than a small percentage. */
export function oneIn(p: number): string {
  if (p >= 0.4) return `about ${Math.round(p * 10)} in 10`;
  const n = 1 / p;
  return `about 1 in ${n >= 20 ? Math.round(n / 10) * 10 : Math.round(n)}`;
}

/** One signal with the fact behind it, in the reader's words. */
function factorText(f: Odds["factors"][number], o: Odds): string {
  const x = o.facts;
  if (!x) return "";
  const next = NEXT[o.next] ?? o.next;
  switch (f.factor) {
    case "coverage":
      return `${x.last24h} ${x.last24h === 1 ? "report" : "reports"} in the last 24 hours (${x.prev24h} the day before)${f.up && x.last24h <= x.prev24h ? "; a typical storyline gets fewer" : ""}`;
    case "breadth":
      return `${x.reports} ${x.reports === 1 ? "report" : "reports"} from ${x.sources} ${x.sources === 1 ? "source" : "sources"} so far`;
    case "date":
      return x.effective_date ? `a date is given: ${fmt(x.effective_date)}` : "no date has been given";
    case "claimed":
      return x.claims_next
        ? `${x.claims_next === 1 ? "one report already says" : `${x.claims_next} reports already say`} it is ${next}${x.claim ? `: “${x.claim}”` : ""}`
        : `no report says it is ${next} yet`;
    case "age":
      return x.days_at_stage == null ? "" : `at this stage for ${x.days_at_stage < 1 ? "less than a day" : `${Math.round(x.days_at_stage)} ${Math.round(x.days_at_stage) === 1 ? "day" : "days"}`}${f.up ? "; most moves come early" : "; the longer one sits, the less often it moves"}`;
  }
}

/** How likely the next stage is, as a comparison that was checked: the band against the usual for the stage, what
 *  storylines given that band went on to do, and the signals behind it with their facts. No bare percentage: a month
 *  of data cannot check one. */
function OddsLine({ o }: { o: Odds }) {
  const next = NEXT[o.next] ?? o.next;
  // how much more or less often than usual, from what happened to storylines given this rating, not from the model
  const tr = o.track && o.track.n >= 30 ? o.track : null;
  const lift = tr && o.usual?.moved ? (tr.moved / tr.n) / (o.usual.moved / o.usual.n) : null;
  const round = (x: number) => (x >= 3 ? Math.round(x) : Math.round(x * 2) / 2);
  const times = lift == null || !tr?.moved ? "" : lift >= 1.5 ? `, about ${round(lift)}× as often as usual` : lift <= 1 / 1.5 ? `, about ${round(1 / lift)}× less often than usual` : ", about as often as usual";
  const why = o.factors.map((f) => ({ f, text: factorText(f, o) })).filter((w) => w.text);
  return (
    <div className="odds" role="group" aria-label="How likely the next step is">
      <p className="s15" style={{ margin: 0 }}>
        <span className={`odds-band ${o.band}`}>{BAND[o.band]}</span> to go from {NOW[o.stage] ?? o.stage} to {next} within a week
        {o.band_day_ago && o.band_day_ago !== o.band && <span className="muted"> · yesterday: {BAND[o.band_day_ago].toLowerCase()}</span>}
      </p>
      <p className="small muted" style={{ margin: 0 }}>
        Usually {oneIn(o.base)} {STAGES[o.stage] ?? "storylines at this stage"} move on within a week.
        {tr && ` Of ${tr.n} times we gave this rating to a storyline the model had not seen, it moved on ${tr.moved} ${tr.moved === 1 ? "time" : "times"}${tr.moved ? ` (${oneIn(tr.moved / tr.n)}${times})` : ""}.`}
      </p>
      {why.length > 0 && (
        <ul className="odds-why small" aria-label="Why">
          {why.map(({ f, text }) => (
            <li key={f.factor}>
              <span className={f.up ? "up" : "down"} aria-hidden>{f.up ? "↑" : "↓"}</span>
              <span className="sr-only">{f.up ? "Raises it: " : "Lowers it: "}</span>{text}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
/** For a storyline with no ladder to climb (a disruption): whether it is being written about more or less than
 *  yesterday. A fact, not a forecast: nothing in our data says how a disruption ends. */
function Activity({ a }: { a: { last24h: number; prev24h: number } }) {
  if (a.last24h + a.prev24h < 4) return null;
  const word = a.last24h >= 1.5 * a.prev24h ? "Picking up" : a.last24h <= a.prev24h / 1.5 ? "Quietening" : "Steady";
  return (
    <p className="s15" style={{ margin: 0 }}>
      <span className={`odds-band ${word === "Picking up" ? "more" : ""}`}>{word}</span>{" "}
      <span className="muted">{a.last24h} {a.last24h === 1 ? "report" : "reports"} in the last 24 hours, {a.prev24h} the day before</span>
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
      {s.storyline?.odds ? <OddsLine o={s.storyline.odds} /> : s.storyline?.activity && <Activity a={s.storyline.activity} />}
      {s.consider && s.consider.length > 0 && (
        <details>
          <summary className="s15 semibold">What a trader would look at</summary>
          <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>{s.consider.map((c) => <li key={c} className="s15">{c}</li>)}</ul>
        </details>
      )}
      {s.storyline && s.storyline.reports > 1 && (
        <p className="muted s15" style={{ margin: 0 }}>
          {s.storyline.reports} reports from {s.storyline.sources_n ?? s.storyline.sources.length} sources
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
