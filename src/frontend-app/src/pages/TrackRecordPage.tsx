import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../api";
import { CalibrationPlot, CalibrationTable, useTableToggle } from "../components/charts";
import { Loading, Problem } from "../components/Shell";
import { fmt, pct } from "../format";
import { useApp, useAsync } from "../state";
import type { Calibration } from "../types";

/** Where a skeptical manager lands: settled warnings, calibration, a baseline, honest notes. */
export function TrackRecordPage() {
  const { asOf, link } = useApp();
  const { data, error } = useAsync(() => api.trackRecord(asOf), [asOf]);
  const [table, toggle] = useTableToggle();
  const [show, setShow] = useState(12);
  if (error) return <Problem message={error} />;
  if (!data) return <Loading label="Loading the track record" />;
  const m = data.main;
  const weak = m.bins.filter((b) => b.note && b.n >= 30);
  const rows: [string, string, Calibration][] = [
    ["Main estimate", data.models.main?.label ?? "", data.main],
    ["Second opinion", data.models.second?.label ?? "", data.second],
    ["Simple baseline", data.models.baseline?.label ?? "", data.baseline],
  ];
  return (
    <>
      <section className="stack" style={{ gap: 16, paddingTop: 16 }}>
        <div className="eyebrow">Track record · as of {fmt(asOf)}</div>
        <h1 className="h1">When we say a number, here is how often it happened.</h1>
        <p className="lede">
          Every forecast below was made for a Monday by a model that had not seen that year. A forecast counts once its 8 weeks have passed.
        </p>
      </section>

      <section className="split">
        <div className="card wide">
          <div className="card-head">
            <div className="stack" style={{ gap: 4 }}>
              <h2 className="h2">How often numbers like this are right</h2>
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
            <h2 className="h2">Against a simple baseline</h2>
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
            <h2 className="h2">Where we are weak</h2>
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
        <h2 className="h2">By measure type</h2>
        <table className="data-table">
          <thead><tr><th scope="col">Type</th><th scope="col">Cases</th><th scope="col">Forecasts</th><th scope="col">Took effect in window</th><th scope="col">Log loss</th><th scope="col">Brier</th></tr></thead>
          <tbody>
            {Object.entries(data.by_type).map(([k, t]) => (
              <tr key={k}><td>{t.label}</td><td>{t.cases}</td><td>{t.rows.toLocaleString()}</td><td>{t.events}</td><td className="bold">{t.log_loss?.toFixed(3)}</td><td>{t.brier?.toFixed(3)}</td></tr>
            ))}
            <tr><td>Section 301, other US tariffs, non-US measures</td><td colSpan={5} className="muted">Not backtested yet, so no numbers are shown for them.</td></tr>
          </tbody>
        </table>
      </section>

      <section className="stack" style={{ gap: 14 }}>
        <div className="section-head">
          <h2 className="h2">Settled warnings</h2>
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
    </>
  );
}
