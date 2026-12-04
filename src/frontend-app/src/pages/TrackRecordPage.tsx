import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";

import { api } from "../api";
import { CalibrationPlot, CalibrationTable, useTableToggle } from "../components/charts";
import { pct as chance } from "../components/News";
import { Loading, Problem } from "../components/Shell";
import { Meter, RangeTrack, StackBar } from "../components/visual";
import { fmt, pct, plural } from "../format";
import { useApp, useAsync } from "../state";
import type {
  Calibration,
  NewsOutcome,
  NewsOutcomeFilter,
  NewsQuestionKey,
  NewsTrack,
  NewsTrackBin,
  NewsTrackItem,
  NewsTrackQuestion,
  NewsTrackScores,
} from "../types";

/** Two lines on one page: the forecasts on the news, settled live by the official record (step 4 of the plan), and
 *  below them the duty cases' backtest, as before. */
export function TrackRecordPage() {
  return (
    <>
      <NewsTrackRecord />
      <DutyTrackRecord />
    </>
  );
}

// --- the news line ----------------------------------------------------------------------------------------------------

const QUESTIONS: [NewsQuestionKey | "", string][] = [
  ["", "All"], ["q1", "News to official"], ["q2", "Official to collected"], ["q3_date", "Later than announced"],
  ["q3_rate", "Lower than announced"],
];
const OUTCOMES: [NewsOutcomeFilter | "", string][] = [
  ["", "All"], ["settled", "Settled"], ["happened", "Came true"], ["did_not_happen", "Did not happen"],
  ["void", "Could not be settled"], ["pending", "Not settled yet"],
];
/** An outcome is not good or bad news: a 2% forecast that did not happen was right. So the colours say settled or
 *  not, never right or wrong. */
const OUTCOME: Record<NewsOutcome, [string, string]> = {
  happened: ["Came true", "status done"], did_not_happen: ["Did not happen", "status info"], void: ["Could not be settled", "status watch"],
  due: ["Due, being settled", "chip dashed"], not_due: ["Not yet due", "chip dashed"],
};

/** Settled and open forecasts as the parts of one bar. */
function parts(c: { happened: number; did_not_happen: number; void: number; due: number; not_due: number }) {
  return [
    { key: "happened", n: c.happened, label: "came true" },
    { key: "did_not", n: c.did_not_happen, label: "did not happen" },
    { key: "void", n: c.void, label: "could not be settled" },
    { key: "pending", n: c.due + c.not_due, label: "not yet due" },
  ];
}

const num = (n: number) => n.toLocaleString("en-US");
const count = (n: number, one: string, many?: string) => `${num(n)} ${plural(n, one, many)}`;

/** "under 10%", "10–33%", "90% or more": a range of the cards' word scale. */
export function rangeText(b: { lo: number; hi: number }): string {
  if (b.lo <= 0) return `under ${Math.round(b.hi * 100)}%`;
  if (b.hi >= 1) return `${Math.round(b.lo * 100)}% or more`;
  return `${Math.round(b.lo * 100)}–${Math.round(b.hi * 100)}%`;
}

/** Settled and pending, in one or two sentences. */
function settledText(c: { settled: number; happened: number; did_not_happen: number; void: number; due: number; not_due: number; next_due: string | null }): string {
  const parts: string[] = [];
  if (c.settled) {
    parts.push(`${num(c.settled)} settled: ${num(c.happened)} came true, ${num(c.did_not_happen)} did not${c.void ? `, ${num(c.void)} could not be settled` : ""}.`);
  }
  if (c.not_due) parts.push(`${num(c.not_due)} not yet due${c.next_due ? `, the next on ${fmt(c.next_due)}` : ""}.`);
  if (c.due) parts.push(`${num(c.due)} due and being settled.`);
  return parts.join(" ");
}

function Cell({ b, ours }: { b: NewsTrackBin; ours: boolean }) {
  return (
    <>
      {b.scored ? (
        <>
          <span className="bold">{num(b.came_true)} of {num(b.scored)}</span> <span className="muted">({pct(b.came_true / b.scored)})</span>
          <RangeTrack lo={b.lo} hi={b.hi} observed={b.came_true / b.scored} />
        </>
      ) : <span className="muted">–</span>}
      {ours && b.pending > 0 && <span className="small muted" style={{ display: "block" }}>{num(b.pending)} not settled yet</span>}
    </>
  );
}

/** One question: what it asks, how many were issued and settled, and by probability range how many came true, for
 *  our forecasts and each baseline side by side. */
function QuestionCard({ q, baseRates }: { q: NewsTrackQuestion; baseRates: boolean }) {
  const cols: { key: string; label: string; s: NewsTrackScores }[] = [
    { key: "ours", label: "Our forecasts", s: q.forecast },
    ...q.baselines.map((b) => ({ key: b.name, label: b.label, s: b })),
  ];
  // the ranges any column gave a forecast in; the others would be rows of dashes
  const shown = q.forecast.bins.map((_, i) => i).filter((i) => cols.some((c) => c.s.bins[i].given > 0));
  const on = q.question === "q2"
    ? `${count(q.measures, "measure")}, from ${count(q.storylines, "storyline")}`
    : count(q.storylines, "storyline");
  return (
    <section className="card" aria-labelledby={`track-${q.question}`}>
      <div className="stack" style={{ gap: 4 }}>
        <h3 className="h2" id={`track-${q.question}`}>{q.name}</h3>
        <p className="muted s15" style={{ margin: 0 }}>{q.asks}</p>
      </div>
      {q.issued ? (
        <>
          <StackBar parts={parts(q)} />
          <p className="s15" style={{ margin: 0 }}>
            <span className="semibold">{count(q.issued, "forecast")}</span> on {on}. {settledText(q)}
          </p>
          <div className="chart-wrap">
            <table className="data-table">
              <caption className="sr-only">{q.name}: of the forecasts settled in each probability range, how many came true</caption>
              <thead>
                <tr><th scope="col">Probability given</th>{cols.map((c) => <th scope="col" key={c.key}>{c.label}</th>)}</tr>
              </thead>
              <tbody>
                {shown.map((i) => {
                  const b = q.forecast.bins[i];
                  return (
                    <tr key={b.label}>
                      <td><span className="semibold">{b.label}</span><br /><span className="small muted">{rangeText(b)}</span></td>
                      {cols.map((c) => <td key={c.key}><Cell b={c.s.bins[i]} ours={c.key === "ours"} /></td>)}
                    </tr>
                  );
                })}
                <tr>
                  <td><span className="semibold">Brier score</span><br /><span className="small muted">lower is better</span></td>
                  {cols.map((c) => <td key={c.key} className="bold">{c.s.brier == null ? "–" : c.s.brier.toFixed(3)}</td>)}
                </tr>
              </tbody>
            </table>
          </div>
          <p className="track-key">
            <span><RangeTrack lo={0.33} hi={0.66} observed={0.5} />Band: the range of probability given. Dot: how often those forecasts came true. A dot inside its band means the range held.</span>
          </p>
          <ul className="small muted stack" style={{ margin: 0, paddingLeft: 18, gap: 4 }}>
            <li>Each column sorts its own settled forecasts by the probability it gave. Ranges no column used are left out.</li>
            {q.baselines.map((b) => <li key={b.name}><span className="semibold">{b.label}</span>: {b.about}</li>)}
            {baseRates && q.baselines.some((b) => b.name.startsWith("instrument")) && (
              <li>For now our forecasts are these historical rates, so the two columns nearly agree. A model reading
                the news will replace them only where it does better here.</li>
            )}
          </ul>
        </>
      ) : <p className="muted s15" style={{ margin: 0 }}>None issued yet: no thread has called for it so far.</p>}
    </section>
  );
}

function ForecastRow({ f }: { f: NewsTrackItem }) {
  const [label, chip] = OUTCOME[f.outcome];
  return (
    <li className="forecast">
      <div className="chips">
        <span className={chip}>{chip.startsWith("status") && <i aria-hidden />}{label}</span>
        <span className="chip inset">{f.name}</span>
        {f.threads > 1 && <span className="muted">on {f.threads} threads</span>}
      </div>
      <span className="row-title">{f.title ?? "A storyline in the news"}</span>
      <span className="s15">
        {f.p != null && <Meter p={f.p} />}On {fmt(f.issued_at)} we said <span className="bold">{f.p == null ? "–" : chance(f.p)}</span>
        {f.word ? ` (${f.word.toLowerCase()})` : ""}: {f.text.charAt(0).toLowerCase()}{f.text.slice(1)}
      </span>
      <span className="s15">{f.result}</span>
      {f.documents.length > 0 && (
        <ul className="forecast-docs" aria-label="Official documents">
          {f.documents.map((d, i) => (
            <li key={`${d.url}-${i}`} title={d.title ?? undefined}>
              <span className="muted">{fmt(d.date)} · </span>
              {d.url ? <a href={d.url} target="_blank" rel="noreferrer">{d.title}</a> : d.title}
              {d.source ? <span className="muted"> · {d.source}</span> : null}
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

function Header({ d }: { d: NewsTrack | null }) {
  return (
    <section className="stack" style={{ gap: 16, paddingTop: 16 }}>
      <div className="eyebrow">Track record{d?.first_issued ? ` · since ${fmt(d.first_issued)}` : ""}</div>
      <h1 className="h1">Every forecast we make on the news, and how it came out.</h1>
      <p className="lede">
        Each day, every thread about a US measure gets its forecasts. Each is frozen when issued and settled when due
        by the official record: the Federal Register, the White House, CBP and the USITC. None is edited or left out.
      </p>
    </section>
  );
}

const PAGE = 30;

function NewsTrackRecord() {
  const [question, setQuestion] = useState<NewsQuestionKey | "">("");
  const [outcome, setOutcome] = useState<NewsOutcomeFilter | "">("");
  const [offset, setOffset] = useState(0);
  // the last answer stays on screen while a filter or page loads
  const { data: d, error, loading } = useAsync(() => api.newsTrack({ question, outcome, limit: PAGE, offset }), [question, outcome, offset]);
  if (error) return <><Header d={null} /><Problem message={error} /></>;
  if (!d) return <><Header d={null} /><Loading label="Loading the forecasts" /></>;
  if (d.source === "none") {
    return (
      <>
        <Header d={d} />
        <p className="muted">No forecast log is served here yet: the forecast-live service writes it once a day.</p>
      </>
    );
  }
  const baseRates = Object.keys(d.models).length > 0 && Object.keys(d.models).every((m) => m.startsWith("base_rates"));
  const filtered = question !== "" || outcome !== "";
  return (
    <>
      <Header d={d} />
      <section className="card" aria-label="All forecasts">
        <StackBar parts={parts(d)} />
        <p className="s15" style={{ margin: 0 }}>
          <span className="semibold">{count(d.issued, "forecast")}</span> issued on {count(d.days, "day")}, on{" "}
          {count(d.measures, "measure")} and {count(d.storylines, "news storyline")}. {settledText(d)}
        </p>
        {d.settled === 0 && (
          <p className="s15" style={{ margin: 0 }}>
            None has come due yet{d.next_due ? `: the first does on ${fmt(d.next_due)}` : ""}. For the first months most
            forecasts are not yet due, so this page fills in slowly, one settled forecast at a time.
          </p>
        )}
        <p className="small muted" style={{ margin: 0 }}>
          The same forecast shown on several threads about one measure counts once
          {d.threads > d.issued ? ` (${num(d.threads)} shown in all)` : ""}. Daily forecasts of one measure overlap, so
          the number of measures and storylines matters more than the number of forecasts.
        </p>
      </section>

      <section className="stack" style={{ gap: 16 }} aria-label="By question">
        {d.questions.map((q) => <QuestionCard key={q.question} q={q} baseRates={baseRates} />)}
      </section>

      <section className="stack" style={{ gap: 14 }} aria-label="Each forecast">
        <div className="section-head">
          <h2 className="h2">Each forecast</h2>
          <span className="muted s15">Settled ones first, the most recently due first; then the ones still open, the soonest due first.</span>
        </div>
        <div className="row" style={{ gap: 12 }}>
          <div className="row" role="group" aria-label="Question" style={{ gap: 6 }}>
            {QUESTIONS.map(([k, label]) => (
              <button key={k || "all"} type="button" className="seg-btn" aria-pressed={question === k}
                onClick={() => { setQuestion(k); setOffset(0); }}>{label}</button>
            ))}
          </div>
          <div className="row" role="group" aria-label="Outcome" style={{ gap: 6 }}>
            {OUTCOMES.map(([k, label]) => (
              <button key={k || "all"} type="button" className="seg-btn" aria-pressed={outcome === k}
                onClick={() => { setOutcome(k); setOffset(0); }}>{label}</button>
            ))}
          </div>
        </div>
        {d.items.length > 0 ? (
          <ul className="list" aria-busy={loading}>{d.items.map((f) => <ForecastRow key={f.forecast_id} f={f} />)}</ul>
        ) : <p className="muted">{filtered ? "No forecast matches." : "No forecast issued yet."}</p>}
        {d.total > PAGE && (
          <nav className="row" aria-label="Pages of forecasts" style={{ gap: 10, alignItems: "center" }}>
            <button type="button" className="btn-outline" disabled={d.offset === 0} onClick={() => setOffset(Math.max(0, d.offset - PAGE))}>Previous</button>
            <span className="s15 muted">{num(d.offset + 1)}–{num(d.offset + d.items.length)} of {num(d.total)}</span>
            <button type="button" className="btn-outline" disabled={d.offset + PAGE >= d.total} onClick={() => setOffset(d.offset + PAGE)}>Next</button>
          </nav>
        )}
      </section>
    </>
  );
}

// --- the duty cases' backtest (the side line, unchanged) --------------------------------------------------------------

/** Where a skeptical manager lands: settled warnings, calibration, a baseline, honest notes. */
function DutyTrackRecord() {
  const { asOf, link } = useApp();
  const { hash } = useLocation();
  const { data, error } = useAsync(() => api.trackRecord(asOf), [asOf]);
  const [table, toggle] = useTableToggle();
  const [show, setShow] = useState(12);
  const ref = useRef<HTMLElement>(null);
  useEffect(() => { if (data && hash === "#duty-cases") ref.current?.scrollIntoView?.(); }, [data, hash]);
  const head = (
    <div className="stack" style={{ gap: 8, paddingTop: 24 }}>
      <div className="eyebrow">Duty cases · backtest · as of {fmt(asOf)}</div>
      <h2 className="h1">US anti-dumping and countervailing duty cases, 2020 to 2024.</h2>
      <p className="lede">
        A separate, older line: every forecast below was made for a Monday by a model that had not seen that year. A
        forecast counts once its 8 weeks have passed.
      </p>
    </div>
  );
  if (error) return <section id="duty-cases" ref={ref} className="stack" style={{ gap: 24 }}>{head}<Problem message={error} /></section>;
  if (!data) return <section id="duty-cases" ref={ref} className="stack" style={{ gap: 24 }}>{head}<Loading label="Loading the duty cases' track record" /></section>;
  const m = data.main;
  const weak = m.bins.filter((b) => b.note && b.n >= 30);
  const rows: [string, string, Calibration][] = [
    ["Main estimate", data.models.main?.label ?? "", data.main],
    ["Second opinion", data.models.second?.label ?? "", data.second],
    ["Simple baseline", data.models.baseline?.label ?? "", data.baseline],
  ];
  return (
    <section id="duty-cases" ref={ref} className="stack" style={{ gap: 24 }} aria-label="Duty cases, backtest">
      {head}
      <section className="split">
        <div className="card wide">
          <div className="card-head">
            <div className="stack" style={{ gap: 4 }}>
              <h3 className="h2">How often numbers like this are right</h3>
              <p className="muted s15" style={{ margin: 0 }}>
                Main estimate, chance of taking effect within 8 weeks. {m.rows.toLocaleString()} weekly forecasts on {data.cases} cases, {m.events} of which took effect inside their window.
              </p>
            </div>
            {toggle}
          </div>
          {table ? (
            <CalibrationTable bins={m.bins} caption="Calibration of the main estimate" />
          ) : (
            <div className="row" style={{ gap: 24, alignItems: "center" }}>
              <div style={{ flex: "1 1 300px" }}>
                <CalibrationPlot series={[
                  { name: "Main", bins: data.main.bins, style: "main" },
                  { name: "Second opinion", bins: data.second.bins, style: "second" },
                  { name: "Baseline", bins: data.baseline.bins, style: "base" },
                ]} />
              </div>
              <ul className="legend" style={{ flexDirection: "column", flex: "1 1 200px" }}>
                <li><span className="dot" style={{ width: 12, height: 12, background: "var(--main)" }} />Main estimate</li>
                <li><span className="dot" style={{ width: 12, height: 12, border: "2.5px solid var(--ink)" }} />Second opinion</li>
                <li><span style={{ width: 12, height: 12, border: "2px solid var(--muted)" }} />Simple baseline</li>
                <li>On the dashed line: it happened as often as we said. Bigger dots: more forecasts.</li>
              </ul>
            </div>
          )}
          <CalibrationTable bins={m.bins} caption="Main estimate by band" />
        </div>
        <div className="narrow stack" style={{ gap: 16 }}>
          <div className="card">
            <h3 className="h2">Against a simple baseline</h3>
            <p className="muted s15" style={{ margin: 0 }}>Lower is better. Log loss punishes confident misses, which matters when events are rare.</p>
            <table className="data-table" style={{ minWidth: 0 }}>
              <thead><tr><th scope="col">Model</th><th scope="col">Log loss</th><th scope="col">Brier</th></tr></thead>
              <tbody>
                {rows.map(([name, label, c]) => (
                  <tr key={name}><td><span className="semibold">{name}</span><br /><span className="small muted">{label}</span></td><td className="bold">{c.log_loss?.toFixed(3)}</td><td>{c.brier?.toFixed(3)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="card">
            <h3 className="h2">Where we are weak</h3>
            {weak.length ? (
              <ul className="stack s15" style={{ margin: 0, paddingLeft: 18, gap: 6 }}>
                {weak.map((b) => <li key={b.label}>When we said {b.label}: it happened {pct(b.observed)} of the time ({b.n} forecasts). {b.note?.replace("Where we are weak: we", "We")}</li>)}
              </ul>
            ) : <p className="muted s15" style={{ margin: 0 }}>No band is off by more than 5 points.</p>}
            <p className="muted s15" style={{ margin: 0 }}>
              Settlement is provisional: a case counts as in force at the ITC&apos;s final yes vote, not yet checked against the published order.
              Weekly forecasts of one case overlap, so the number of independent cases ({data.cases}) matters more than the number of rows.
            </p>
          </div>
        </div>
      </section>

      <section className="card">
        <h3 className="h2">By measure type</h3>
        <div className="chart-wrap">
        <table className="data-table">
          <thead><tr><th scope="col">Type</th><th scope="col">Cases</th><th scope="col">Forecasts</th><th scope="col">Took effect in window</th><th scope="col">Log loss</th><th scope="col">Brier</th></tr></thead>
          <tbody>
            {Object.entries(data.by_type).map(([k, t]) => (
              <tr key={k}><td>{t.label}</td><td>{t.cases}</td><td>{t.rows.toLocaleString()}</td><td>{t.events}</td><td className="bold">{t.log_loss?.toFixed(3)}</td><td>{t.brier?.toFixed(3)}</td></tr>
            ))}
            <tr><td>Section 301, other US tariffs, non-US measures</td><td colSpan={5} className="muted">Not backtested yet, so no numbers are shown for them.</td></tr>
          </tbody>
        </table>
        </div>
      </section>

      <section className="stack" style={{ gap: 14 }}>
        <div className="section-head">
          <h3 className="h2">Settled warnings</h3>
          <span className="muted s15">{data.settled.length} cases had settled by {fmt(asOf)}. What we said 8 weeks before, for the date it settled.</span>
        </div>
        <ul className="list">
          {data.settled.slice(0, show).map((s) => (
            <li key={s.id}>
              <Link to={link(`/measures/${s.id}`)} className="list-row" style={{ padding: "16px 0", gap: "10px 28px" }}>
                <span className="row-title" style={{ flex: "3 1 260px", minWidth: 0 }}>{s.title}</span>
                {s.outcome === "in_force" ? <span className="chip ink">In force since {fmt(s.date)}</span> : <span className="chip outline">Did not take effect</span>}
                <span className="s15 muted" style={{ flex: "2 1 220px" }}>
                  {s.said_on ? `On ${fmt(s.said_on)} we said ${pct(s.said_main)} by ${fmt(s.date)} (second opinion ${pct(s.said_second)})` : "Settled before our forecasts start (2020)"}
                </span>
              </Link>
            </li>
          ))}
        </ul>
        {data.settled.length > show && <button type="button" className="btn-outline" style={{ alignSelf: "flex-start" }} onClick={() => setShow(show + 24)}>Show more</button>}
      </section>
    </section>
  );
}
