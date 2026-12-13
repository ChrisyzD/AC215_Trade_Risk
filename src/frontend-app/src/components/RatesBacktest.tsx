import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../api";
import { fmt, pct } from "../format";
import { useApp, useAsync } from "../state";
import type { Backtest, BacktestMeasure, BacktestWindow, NewsTrackBin } from "../types";
import { Info } from "./Info";
import { exploreLink, middle } from "./Measures";
import { rangeText } from "./NewsTrackRecord";
import { Loading, Problem } from "./Shell";
import { RangeTrack } from "./visual";

/* The rates on the measures page, replayed over the official record (GET /v2/track-record/backtest; the method is in
 * docs/evaluation/README.md and scripts/backtest.py). The live forecasts start coming due in January 2027: until
 * they do, this is what the page can show of how such rates turn out. It says what it is each time: a replay, the
 * record as built today read as of each past Monday, not forecasts frozen when issued. */

const num = (n: number) => n.toLocaleString("en-US");
const PAGE = 8;

/** A band the page should not be proud of: enough forecasts, and what happened fell outside the range given. */
function off(b: NewsTrackBin): boolean {
  if (b.scored < 30) return false;
  const seen = b.came_true / b.scored;
  return seen < b.lo - 0.005 || seen > b.hi + 0.005;
}

function Ranges({ w }: { w: BacktestWindow }) {
  const bins = (w.shown.forecast?.bins ?? []).filter((b) => b.scored > 0);
  return (
    <div className="chart-wrap">
      <table className="data-table" style={{ minWidth: 0 }}>
        <caption className="sr-only">Of the forecasts in each probability range, how many came true within {w.weeks} weeks</caption>
        <thead><tr><th scope="col">The replay said</th><th scope="col">Forecasts</th><th scope="col">In force within {w.weeks} weeks</th></tr></thead>
        <tbody>
          {bins.map((b) => (
            <tr key={b.label}>
              <td><span className="semibold">{b.label}</span><br /><span className="small muted">{rangeText(b)}</span></td>
              <td className="muted">{num(b.scored)}</td>
              <td>
                <span className="bold">{num(b.came_true)}</span> <span className="muted">({pct(b.came_true / b.scored)})</span>
                <RangeTrack lo={b.lo} hi={b.hi} observed={b.came_true / b.scored} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Against({ w, resamples }: { w: BacktestWindow; resamples: number }) {
  const f = w.shown.forecast, base = w.shown.baselines ?? [], vs = w.shown.against ?? [];
  if (!f) return null;
  const always = vs.length > 0 && vs.every((a) => a.forecasts.better_share >= 0.995);
  return (
    <div className="card narrow">
      <h3 className="h2">
        Against simple answers
        <Info label="What the replayed rates are set beside">
          {base.map((b) => <span className="ip" key={b.name}><b>{b.label}.</b> {b.about}</span>)}
          <span className="ip">The Brier score is the mean squared gap between the probability given and what happened: 0 is perfect, and always saying 50% scores 0.25.</span>
        </Info>
      </h3>
      <table className="data-table" style={{ minWidth: 0 }}>
        <thead><tr><th scope="col">Answer</th><th scope="col">Brier score</th></tr></thead>
        <tbody>
          <tr><td className="semibold">The replayed rates</td><td className="bold">{f.brier?.toFixed(3)}</td></tr>
          {base.map((b) => <tr key={b.name}><td>{b.label}</td><td>{b.brier?.toFixed(3)}</td></tr>)}
        </tbody>
      </table>
      <p className="muted s15" style={{ margin: 0 }}>
        Lower is better.{always ? ` The replayed rates score lower than each of them in every one of ${num(resamples)} resamples of the measures.` : ""}
      </p>
    </div>
  );
}

function Weak({ w, enough }: { w: BacktestWindow; enough: number }) {
  const bins = (w.shown.forecast?.bins ?? []).filter(off);
  return (
    <div className="card narrow">
      <h3 className="h2">Where it is weak</h3>
      <ul className="stack s15" style={{ margin: 0, paddingLeft: 18, gap: 6 }}>
        {bins.map((b) => (
          <li key={b.label}>
            When the replay said {b.label.toLowerCase()} ({rangeText(b)}), it happened {pct(b.came_true / b.scored)} of the time ({num(b.scored)} forecasts).
          </li>
        ))}
        {w.not_shown.forecasts > 0 && (
          <li>
            {num(w.not_shown.forecasts)} more forecasts got no rate: fewer than {enough} past measures had stood at that step. Most
            measures that are not antidumping or countervailing cases are among them.
          </li>
        )}
        <li>Weekly forecasts of one measure overlap, so the {num(w.shown.measures)} measures matter more than the number of forecasts.</li>
      </ul>
    </div>
  );
}

function Notice({ d }: { d: Backtest }) {
  const e = d.early, rows = (d.notice ?? []).filter((n) => n.started > 0);
  if (!e || !rows.length) return null;
  return (
    <section className="card wide" aria-label="How early">
      <h3 className="h2">
        How early
        <Info label="How this is counted">
          <span className="ip">For every measure that started since January 2025: the days from its first official document in the record to the start of its duties or rule.</span>
          <span className="ip">A case opened before 2025 is counted from its first document of 2025, so its notice was longer than shown.</span>
        </Info>
      </h3>
      {e.likely_before_start > 0 && e.lead_days.median != null && (
        <p className="s15" style={{ margin: 0 }}>
          Of the {num(e.came_into_force)} measures that came into force, the replay had called <span className="semibold">{num(e.likely_before_start)}</span> likely
          beforehand, a median of <span className="semibold">{Math.round(e.lead_days.median)} days</span> ahead.
        </p>
      )}
      <p className="muted s15" style={{ margin: 0 }}>Notice in the official record: days from a measure&apos;s first document to its start.</p>
      <div className="chart-wrap">
        <table className="data-table" style={{ minWidth: 0 }}>
          <caption className="sr-only">Days from a measure&apos;s first official document to its start, by legal basis</caption>
          <thead><tr><th scope="col">Legal basis</th><th scope="col">Started</th><th scope="col">Median days of notice</th><th scope="col">30 days or more</th></tr></thead>
          <tbody>
            {rows.map((n) => (
              <tr key={n.group}>
                <td>{n.label}</td><td className="muted">{num(n.started)}</td>
                <td className="bold">{n.median != null ? Math.round(n.median) : "–"}</td>
                <td>{num(n.ahead["30"] ?? 0)} of {num(n.started)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** What the replay said of one measure: the first Monday its start was inside the window; for a start the replay's last
 *  windows do not reach (its forecasts are not due yet), and for a measure not in force, the last thing said. */
function saidOf(m: BacktestMeasure, weeks: number, last: string | null | undefined): string {
  if (m.said_at != null) {
    return m.said == null ? `On ${fmt(m.said_at)} the replay gave no rate: too few past measures at its step`
      : `On ${fmt(m.said_at)} the replay said ${pct(m.said)} within ${weeks} weeks`;
  }
  const then = m.said_last == null ? "gave no rate" : `said ${pct(m.said_last)}`;
  const beyond = m.in_force_at != null && last != null && Date.parse(m.in_force_at) > Date.parse(last) + weeks * 7 * 86400000;
  if (beyond) return `Starts more than ${weeks} weeks after the replay's last Monday, when it ${then}`;
  return m.said_last == null ? "The replay gave no rate" : `Last said ${pct(m.said_last)} within ${weeks} weeks, on ${fmt(m.last)}`;
}

function Row({ m, weeks, last }: { m: BacktestMeasure; weeks: number; last?: string | null }) {
  const { link } = useApp();
  return (
    <li>
      <Link to={link(exploreLink(m.title ?? ""))} className="list-row" style={{ padding: "14px 0", gap: "8px 24px" }} title={m.title ?? undefined}>
        <span className="row-title" style={{ flex: "3 1 260px", minWidth: 0 }}>{middle(m.title ?? m.measure_id, 110)}</span>
        {m.in_force_at ? <span className="chip ink">In force since {fmt(m.in_force_at)}</span> : <span className="chip outline">Not in force</span>}
        <span className="s15 muted" style={{ flex: "2 1 240px" }}>{saidOf(m, weeks, last)}</span>
      </Link>
    </li>
  );
}

function Each({ weeks, total, last }: { weeks: number; total: number; last?: string | null }) {
  const [n, setN] = useState(PAGE);
  const { data, error } = useAsync(() => api.backtest({ limit: n }), [n]);
  return (
    <section className="stack" style={{ gap: 14 }} aria-label="Measure by measure">
      <div className="section-head">
        <h3 className="h2">Measure by measure</h3>
        <span className="muted s15">The newest start first. What the replay said the first Monday the measure was {weeks} weeks from its start.</span>
      </div>
      {error && <Problem message={error} />}
      <ul className="list">{(data?.measures ?? []).map((m) => <Row key={m.measure_id} m={m} weeks={weeks} last={last} />)}</ul>
      {total > n && <button type="button" className="btn-outline" style={{ alignSelf: "flex-start" }} onClick={() => setN(n + 3 * PAGE)}>Show more</button>}
    </section>
  );
}

export function RatesBacktest() {
  const { data: d, error } = useAsync(() => api.backtest({ limit: 1 }), []);
  const [days, setDays] = useState<number | null>(null);
  const head = (
    <div className="stack" style={{ gap: 8, paddingTop: 16 }}>
      <div className="eyebrow">
        Track record · the rates on your measures, replayed{d?.first && d.last ? ` · ${fmt(d.first)} to ${fmt(d.last)}` : ""}
      </div>
      <h1 className="h1">How the rates on your measures turned out.</h1>
    </div>
  );
  if (error) return <section className="stack" style={{ gap: 24 }} aria-label="The rates, replayed">{head}<Problem message={error} /></section>;
  if (!d) return <section className="stack" style={{ gap: 24 }} aria-label="The rates, replayed">{head}<Loading label="Loading the replay of the rates" /></section>;
  const w = d.windows.find((x) => x.window_days === days) ?? d.windows[0];
  if (d.source === "none" || !w?.shown.forecast) {
    return (
      <section className="stack" style={{ gap: 24 }} aria-label="The rates, replayed">
        {head}
        <p className="muted">No replay is served here yet. The live forecasts start coming due in January 2027.</p>
      </section>
    );
  }
  return (
    <section className="stack" style={{ gap: 24 }} aria-label="The rates, replayed">
      {head}
      <p className="lede">
        Every Monday since January 2025, each measure then proposed or decided gets the rate your measures page would have shown,
        counted only from what was known that day. Each is checked against the official record once its weeks have passed.
        <Info label="What this replay is, and is not">
          <span className="ip">A rate is counted only from measures whose own outcome was already known that Monday, so no forecast rests on anything later than its day.</span>
          <span className="ip">It is a replay of the record as built today, read as of each past Monday by each document&apos;s publication time. It is not a log of forecasts frozen when issued: those began in December 2026 and start coming due in January 2027.</span>
        </Info>
      </p>
      <div className="row" role="group" aria-label="Window" style={{ gap: 6 }}>
        {d.windows.map((x) => (
          <button key={x.window_days} type="button" className="seg-btn" aria-pressed={x.window_days === w.window_days} onClick={() => setDays(x.window_days)}>
            In force within {x.weeks} weeks
          </button>
        ))}
      </div>
      <section className="split">
        <div className="card wide">
          <div className="stack" style={{ gap: 4 }}>
            <h3 className="h2">Rates given, and what happened</h3>
            <p className="muted s15" style={{ margin: 0 }}>
              {num(w.shown.forecasts)} weekly forecasts on {num(w.shown.measures)} measures; {num(w.shown.came_true)} came true.
            </p>
          </div>
          <Ranges w={w} />
          <p className="track-key">
            <span><RangeTrack lo={0.33} hi={0.66} observed={0.5} />Band: the range of probability given. Dot: how often it happened. A dot inside its band means the range held.</span>
          </p>
        </div>
        <Weak w={w} enough={d.enough ?? 10} />
      </section>
      <section className="split">
        <Against w={w} resamples={d.resamples ?? 0} />
        <Notice d={d} />
      </section>
      <Each weeks={d.windows[0].weeks} total={d.total} last={d.last} />
    </section>
  );
}
