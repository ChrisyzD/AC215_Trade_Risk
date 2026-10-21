import { useState } from "react";

import { api } from "../api";
import { CalibrationChart } from "../components/charts";
import { DemoBanner, ErrorBox, Loading, Section } from "../components/ui";
import { useApp } from "../context";
import { fmtDate, num, pct } from "../format";
import type { ReportCardCell } from "../types";
import { useAsync } from "../useAsync";

export default function ReportCardPage() {
  const { asOf, label } = useApp();
  const [group, setGroup] = useState<"market" | "instrument">("market");
  const { data: rc, error, loading } = useAsync(() => (asOf ? api.reportCard(asOf) : null), [asOf]);

  const rows: ReportCardCell[] = rc ? (group === "market" ? rc.by_market : rc.by_instrument) : [];
  const keyLabel = (k: string) => (group === "market" ? label("country", k) : label("instrument_group", k));

  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">Report card · public</p>
        <h1>How our warnings turned out</h1>
        <p className="muted">
          Every published warning is checked against the official record 8 weeks later. This page shows how many came
          true, how much notice they gave, and whether the probabilities were honest.
        </p>
      </header>
      {loading && <Loading />}
      {error && <ErrorBox error={error} />}
      {rc && (
        <>
          <DemoBanner text={rc.note} />
          <div className="stats">
            <div className="stat">
              <span className="stat-label">Eligible warnings</span>
              <b>{rc.totals.eligible}</b>
              <span className="small muted">of {rc.totals.issued} issued</span>
            </div>
            <div className="stat">
              <span className="stat-label">Came true within 8 weeks</span>
              <b>{pct(rc.totals.hit_rate)}</b>
              <span className="small muted">{rc.totals.materialized} warnings</span>
            </div>
            <div className="stat">
              <span className="stat-label">Median notice</span>
              <b>{rc.totals.median_lead_time_days ?? "—"} days</b>
              <span className="small muted">before taking effect</span>
            </div>
            <div className="stat">
              <span className="stat-label">Brier score, lower is better</span>
              <b>{num(rc.calibration.model_brier)}</b>
              <span className="small muted">baseline {num(rc.calibration.baseline_brier)}</span>
            </div>
          </div>

          <Section title="Breakdown">
            <div className="row">
              <div className="toggle" role="group" aria-label="Group by">
                <button aria-pressed={group === "market"} onClick={() => setGroup("market")}>
                  By market
                </button>
                <button aria-pressed={group === "instrument"} onClick={() => setGroup("instrument")}>
                  By instrument
                </button>
              </div>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>{group === "market" ? "Market" : "Instrument"}</th>
                    <th className="num">Issued</th>
                    <th className="num">Eligible</th>
                    <th className="num">Came true</th>
                    <th className="num">Hit rate</th>
                    <th className="num">Mean predicted</th>
                    <th className="num">Median notice</th>
                    <th className="num">Brier</th>
                    <th className="num">Baseline Brier</th>
                  </tr>
                </thead>
                <tbody>
                  {[...rows, rc.totals].map((c) => (
                    <tr key={c.key} className={c.key === "all" ? "total" : ""}>
                      <td>{c.key === "all" ? "All" : keyLabel(c.key)}</td>
                      <td className="num">{c.issued}</td>
                      <td className="num">{c.eligible}</td>
                      <td className="num">{c.materialized}</td>
                      <td className="num">{pct(c.hit_rate)}</td>
                      <td className="num">{pct(c.mean_predicted_prob)}</td>
                      <td className="num">{c.median_lead_time_days !== null ? `${c.median_lead_time_days} d` : "—"}</td>
                      <td className="num">{num(c.brier)}</td>
                      <td className="num">{num(c.baseline_brier)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="small muted">{rc.eligibility_rule}</p>
          </Section>

          <Section title="Calibration">
            <div className="two-col">
              <CalibrationChart model={rc.calibration.model} baseline={rc.calibration.baseline} />
              <div className="stack">
                <p>
                  A well-calibrated forecaster's 30% warnings come true about 30% of the time, so its points sit on the
                  dashed line. {rc.calibration.baseline_description}
                </p>
                <div className="table-wrap">
                  <table>
                    <caption className="visually-hidden">Calibration bins for the model</caption>
                    <thead>
                      <tr>
                        <th>Predicted</th>
                        <th className="num">Warnings</th>
                        <th className="num">Mean predicted</th>
                        <th className="num">Came true</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rc.calibration.model.map((b) => (
                        <tr key={b.lo}>
                          <td>
                            {pct(b.lo)}–{pct(b.hi)}
                          </td>
                          <td className="num">{b.n}</td>
                          <td className="num">{pct(b.mean_predicted)}</td>
                          <td className="num">{pct(b.observed_rate)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </Section>

          <p className="small muted">
            Still open: {rc.pending.events} real events with {rc.pending.eligible} eligible warnings. The first settles
            on {fmtDate(rc.pending.earliest_settlement)}.
          </p>
        </>
      )}
    </div>
  );
}
