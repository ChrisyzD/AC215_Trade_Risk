import { Link, useParams } from "react-router-dom";

import { api } from "../api";
import {
  CalibrationTable, CurveTable, RoadChart, TwoEstimates, WhyChart, useTableToggle,
} from "../components/charts";
import { Check, Trend } from "../components/icons";
import { FollowButtons, Suggestion, useRemember } from "../components/Learn";
import { Loading, Problem } from "../components/Shell";
import { Ladder, ladderSummary } from "../components/steps";
import { addDays, daysBetween, fmt, fmtDay, joinNames, monthName, pct } from "../format";
import { useApp, useAsync } from "../state";
import type { Measure } from "../types";

export function MeasurePage() {
  const { id = "" } = useParams();
  const { asOf, profile } = useApp();
  const { data, error } = useAsync(() => api.measure(id, profile, asOf), [id, asOf, JSON.stringify(profile)]);
  if (error) return <Problem message={error.includes("No measure") ? `${error} Pick a later date to see it.` : error} />;
  if (!data) return <Loading label="Loading the measure" />;
  // one view per measure: a bar that slides says a value changed, and between two measures nothing did
  return <MeasureView key={data.id} m={data} />;
}

export function MeasureView({ m }: { m: Measure }) {
  useRemember(m);
  return (
    <>
      <Top m={m} />
      {m.status === "active" && <ActiveHero m={m} />}
      {m.status === "news_only" && <NewsOnlyHero m={m} />}
      {(m.status === "in_force" || m.status === "ended") && <SettledHero m={m} />}
      {m.status === "active" && <Road m={m} />}
      {m.settled_view && m.settled_view.rows.length > 0 && <SaidAndHappened m={m} />}
      <Stands m={m} />
      {m.status === "active" && m.why && <WhySection m={m} />}
      <Evidence m={m} />
      {m.history.length > 0 && <History m={m} />}
      {m.number && <Founded m={m} />}
      <Provenance m={m} />
    </>
  );
}

function Top({ m }: { m: Measure }) {
  const t = m.touches_detail;
  const chips: [string, string][] = [];
  if (m.status === "news_only") chips.push(["dashed", "News only, nothing official"]);
  if (m.status === "in_force" && m.settled) chips.push(["ink", `Settled: in force since ${fmt(m.settled.date)}`]);
  if (m.status === "ended" && m.settled) chips.push(["outline", `Settled: ended ${fmt(m.settled.date)}, no duties`]);
  if (m.status !== "news_only") chips.push(["", m.kind]);
  chips.push(["", "United States"]);
  if (m.hs.length) chips.push(["", `HS ${m.hs.join(", ")}`]);
  const goods = t?.goods.length ? t.goods.join(", ") : m.product;
  const origins = t?.origins.length ? joinNames(t.origins.map((o) => o.name)) : "";
  return (
    <section className="stack" style={{ gap: 14, paddingTop: 8 }}>
      <ul className="chips">
        {chips.map(([k, s]) => <li key={s} className={`chip ${k}`}>{s}</li>)}
      </ul>
      <h1 className="h1-measure">{m.title}</h1>
      {t && m.touches_you && (
        <div className="row s15" style={{ alignItems: "center", gap: "8px 24px" }}>
          <span className="bold">{m.status === "news_only" ? "If it goes ahead, it would touch:" : m.status === "active" ? "Yes, this touches your business:" : "This touches your business:"}</span>
          {[`your ${goods}${m.hs.length ? `, HS ${m.hs.join(", ")}` : ""}`, `your origin, ${origins}`,
            m.status === "news_only" ? "your imports into the US" : "you import into the US"].map((s) => (
            <span key={s} className="row" style={{ alignItems: "center", gap: 8 }}>{m.status !== "news_only" && <Check />}{s}</span>
          ))}
        </div>
      )}
      {t && !m.touches_you && <p className="s15 muted" style={{ margin: 0 }}>This measure does not match your profile. It covers {m.product} from {joinNames(m.countries.map((c) => c.name))}.</p>}
      {!t && <p className="s15 muted" style={{ margin: 0 }}>Imports of {m.product} from {joinNames(m.countries.map((c) => c.name))} into the US. Add a profile to see it for your goods and your order date.</p>}
      <FollowButtons m={m} />
      <Suggestion />
    </section>
  );
}

function WhatToDo({ m, inset = false, why = false }: { m: Measure; inset?: boolean; why?: boolean }) {
  return (
    <div className={`todo-card lg${inset ? " inset" : ""}`} style={{ flex: "2 1 320px" }}>
      <div className="eyebrow link">What to do</div>
      <h2 className="todo-title">{m.action.text}</h2>
      {m.action.detail && <p className="muted" style={{ margin: 0 }}>{m.action.detail}</p>}
      {(m.action.by || why) && (
        <div className="row" style={{ marginTop: "auto", paddingTop: 8, alignItems: "center", gap: "10px 16px" }}>
          {m.action.by && <span className="pill-flag">{m.action.by}</span>}
          {why && m.number && <a href="#why" className="semibold s15">Why {pct(m.number.main)}?</a>}
        </div>
      )}
    </div>
  );
}

function ActiveHero({ m }: { m: Measure }) {
  const n = m.number!;
  const dir = n.change === "down" ? "down" : "up";
  const moved = n.p8_main_prev != null && Math.round(n.p8_main * 100) !== Math.round(n.p8_main_prev * 100);
  return (
    <section className="hero hero-lg">
      <div className="stack" style={{ flex: "3 1 420px", minWidth: 0, gap: 20 }}>
        <div className="semibold">{n.own_date ? `Before your next order, ${fmt(n.target)}` : `In the next 8 weeks, by ${fmt(n.target)}`}</div>
        <div className="hero-num xl">{pct(n.main)}</div>
        <p className="hero-sentence">{n.words} these duties are in force {n.own_date ? "before your order" : "within 8 weeks"}.</p>
        <div className="row s15" style={{ alignItems: "center", gap: 8 }}>
          {moved && <Trend dir={dir} />}
          <span>
            {n.p8_main_prev == null
              ? "First reading. No change to show yet."
              : moved
                ? `${dir === "up" ? "Up" : "Down"} this week. Our 8-week outlook ${dir === "up" ? "rose" : "fell"} from ${pct(n.p8_main_prev)} to ${pct(n.p8_main)}.`
                : `No change this week. Our 8-week outlook is ${pct(n.p8_main)}.`}
          </span>
        </div>
        <div className="row" style={{ alignItems: "center", gap: "10px 16px" }}>
          <div className="pill-dashed" style={{ padding: "8px 16px", fontSize: 16 }}>Second opinion: {pct(n.second)}</div>
          <span className="on-hero-muted s15">It also reads Commerce&apos;s deadlines. <a href="#founded">Compare the two</a></span>
        </div>
      </div>
      <WhatToDo m={m} why />
    </section>
  );
}

function NewsOnlyHero({ m }: { m: Measure }) {
  const n = m.evidence.news.length;
  return (
    <section className="hero hero-lg quiet">
      <div className="stack" style={{ flex: "3 1 420px", minWidth: 0, gap: 18 }}>
        <div className="semibold">Early warning</div>
        <div className="hero-num words">No number yet</div>
        <p className="hero-sentence sm">{n === 1 ? "One news report says" : `${n} news reports say`} a US industry has asked for duties on these goods. Nothing official has been published.</p>
        <p className="muted" style={{ margin: 0, maxWidth: 560 }}>We give a number when the first official notice appears. Until then a number would be a guess.</p>
      </div>
      <WhatToDo m={m} inset />
    </section>
  );
}

function SettledHero({ m }: { m: Measure }) {
  const inForce = m.status === "in_force";
  const d = m.settled!.date;
  const order = m.target.own ? m.target.date : null;
  let sentence = inForce ? `The duty order took effect on ${fmt(d)}.` : `The case ended on ${fmt(d)} without duties.`;
  if (inForce && order && m.touches_you) {
    const wk = Math.round(daysBetween(d, order) / 7);
    sentence = wk > 0
      ? `The duty order took effect on ${fmt(d, order)}, ${wk} ${wk === 1 ? "week" : "weeks"} before your ${fmt(order, d)} order.`
      : `The duty order took effect on ${fmt(d)}.`;
  }
  return (
    <section className={`hero hero-lg ${inForce ? "invert" : "quiet"}`}>
      <div className="stack" style={{ flex: "3 1 420px", minWidth: 0, gap: 20 }}>
        <div className="semibold">Settled. No more estimates for this measure.</div>
        <div className="hero-num word">{inForce ? "In force" : "No duties"}</div>
        <p className="hero-sentence">{sentence}</p>
      </div>
      <WhatToDo m={m} />
    </section>
  );
}

function Road({ m }: { m: Measure }) {
  const [table, toggle] = useTableToggle();
  const n = m.number!;
  const next = m.steps_detail.find((s) => s.state === "next");
  const p8date = addDays(n.week, 56);
  const p8 = m.curve.find((p) => p.date === p8date);
  const weeksAway = Math.round(daysBetween(n.week, n.target) / 7);
  const band = m.calibration.band;
  return (
    <section className="split">
      <div className="card wide">
        <div className="card-head">
          <div className="stack" style={{ gap: 4 }}>
            <h2 className="h2">{n.own_date ? "The road to your order" : "The next weeks"}</h2>
            <p className="muted s15" style={{ margin: 0 }}>The chance the duties are in force by each date, as we see it today. One point a week.</p>
          </div>
          {toggle}
        </div>
        <div className="chart-wrap">
          {table ? <CurveTable points={m.curve} target={n.target} /> : (
            <RoadChart points={m.curve} target={m.target} next={next ? { label: shortStep(next.label), due: next.due } : null} quietUntil={m.why?.quiet_until} />
          )}
        </div>
        {!table && (
          <ul className="legend">
            <li><span className="key-main" />Main estimate</li>
            <li><span className="key-second" />Second opinion</li>
            <li>Faded: after {n.own_date ? "your order date" : "8 weeks"}</li>
          </ul>
        )}
      </div>
      <div className="narrow stack" style={{ gap: 16 }}>
        <div className="card tight" style={{ flex: "1 1 auto" }}>
          <div className="eyebrow">How likely</div>
          <div className="big">{pct(n.main)} by {fmt(n.target, n.week)}</div>
          <p className="muted s15" style={{ margin: 0 }}>
            {p8 && p8date < n.target ? `${pct(p8.main)} by ${fmt(p8date, n.week)}. ` : ""}
            {band && band.n ? `When we said ${band.label}, it happened ${pct(band.observed)} of the time. ` : ""}
            <a href="#founded">Track record</a>
          </p>
        </div>
        <div className="card tight" style={{ flex: "1 1 auto" }}>
          <div className="eyebrow">When</div>
          <div className="big">{next ? `${shortStep(next.label)} ${next.when.replace(/^Next,?\s*/, "")}` : "No step pending"}</div>
          <p className="muted s15" style={{ margin: 0 }}>
            {next?.key === "itc_final" ? "It is the last step before the duty order. " : next ? `${next.detail}. ` : ""}
            {n.own_date ? `Your order is ${weeksAway} ${weeksAway === 1 ? "week" : "weeks"} away.` : ""}
          </p>
        </div>
        <div className="card tight dashed" style={{ flex: "1 1 auto", padding: "20px 26px" }}>
          <div className="eyebrow">How big</div>
          <div className="big">Not known yet</div>
          <p className="muted s15" style={{ margin: 0 }}>We do not have the duty rate. Commerce&apos;s notices, listed under <a href="#evidence">Evidence</a>, set it.</p>
        </div>
      </div>
    </section>
  );
}

function shortStep(label: string): string {
  if (label.startsWith("Final injury vote")) return "ITC votes";
  if (label.startsWith("First injury")) return "ITC's first finding";
  if (label.startsWith("First ")) return "Commerce's first finding";
  if (label.endsWith("confirmed")) return "Commerce's final finding";
  if (label.startsWith("Duties")) return "Duty order";
  return label;
}

function Stands({ m }: { m: Measure }) {
  const news = m.status === "news_only";
  const ended = m.status === "in_force" || m.status === "ended";
  return (
    <section className="card" style={{ gap: 20 }}>
      <div className="section-head" style={{ padding: 0, gap: "4px 16px" }}>
        <h2 className="h2">{news ? "What would come next" : ended ? "Where it ended" : "Where it stands"}</h2>
        <span className="muted s15">
          {news ? "The steps of a US anti-dumping and countervailing duty investigation. None is official yet." : ladderSummary(m.steps_detail, m.kind)}
        </span>
      </div>
      <Ladder steps={m.steps_detail} />
    </section>
  );
}

function bandText(b: { from_week: number; to_week: number | null }) {
  return b.to_week == null ? `Week ${b.from_week} on` : `Weeks ${b.from_week} to ${b.to_week - 1}`;
}

function WhySection({ m }: { m: Measure }) {
  const [table, toggle] = useTableToggle();
  const w = m.why!;
  const n = m.number!;
  const orderWeek = w.weeks_in_stage + Math.floor(daysBetween(n.week, n.target) / 7);
  const orderBand = w.pattern.find((b) => b.from_week <= orderWeek && (b.to_week == null || orderWeek < b.to_week));
  const maxRate = Math.max(...w.pattern.map((b) => b.weekly), 0.01);
  const nonzero = w.pattern.filter((b) => b.weekly >= 0.005);
  const story = w.pattern.length > 1
    ? `Past cases at this step follow a pattern: ${w.pattern.map((b) => `${b.weekly < 0.005 ? "almost nothing" : `about ${pct(b.weekly)} a week`} in ${bandText(b).toLowerCase()}`).join(", then ")}.`
    : "Past cases at this step took effect at a steady weekly rate.";
  const where = orderBand ? ` Your ${n.own_date ? "order date" : "8-week date"} falls in week ${orderWeek}, where past cases took effect at ${orderBand.weekly < 0.005 ? "almost 0%" : `about ${pct(orderBand.weekly)}`} a week.` : "";
  const comp = w.comparable;
  const official = m.evidence.official.filter((o) => o.date < w.past_outlook[0]?.date);
  return (
    <section id="why" className="card" style={{ gap: 18 }}>
      <div className="card-head">
        <div className="stack" style={{ gap: 4 }}>
          <h2 className="h2">Why {pct(n.main)}</h2>
          <p className="muted s15" style={{ margin: 0, maxWidth: 720 }}>{story}{where}</p>
        </div>
        {toggle}
      </div>
      <div className="chart-wrap">
        {table ? (
          <table className="data-table">
            <caption className="sr-only">Our 8-week outlook each Monday at this step</caption>
            <thead><tr><th scope="col">Monday</th><th scope="col">8-week outlook, main</th><th scope="col">Second opinion</th></tr></thead>
            <tbody>{w.past_outlook.map((p) => <tr key={p.date}><td>{fmtDay(p.date)}</td><td className="bold">{pct(p.main)}</td><td>{pct(p.second)}</td></tr>)}</tbody>
          </table>
        ) : (
          <WhyChart today={n.week} target={m.target} past={w.past_outlook} curve={m.curve} pattern={w.pattern}
            weeksInStage={w.weeks_in_stage} stageStart={w.stage_start} official={m.evidence.official} news={m.evidence.news}
            next={(() => { const s = m.steps_detail.find((x) => x.state === "next"); return s ? { label: shortStep(s.label), due: s.due } : null; })()}
            p8={n.p8_main} />
        )}
      </div>
      {!table && (
        <ul className="legend">
          <li><span className="key-main" style={{ height: 5 }} />Main estimate</li>
          <li><span className="key-second" />Second opinion</li>
          <li><span className="key-sq" />Official step</li>
          <li><span className="key-dia" />Expected step</li>
          {official.length + m.evidence.news.length > 0 && <li>{official.length} earlier official notices and {m.evidence.news.length} news articles are listed under Evidence.</li>}
        </ul>
      )}
      <div style={{ borderTop: "1px solid var(--line)", paddingTop: 20, display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(280px, 100%), 1fr))", gap: "24px 40px" }}>
        <div className="stack" style={{ gap: 6 }}>
          <div className="eyebrow">Where this one sits</div>
          <div className="mid">Week {w.weeks_in_stage} of {w.stage_label}</div>
          <p className="muted s15" style={{ margin: 0 }}>
            {w.quiet_until ? `The quiet stretch ends around ${fmt(w.quiet_until, n.week)}. ` : ""}
            {orderBand ? `Your ${n.own_date ? "order" : "8-week date"} falls in week ${orderWeek}.` : ""}
          </p>
        </div>
        <div className="stack" style={{ gap: 8 }}>
          <div className="eyebrow">Weekly chance of taking effect</div>
          <div style={{ display: "grid", gridTemplateColumns: "116px minmax(0, 1fr) 96px", alignItems: "center", gap: "8px 12px", fontSize: 15 }}>
            {(nonzero.length ? w.pattern : w.pattern.slice(0, 1)).map((b) => (
              <Rate key={b.from_week} label={bandText(b)} rate={b.weekly} max={maxRate} />
            ))}
          </div>
        </div>
        {comp && comp.ended > 0 && (
          <div className="stack" style={{ gap: 6 }}>
            <div className="eyebrow">Comparable cases</div>
            <div className="mid">{comp.in_force} of {comp.ended} ended in force</div>
            <div role="img" aria-label={`${comp.in_force} of ${comp.ended} past cases that reached this step and ended, ended in force`} className="bar ink">
              <div style={{ transform: `translateX(${(100 * comp.in_force) / comp.ended - 100}%)` }} />
            </div>
            <p className="muted s15" style={{ margin: 0 }}>
              Of past cases that reached this step and have ended. Learned from {w.train_cases} past cases in all, none after {fmt(addDays(w.fit_before, -1))}.
            </p>
          </div>
        )}
      </div>
    </section>
  );
}

function Rate({ label, rate, max }: { label: string; rate: number; max: number }) {
  return (
    <>
      <span>{label}</span>
      <div className="bar"><div style={{ transform: `translateX(${Math.max(rate > 0.005 ? 4 : 0, (85 * rate) / max) - 100}%)` }} /></div>
      <span className="bold" style={{ textAlign: "right" }}>{rate < 0.005 ? "0%" : `about ${pct(rate)}`}</span>
    </>
  );
}

function Evidence({ m }: { m: Measure }) {
  const off = m.evidence.official;
  const news = m.evidence.news;
  const steps = off.filter((o) => o.step).length;
  const lead = m.evidence.news_lead_days;
  const lastNews = m.evidence.last_news;
  const quietNews = Boolean(lastNews && off.length > 0 && off[0].date > lastNews && daysBetween(lastNews, off[0].date) > 60);
  return (
    <section id="evidence" className="stack" style={{ gap: 16 }}>
      <div className="section-head" style={{ paddingTop: 8, gap: "4px 16px" }}>
        <h2 className="h2">Evidence</h2>
        <span className="muted s15">Dated by when it became known. Official records and news are kept apart.</span>
      </div>
      <div className="row" style={{ gap: 24, alignItems: "flex-start" }}>
        <div className="card" style={{ flex: "3 1 520px", padding: "24px 28px 12px", gap: 12 }}>
          <div className="row" style={{ alignItems: "center", gap: "8px 12px" }}>
            <span style={{ width: 11, height: 11, background: "var(--ink)", flex: "none" }} />
            <h3 className="h3">Official record</h3>
            <span className="muted small">{off.length} {off.length === 1 ? "notice" : "notices"}{steps !== off.length ? `, ${steps} of them steps` : ""} · authoritative, but it comes late</span>
          </div>
          {off.length ? (
            <ul className="ev-list">
              {off.map((o) => (
                <li key={o.document_number + o.headline}>
                  <a href={o.url} target="_blank" rel="noreferrer" className="ev-row">
                    <span className="ev-date">{fmt(o.date)}</span>
                    <span style={{ flex: "1 1 260px" }}>
                      <span className="semibold ev-head">{o.headline}</span>
                      <span className="muted"> · {o.precise}</span>
                    </span>
                    <span className="muted small">{o.agency === "ITC" ? "ITC" : "Commerce"}, Federal Register {o.document_number}</span>
                  </a>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted" style={{ margin: "0 0 12px" }}>Nothing official yet. News can run days or weeks ahead of the official record.</p>
          )}
        </div>
        <div className="card dashed" style={{ flex: "2 1 320px", padding: "22px 26px 20px", gap: 12 }}>
          <div className="row" style={{ alignItems: "center", gap: "8px 12px" }}>
            <span style={{ width: 8, height: 8, border: "2px solid var(--ink)", borderRadius: "50%", flex: "none" }} />
            <h3 className="h3">News</h3>
            <span className="muted small">{news.length} {news.length === 1 ? "article" : "articles"} · early, but noisy</span>
          </div>
          {news.length ? (
            <ul className="ev-list">
              {news.map((n, i) => {
                const body = (
                  <>
                    <span className="muted small">First seen {fmt(n.first_seen.slice(0, 10))} · {n.source}</span>
                    <span className="semibold ev-head">{n.title}</span>
                    {i === news.length - 1 && lead ? <span className="small muted">{lead} days before the first official notice.</span> : null}
                  </>
                );
                return (
                  <li key={n.first_seen + n.title}>
                    {n.url ? <a href={n.url} target="_blank" rel="noreferrer" className="ev-row stack" style={{ gap: 2 }}>{body}</a>
                      : <div className="ev-row stack" style={{ gap: 2 }}>{body}</div>}
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="muted" style={{ margin: 0 }}>No news is linked to this measure yet. Linking news to cases is the next step of the pipeline.</p>
          )}
          {quietNews && (
            <p style={{ margin: 0, paddingTop: 12, borderTop: "1px solid var(--line)" }} className="s15">
              Nothing since {monthName(lastNews!, false)}. For this measure the official record carries the signal.
            </p>
          )}
          {news.length > 0 && <p className="small muted" style={{ margin: 0 }}>Linked by {news[0].linked_by}.</p>}
        </div>
      </div>
    </section>
  );
}

function History({ m }: { m: Measure }) {
  const { setAsOf, meta } = useApp();
  const first = m.history[m.history.length - 1];
  return (
    <section className="card" style={{ padding: "28px 28px 16px", gap: 14 }}>
      <div className="row" style={{ alignItems: "baseline", justifyContent: "space-between", gap: "4px 16px" }}>
        <div className="row" style={{ alignItems: "baseline", gap: "4px 16px" }}>
          <h2 className="h2">What we said before</h2>
          <span className="muted s15">Only the weeks when the number changed. Chance of taking effect within 8 weeks.</span>
        </div>
        {first && first.week < m.history[0].week && (
          <button type="button" className="linkish s15" onClick={() => setAsOf(m.history[Math.min(1, m.history.length - 1)].week)}>
            See this page as of an earlier date
          </button>
        )}
      </div>
      <ol className="ev-list">
        {m.history.map((h) => (
          <li key={h.week} className="row" style={{ padding: "12px 0", alignItems: "baseline", gap: "2px 20px" }}>
            <span className="muted s15" style={{ flex: "none", width: 150 }}>
              {h.until !== h.week ? `${monthName(h.week)} to ${dayPart(h.until)} ${monthName(h.until)}` : fmtDay(h.week, meta.default_as_of)}
            </span>
            <span style={{ flex: "none", width: 64, fontFamily: "var(--display)", fontWeight: 700, fontSize: 22 }}>{h.p8}%</span>
            <span style={{ flex: "1 1 320px" }}>{h.reason} <span className="muted small">Second opinion {h.p8_second}%.</span></span>
          </li>
        ))}
      </ol>
    </section>
  );
}

function dayPart(isoDate: string): string {
  const d = Number(isoDate.slice(8, 10));
  return d <= 10 ? "early" : d <= 20 ? "mid" : "late";
}

function Founded({ m }: { m: Measure }) {
  const { link } = useApp();
  const n = m.number!;
  const band = m.calibration.band;
  const sband = m.calibration.second_band;
  const notes: Record<string, string> = {};
  if (band) notes[band.label] = `Today's main estimate, ${pct(n.p8_main)} within 8 weeks, sits here.${band.note ? ` ${band.note}` : ""}`;
  if (sband && sband.label !== band?.label) notes[sband.label] = `The second opinion, ${pct(n.p8_second)}, would sit here.`;
  const gap = Math.abs(n.main - n.second);
  return (
    <section id="founded" className="split">
      <div className="card wide">
        <div className="stack" style={{ gap: 4 }}>
          <h2 className="h2">How often numbers like this are right</h2>
          <p className="muted s15" style={{ margin: 0 }}>Our 8-week numbers, tested on cases the model had not seen, 2020 to 2024. {m.calibration.rows.toLocaleString()} weekly forecasts whose 8 weeks had passed by this date.</p>
        </div>
        <CalibrationTable bins={m.calibration.bins} highlight={band?.label} note={notes} caption="Calibration of the main estimate" />
        <Link to={link("/track-record#duty-cases")} className="semibold s15">Full track record, by measure type</Link>
      </div>
      <div className="card narrow">
        <h2 className="h2">Two estimates</h2>
        <TwoEstimates main={n.main} second={n.second} />
        <div className="stack s15" style={{ gap: 10 }}>
          <p style={{ margin: 0 }}><strong>Main.</strong> <span className="muted">{m.models.main?.label}</span></p>
          <p style={{ margin: 0 }}><strong>Second opinion.</strong> <span className="muted">{m.models.second?.label}</span></p>
          <p style={{ margin: 0, paddingTop: 10, borderTop: "1px solid var(--line)" }}>
            We lead with the main estimate, the one with the published track record.{" "}
            {gap >= 0.15 ? "When the two are this far apart, treat the gap as real uncertainty and plan for the higher one if a duty would hurt." : "The two agree closely here."}
          </p>
        </div>
      </div>
    </section>
  );
}

function SaidAndHappened({ m }: { m: Measure }) {
  const { link } = useApp();
  const [table, toggle] = useTableToggle();
  const sv = m.settled_view!;
  const order = m.target.own ? m.target.date : null;
  const target = { date: order && order > sv.said_on! ? order : addDays(sv.date, 28), label: "", own: Boolean(order && order > sv.said_on!) };
  const closer = sv.closer === "second" ? "The second opinion, which reads Commerce's deadlines, was closer." : sv.closer === "main" ? "The main estimate was closer." : "";
  return (
    <section className="split">
      <div className="card wide">
        <div className="card-head">
          <div className="stack" style={{ gap: 4 }}>
            <h2 className="h2">What we said, and what happened</h2>
            <p className="muted s15" style={{ margin: 0 }}>Our estimate on {fmtDay(sv.said_on!)} for each date, exactly as shown then, against the outcome.</p>
          </div>
          {toggle}
        </div>
        <div className="chart-wrap">
          {table ? <CurveTable points={sv.curve} target={target.date} /> : (
            <RoadChart points={sv.curve} target={target} startLabel={`Said on ${fmt(sv.said_on!, sv.said_on!)}`}
              outcome={{ date: sv.date, label: sv.outcome === "in_force" ? `Took effect, ${fmt(sv.date, sv.date)}` : `Ended, ${fmt(sv.date, sv.date)}` }} />
          )}
        </div>
        {!table && (
          <ul className="legend">
            <li><span className="key-main" />Main estimate</li>
            <li><span className="key-second" />Second opinion</li>
            <li>Shaded: after it {sv.outcome === "in_force" ? "took effect" : "ended"}</li>
          </ul>
        )}
      </div>
      <div className="card narrow">
        <div className="eyebrow">How we did</div>
        <h2 className="h2">{sv.verdict}</h2>
        <div className="stack s15">
          {sv.rows.map((r) => (
            <div key={r.date} className="row" style={{ borderTop: "1px solid var(--line)", padding: "10px 0", justifyContent: "space-between", gap: 16 }}>
              <span className="muted">{r.label}</span>
              <span style={{ textAlign: "right" }}><strong>{pct(r.main)}</strong> main · <strong>{pct(r.second)}</strong> second</span>
            </div>
          ))}
          <div className="row" style={{ borderTop: "1px solid var(--line)", padding: "10px 0", justifyContent: "space-between", gap: 16 }}>
            <span className="muted">What happened</span>
            <strong>{sv.outcome === "in_force" ? `In force on ${fmt(sv.date)}` : `Ended on ${fmt(sv.date)}`}</strong>
          </div>
        </div>
        <p className="s15" style={{ margin: 0 }}>{closer} This case counts in our <Link to={link("/track-record#duty-cases")}>track record</Link>.</p>
      </div>
    </section>
  );
}

function Provenance({ m }: { m: Measure }) {
  const { asOf } = useApp();
  const p = m.provenance;
  return (
    <details className="card">
      <summary>How this page was put together</summary>
      <p className="muted s15" style={{ margin: "12px 0 4px", maxWidth: 760 }}>
        Everything is shown as it was known on {fmtDay(asOf)}. The measure is built from {p.official_records} official{" "}
        {p.official_records === 1 ? "notice" : "notices"} in the Federal Register (ITC investigations {p.investigations.join(", ")}) and{" "}
        {p.news} news {p.news === 1 ? "article" : "articles"} ({p.news_linking}).
        {p.train_cases ? ` This week's estimates come from models fitted on ${p.train_cases} earlier cases only, and were tested on cases from ${p.folds[0]} to ${p.folds[p.folds.length - 1]} that the model had not seen.` : ""}
        {" "}Export {p.code_version}, built {fmt(p.export_created_at.slice(0, 10))}. The duty rate and affected trade value are not in our data yet.
      </p>
    </details>
  );
}
