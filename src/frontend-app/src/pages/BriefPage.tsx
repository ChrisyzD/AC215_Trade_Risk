import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../api";
import { BigCheck, Down } from "../components/icons";
import { Suggestion } from "../components/Learn";
import { NewsForYou } from "../components/News";
import { HeroCard, RankedRow, SettledRow, WatchRow } from "../components/rows";
import { Loading, Problem } from "../components/Shell";
import { countWord, fmt, pct, plural } from "../format";
import { useApp, useAsync } from "../state";
import type { Brief, Profile, Summary } from "../types";
import { Onboarding } from "./Onboarding";

/** The home page: the news for this trade. The older duty-case data is one line under it, never a second page
 *  stitched on: its dates and percentages belong to another dataset. */
export function BriefPage() {
  const { profile } = useApp();
  if (!profile) return <Onboarding />;
  return (
    <>
      <h1 className="sr-only">News for your trade</h1>
      <NewsForYou profile={profile} />
      <DutyLine profile={profile} />
    </>
  );
}

/** One closed line on the US duty cases: how many of the cases we hold may relate to this trade, as of when the data
 *  ends, with the way in. No percentages here. */
function DutyLine({ profile }: { profile: Profile }) {
  const { asOf, link, meta } = useApp();
  const us = profile.home === "US" || profile.origins.some((o) => o.code === "US");
  const { data } = useAsync(() => (us ? api.brief(profile, asOf) : Promise.resolve(null)), [asOf, JSON.stringify(profile), us]);
  if (!us || !data) return null;
  const cases = [...data.changed, ...data.watching];
  return (
    <details className="fold">
      <summary>
        {cases.length
          ? `US duty cases: ${cases.length} of the ${meta.cases} we hold (to ${fmt(meta.data_ends)}) may relate to your goods. Older data, not today's.`
          : `US duty cases: none of the ${meta.cases} we hold (to ${fmt(meta.data_ends)}) matches your goods. Not a clearance.`}
      </summary>
      <p className="muted" style={{ margin: 0 }}>
        A separate, older dataset: US anti-dumping and countervailing duty cases from official notices, ending on{" "}
        {fmt(meta.data_ends)}. {cases.length ? "A match is by product family and country and may not be your supplier or your product." : "No match here does not mean your goods are outside a duty order."}
        {" "}Confirm AD/CVD scope with your broker.
      </p>
      {cases.length > 0 && <ul className="checks">{cases.slice(0, 6).map((c) => <li key={c.id}><Link to={link(`/measures/${c.id}`)}>{c.title}</Link></li>)}</ul>}
      <div className="row" style={{ gap: 10 }}>
        {cases.length > 0 && <Link to={link("/brief")} className="btn-outline">Open the duty-case view for your goods</Link>}
        <Link to={link("/explore?list=duty")} className="btn-outline">Browse all duty cases</Link>
      </div>
    </details>
  );
}

/** The duty cases that touch this trade, as of the date chosen: the older module's own page. */
export function DutyBriefPage() {
  const { profile } = useApp();
  if (!profile) return <Onboarding />;
  return <BriefFor profile={profile} />;
}

function BriefFor({ profile }: { profile: Profile }) {
  const { asOf } = useApp();
  const { data, error } = useAsync(() => api.brief(profile, asOf), [asOf, JSON.stringify(profile)]);
  return error ? <Problem message={error} />
    : !data ? <Loading label="Loading the duty cases for your goods" />
    : profile.created_week === data.week ? <FirstBrief b={data} profile={profile} />
    : <WeeklyBrief b={data} profile={profile} />;
}

export function ProfileChips({ profile, withRole = false }: { profile: Profile; withRole?: boolean }) {
  return (
    <>
      {withRole && <span className="chip">You are an {profile.role}</span>}
      {profile.products.length ? (
        profile.products.map((p) => <span key={p.label} className="chip">{cap(p.label)}{p.hs.length ? `, HS ${p.hs.join(", ")}` : ""}</span>)
      ) : (
        <span className="chip">All goods</span>
      )}
      {profile.origins.length ? <span className="chip">From {profile.origins.map((o) => o.name).join(", ")}</span> : <span className="chip">From any origin</span>}
      <span className="chip">Into {profile.home === "US" ? "the US" : profile.home}</span>
      {profile.order.date && <span className="chip flag">Next order {fmt(profile.order.date)}</span>}
      {profile.order.lead_weeks && <span className="chip flag">Lead time {profile.order.lead_weeks} weeks</span>}
    </>
  );
}

function cap(s: string) {
  return s ? s[0].toUpperCase() + s.slice(1) : s;
}

function Header({ b, profile, title, lede }: { b: Brief; profile: Profile; title: string; lede?: string }) {
  const { link } = useApp();
  return (
    <section className="stack" style={{ gap: 16, paddingTop: 16 }}>
      <div className="eyebrow">Monday brief · week of {fmt(b.week)}</div>
      <h1 className="h1">{title}</h1>
      {lede && <p className="lede">{lede}</p>}
      <div className="chips">
        <span className="muted" style={{ paddingRight: 4 }}>Filtered to</span>
        <ProfileChips profile={profile} />
        <Link to={link("/profile")} className="semibold" style={{ paddingLeft: 8 }}>Edit profile</Link>
      </div>
      <Suggestion />
    </section>
  );
}

function headline(n: number): string {
  if (n === 0) return "Nothing changed this week.";
  return `${countWord(n)} ${plural(n, "change")} this week ${n === 1 ? "touches" : "touch"} your orders.`;
}

function WeeklyBrief({ b, profile }: { b: Brief; profile: Profile }) {
  const n = b.changed.length;
  if (!n && !b.watching.length && !b.settled.length) return <NoMeasures profile={profile} />;
  if (n === 0) return <QuietBrief b={b} profile={profile} />;
  if (n >= 2) return <ManyBrief b={b} profile={profile} />;
  return (
    <>
      <Header b={b} profile={profile} title={headline(n)} />
      <section className="stack" style={{ gap: 14 }}>
        <div className="section-head">
          <h2 className="h2">Changed this week</h2>
          <span className="muted s15">1 measure</span>
        </div>
        <HeroCard s={b.changed[0]} />
      </section>
      <Watching items={b.watching} />
      <Settled items={b.settled} />
      <TrackNote b={b} />
    </>
  );
}

function Watching({ items }: { items: Summary[] }) {
  if (!items.length) return null;
  return (
    <section className="stack" style={{ gap: 14 }}>
      <div className="section-head" style={{ paddingTop: 8 }}>
        <h2 className="h2">Still watching</h2>
        <span className="muted s15">{items.length} {plural(items.length, "measure")}, unchanged since last Monday</span>
      </div>
      <ul className="list">
        {items.map((s) => <li key={s.id}><WatchRow s={s} /></li>)}
      </ul>
    </section>
  );
}

function Settled({ items, always = false }: { items: Summary[]; always?: boolean }) {
  if (!items.length && !always) return null;
  return (
    <section className="stack" style={{ gap: 14 }}>
      <div className="section-head" style={{ paddingTop: 8 }}>
        <h2 className="h2">Recently settled</h2>
        {items.length > 0 && <span className="muted s15">What happened to past warnings</span>}
      </div>
      {items.length ? (
        <ul className="list">{items.map((s) => <li key={s.id}><SettledRow s={s} /></li>)}</ul>
      ) : (
        <p className="muted" style={{ margin: 0, padding: "0 4px" }}>Nothing has settled in the last four weeks.</p>
      )}
    </section>
  );
}

function TrackNote({ b, first = false }: { b: Brief; first?: boolean }) {
  const { link } = useApp();
  if (!b.track_note) return null;
  return (
    <p className="muted s15" style={{ margin: 0, padding: "4px 4px 0" }}>
      {first ? "New to our numbers? " : ""}When we said {b.track_note.band}, it happened {pct(b.track_note.happened)} of the time.{" "}
      <Link to={link("/track-record#duty-cases")} className="semibold">See the track record</Link>
    </p>
  );
}

function QuietBrief({ b, profile }: { b: Brief; profile: Profile }) {
  const one = b.watching.length === 1;
  const next = b.quiet_next;
  return (
    <>
      <Header b={b} profile={profile} title="Nothing changed this week."
        lede={`No steps taken and no deadlines close on the ${one ? "one measure" : `${b.watching.length} measures`} that ${one ? "touches" : "touch"} you. That is good news.`} />
      <section className="hero quiet" style={{ border: 0, alignItems: "center", gap: "20px 32px", borderRadius: 28 }}>
        <BigCheck />
        <div className="stack" style={{ flex: "1 1 360px", minWidth: 0, gap: 4 }}>
          <h2 className="h2">You do not need to do anything this week.</h2>
          <p className="muted" style={{ margin: 0 }}>
            {next ? `The next thing we are waiting for is the ${next.label.toLowerCase()}${next.when.startsWith("Next, ") ? `, ${next.when.slice(6)}` : ""}. We will alert you when it lands.` : "We will alert you when something moves."}
          </p>
        </div>
      </section>
      <Watching items={b.watching} />
      <Settled items={b.settled} always />
      <TrackNote b={b} />
    </>
  );
}

function ManyBrief({ b, profile }: { b: Brief; profile: Profile }) {
  const [tab, setTab] = useState<"changed" | "watching" | "settled">("changed");
  const [good, setGood] = useState("");
  const [origin, setOrigin] = useState("");
  const keep = (s: Summary) =>
    (!good || s.touches.includes(good)) && (!origin || s.touches_origins.includes(origin));
  const lists = { changed: b.changed.filter(keep), watching: b.watching.filter(keep), settled: b.settled.filter(keep) };
  const shown = lists[tab];
  return (
    <>
      <Header b={b} profile={profile} title={headline(b.changed.length)}
        lede={`Ordered by what matters most to you, not by date.${b.watching.length ? ` ${countWord(b.watching.length)} more ${b.watching.length === 1 ? "is" : "are"} unchanged.` : ""}`} />
      <div className="row" style={{ alignItems: "center", gap: 8 }}>
        {(["changed", "watching", "settled"] as const).map((k) => (
          <button key={k} type="button" className="seg-btn" aria-pressed={tab === k} onClick={() => setTab(k)}>
            {{ changed: "Changed", watching: "Unchanged", settled: "Settled" }[k]} · {lists[k].length}
          </button>
        ))}
        <span className="grow" />
        {profile.products.length > 1 && (
          <label className="btn-ghost">
            <span className="sr-only">Goods</span>
            <select value={good} onChange={(e) => setGood(e.target.value)} style={{ border: 0, background: "transparent", color: "inherit", font: "inherit" }}>
              <option value="">All your goods</option>
              {profile.products.map((p) => <option key={p.label} value={p.label}>{p.label}</option>)}
            </select>
            <Down />
          </label>
        )}
        {profile.origins.length > 1 && (
          <label className="btn-ghost">
            <span className="sr-only">Origins</span>
            <select value={origin} onChange={(e) => setOrigin(e.target.value)} style={{ border: 0, background: "transparent", color: "inherit", font: "inherit" }}>
              <option value="">All your origins</option>
              {profile.origins.map((o) => <option key={o.code} value={o.code}>{o.name}</option>)}
            </select>
            <Down />
          </label>
        )}
      </div>
      {tab === "changed" && (
        <ol className="ranked">{shown.map((s, i) => <RankedRow key={s.id} s={s} i={i} />)}</ol>
      )}
      {tab === "watching" && (shown.length ? <ul className="list">{shown.map((s) => <li key={s.id}><WatchRow s={s} /></li>)}</ul> : <p className="muted">Nothing unchanged.</p>)}
      {tab === "settled" && (shown.length ? <ul className="list">{shown.map((s) => <li key={s.id}><SettledRow s={s} /></li>)}</ul> : <p className="muted">Nothing has settled in the last four weeks.</p>)}
      <TrackNote b={b} />
    </>
  );
}

function FirstBrief({ b, profile }: { b: Brief; profile: Profile }) {
  const { link } = useApp();
  const all = [...b.changed, ...b.watching];
  const n = all.length;
  if (!n) return <NoMeasures profile={profile} />;
  return (
    <>
      <section className="stack" style={{ gap: 16, paddingTop: 16 }}>
        <div className="eyebrow">Your first brief · {fmt(b.week)}</div>
        <h1 className="h1">{`${countWord(n)} ${plural(n, "measure")} ${n === 1 ? "touches" : "touch"} what you import.`}</h1>
        <p className="lede">This is where it stands today. From next Monday, this page leads with what changed.</p>
      </section>
      <section className="card" style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: "12px 24px", padding: "20px 28px" }}>
        <div className="stack" style={{ gap: 8 }}>
          <div className="eyebrow">What we understood</div>
          <div className="chips"><ProfileChips profile={profile} withRole /></div>
        </div>
        <Link to={link("/profile")} className="btn-outline">Correct anything</Link>
      </section>
      {n > 0 && (
        <section className="stack" style={{ gap: 14 }}>
          <div className="section-head">
            <h2 className="h2">Where things stand</h2>
            <span className="muted s15">{n} {plural(n, "measure")}</span>
          </div>
          <HeroCard s={all[0]} first />
          {n > 1 && <ul className="list">{all.slice(1).map((s) => <li key={s.id}><WatchRow s={s} /></li>)}</ul>}
        </section>
      )}
      <Settled items={b.settled} />
      <TrackNote b={b} first />
    </>
  );
}

/** No duty case touches this trade. */
function NoMeasures({ profile }: { profile: Profile }) {
  const { link, meta } = useApp();
  return (
    <section className="stack" style={{ gap: 12, paddingTop: 8 }}>
      <h1 className="h1">No US duty case we hold matches your goods.</h1>
      <p className="lede">
        {meta.cases} cases, to {fmt(meta.data_ends)}.{profile.home !== "US" ? " These are US measures only." : ""} Not a clearance:
        confirm AD/CVD scope with your broker.
      </p>
      <div className="row" style={{ gap: 10 }}>
        <Link to={link("/profile")} className="btn-outline">Change your trade</Link>
        <Link to={link("/explore?list=duty")} className="btn-outline">Browse all duty cases</Link>
      </div>
    </section>
  );
}
