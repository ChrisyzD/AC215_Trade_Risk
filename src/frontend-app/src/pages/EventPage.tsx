import { Link, useParams } from "react-router-dom";

import { api } from "../api";
import { ProbabilityHistory } from "../components/charts";
import { DemoTag, EffectiveDate, ErrorBox, ImpactChip, Loading, Markets, ProbabilityBar, Section, SeverityChip, StageLadder } from "../components/ui";
import { useApp } from "../context";
import { addDays, fmtDate, fmtDateTime, pct } from "../format";
import type { EventVersion } from "../types";
import { useAsync } from "../useAsync";

function whatChanged(v: EventVersion, prev: EventVersion | undefined, label: (k: string, c: string) => string): string {
  if (!prev) return "First seen";
  const out: string[] = [];
  if (prev.stage !== v.stage) out.push(`Stage ${label("stage", prev.stage)} → ${label("stage", v.stage)}`);
  if (Math.abs(prev.prob_in_force_within_8w - v.prob_in_force_within_8w) >= 0.005)
    out.push(`Probability ${pct(prev.prob_in_force_within_8w)} → ${pct(v.prob_in_force_within_8w)}`);
  if (prev.expected_effective_date !== v.expected_effective_date)
    out.push(`Effective date ${fmtDate(v.expected_effective_date)}`);
  if (prev.severity !== v.severity) out.push(`Severity ${prev.severity} → ${v.severity}`);
  return out.join(" · ") || "New sources, no change";
}

export default function EventPage() {
  const { id = "" } = useParams();
  const { asOf, label } = useApp();
  const { data: e, error, loading } = useAsync(() => (asOf ? api.event(id, asOf) : null), [id, asOf]);

  if (loading) return <Loading what="Loading event" />;
  if (error)
    return (
      <div className="page">
        <ErrorBox error={error} />
        <Link to="/explorer">Back to the explorer</Link>
      </div>
    );
  if (!e) return null;

  const latest = e.versions[e.versions.length - 1];
  const real = e.versions.filter((v) => !v.synthetic);
  const wholeEventSynthetic = e.provenance.kind === "synthetic";
  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">
          <Link to="/explorer">Explorer</Link> / Event
        </p>
        <h1>{e.title}</h1>
        <div className="facts">
          <span>
            Implementer {label("country", e.implementer)}
          </span>
          <Markets implementer={e.implementer} affected={e.affected_markets} />
          <span>
            {label("instrument_group", e.instrument_group)} · {e.direction}
          </span>
          {e.hs_codes.length > 0 && <span className="mono">HS {e.hs_codes.join(", ")}</span>}
          <EffectiveDate iso={e.expected_effective_date} />
          <SeverityChip severity={e.severity} />
          <ImpactChip channel={e.impact_channel} />
          {e.synthetic && <DemoTag />}
        </div>
      </header>

      {(wholeEventSynthetic || real.length < e.versions.length) && (
        <div className="banner" role="note">
          {wholeEventSynthetic
            ? "This whole event is synthetic. It exists so the report card has settled warnings to show."
            : `Only the latest version comes from the model run of ${real[0]?.as_of ?? "the baseline"}. Earlier versions are synthetic, made so the history has something to show.`}
        </div>
      )}

      <div className="two-col">
        <div className="card stack">
          <StageLadder stage={e.stage} />
          <ProbabilityBar p={e.prob_in_force_within_8w} />
          <p>{latest.measure_summary}</p>
          <p className="small muted">
            <b>Why this probability:</b> {latest.probability_rationale}
          </p>
          <p className="small muted">Products as reported: {e.product_text}</p>
        </div>
        <div className="card stack">
          <h2 className="h3">Probability by version</h2>
          <ProbabilityHistory versions={e.versions} />
        </div>
      </div>

      <div className="two-col">
        <div className="card stack">
          <h2 className="h3">Official record</h2>
          {e.gta.status === "linked" && e.gta.url ? (
            <a href={e.gta.url} target="_blank" rel="noreferrer">
              Global Trade Alert intervention {e.gta.intervention_id}
            </a>
          ) : (
            <p className="muted">Not linked to a Global Trade Alert intervention yet.</p>
          )}
        </div>
        <div className="card stack">
          <h2 className="h3">Settlement</h2>
          {e.settlement ? (
            <p>
              <b>{e.settlement.outcome.replace(/_/g, " ")}</b> on {fmtDate(e.settlement.settled_at)}
              {e.settlement.actual_effective_date && <> · in force from {fmtDate(e.settlement.actual_effective_date)}</>}
              <br />
              <span className="small muted">{e.settlement.note}</span>
            </p>
          ) : (
            <p className="muted">
              Settles at +8 weeks ({fmtDate(latest.horizon_end)}) and +12 weeks ({fmtDate(addDays(latest.as_of, 84))})
              against Global Trade Alert and WTO ePing.
            </p>
          )}
        </div>
      </div>

      <Section title="Version history" count={e.versions.length}>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Version</th>
                <th>As of</th>
                <th>Stage</th>
                <th className="num">Probability</th>
                <th>Severity</th>
                <th>What changed</th>
              </tr>
            </thead>
            <tbody>
              {[...e.versions].reverse().map((v, i, arr) => (
                <tr key={v.version_no}>
                  <td>
                    v{v.version_no} {v.synthetic && <span className="muted small">synthetic</span>}
                  </td>
                  <td className="mono">{v.as_of}</td>
                  <td>{label("stage", v.stage)}</td>
                  <td className="num">{pct(v.prob_in_force_within_8w)}</td>
                  <td>{v.severity}</td>
                  <td className="wrap">{whatChanged(v, arr[i + 1], label)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>

      <Section title="Evidence timeline" count={e.evidence.length}>
        <ol className="timeline">
          {[...e.timeline].reverse().map((t) => {
            const ev = t.kind === "evidence" ? e.evidence.find((x) => x.gkg_record_id === t.ref_id) : undefined;
            return (
              <li key={`${t.kind}-${t.ref_id}`} className={`tl ${t.kind}`}>
                <time dateTime={t.at}>{t.kind === "evidence" ? fmtDateTime(t.at) : fmtDate(t.at)}</time>
                {ev && !ev.synthetic ? (
                  <a href={ev.url} target="_blank" rel="noreferrer">
                    <span className="ev-source">{ev.source}</span> {t.label}
                  </a>
                ) : (
                  <span>
                    {t.label} {t.synthetic && <span className="muted small">(synthetic)</span>}
                  </span>
                )}
              </li>
            );
          })}
        </ol>
        <p className="small muted">Each source shows when GDELT made it available. A version only uses sources available before its date.</p>
      </Section>
    </div>
  );
}
