import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../api";
import { DemoBanner, DemoTag, Empty, ErrorBox, Loading } from "../components/ui";
import { useApp } from "../context";
import { addDays, fmtDate, pct } from "../format";
import type { Alert } from "../types";
import { useAsync } from "../useAsync";
import { NeedProfile } from "./NeedProfile";

const RANGES = [
  { key: "7", label: "Last 7 days", days: 7 },
  { key: "30", label: "Last 30 days", days: 30 },
  { key: "all", label: "All", days: null },
];

function change(a: Alert, label: (k: string, c: string) => string): string {
  if (a.trigger === "effective_date_near" && a.days_to_effective !== null) {
    return a.days_to_effective === 0 ? "takes effect today" : `takes effect in ${a.days_to_effective} days`;
  }
  if (a.trigger === "probability_crossed") return `${pct(a.from_prob)} → ${pct(a.to_prob)}`;
  if (a.from_stage) return `${label("stage", a.from_stage)} → ${label("stage", a.to_stage)}`;
  return label("stage", a.to_stage);
}

export default function AlertsPage() {
  const { profile, asOf, label } = useApp();
  const [range, setRange] = useState("30");
  const days = RANGES.find((r) => r.key === range)?.days ?? null;
  const since = asOf && days !== null ? addDays(asOf, -days) : undefined;
  const { data, error, loading } = useAsync(
    () => (profile && asOf ? api.alerts(profile.profile_id, asOf, since) : null),
    [profile?.profile_id, profile?.updated_at, asOf, since],
  );

  if (!profile) return <NeedProfile what="alerts" />;
  return (
    <div className="page">
      <header className="page-head split">
        <div>
          <p className="eyebrow">Alerts</p>
          <h1>Serious changes to events that match you</h1>
          <p className="muted">
            Sent when a matched event advances or reverts a stage, nears its effective date, crosses 50%, or first
            appears already passed. Severity alone never sends an alert.
          </p>
        </div>
        <label className="field compact" htmlFor="range">
          <span>Show</span>
          <select id="range" value={range} onChange={(e) => setRange(e.target.value)}>
            {RANGES.map((r) => (
              <option key={r.key} value={r.key}>
                {r.label}
              </option>
            ))}
          </select>
        </label>
      </header>
      {loading && <Loading />}
      {error && <ErrorBox error={error} />}
      {data && (
        <>
          <DemoBanner meta={data.meta} />
          {data.items.length === 0 ? (
            <Empty>Nothing serious changed for your products and countries in this period.</Empty>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Issued</th>
                    <th>What happened</th>
                    <th>Event</th>
                    <th>Change</th>
                    <th>Suggested action</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((a) => (
                    <tr key={a.alert_id}>
                      <td className="mono">{fmtDate(a.issued_at)}</td>
                      <td>
                        <span className={`chip trigger t-${a.trigger}`}>{a.trigger_label}</span>
                      </td>
                      <td className="wrap">
                        <Link to={`/events/${a.event_id}`}>{a.title}</Link> {a.synthetic && <DemoTag />}
                      </td>
                      <td>{change(a, label)}</td>
                      <td className="wrap" title={a.action.text}>
                        {a.action.title}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}
