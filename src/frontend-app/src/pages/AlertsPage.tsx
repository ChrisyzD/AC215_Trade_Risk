import { Link } from "react-router-dom";

import { api } from "../api";
import { Chevron } from "../components/icons";
import { cap } from "../components/rows";
import { Loading, Problem } from "../components/Shell";
import { fmt, fmtDay, pct } from "../format";
import { useApp, useAsync } from "../state";
import type { AlertItem } from "../types";
import { Onboarding } from "./Onboarding";

const KIND: Record<AlertItem["kind"], [string, string]> = {
  in_force: ["Took effect", "chip ink"],
  ended: ["Ended", "chip outline"],
  step: ["Step taken", "chip"],
  crossed: ["Crossed 50%", "chip flag"],
  deadline: ["Deadline near", "chip flag"],
};

/** Only changes that should change plans: a step, a threshold, a deadline, taking effect. */
export function AlertsPage() {
  const { profile, asOf, link } = useApp();
  const { data, error } = useAsync(() => (profile ? api.alerts(profile, asOf, 12) : Promise.resolve(null)), [asOf, JSON.stringify(profile)]);
  if (!profile) return <Onboarding />;
  if (error) return <Problem message={error} />;
  if (!data) return <Loading label="Loading alerts" />;
  const weeks = [...new Set(data.items.map((a) => a.week))];
  return (
    <>
      <section className="stack" style={{ gap: 16, paddingTop: 16 }}>
        <div className="eyebrow">Alerts · the 12 weeks to {fmt(asOf)}</div>
        <h1 className="h1">{data.items.length ? `${data.items.length} ${data.items.length === 1 ? "change" : "changes"} worth acting on.` : "No alerts in the last 12 weeks."}</h1>
        <p className="lede">
          We interrupt you only for a step taken, a deadline close, the chance passing 50% before your order, or a measure taking effect.
        </p>
      </section>
      {weeks.map((w) => (
        <section key={w} className="stack" style={{ gap: 12 }}>
          <div className="section-head"><h2 className="h2" style={{ fontSize: 21 }}>Week of {fmtDay(w)}</h2></div>
          <ul className="list">
            {data.items.filter((a) => a.week === w).map((a) => (
              <li key={a.id}>
                <Link to={link(`/measures/${a.measure}`, a.week)} className="list-row" style={{ alignItems: "flex-start" }}>
                  <span className="stack" style={{ flex: "3 1 300px", minWidth: 0, gap: 6 }}>
                    <span className={KIND[a.kind][1]} style={{ alignSelf: "flex-start" }}>{KIND[a.kind][0]}</span>
                    <span className="row-title">{a.what}{a.kind === "step" ? ` (${fmt(a.when)})` : ""}</span>
                    <span className="small muted">{a.title}{a.touches ? `. Touches ${a.touches}.` : ""}</span>
                  </span>
                  <span className="stack" style={{ flex: "2 1 220px", minWidth: 0, gap: 2 }}>
                    <span className="eyebrow">For your date</span>
                    <span className="s15">{a.number ? `${pct(a.number.main)} ${a.number.label}` : a.line}</span>
                  </span>
                  <span className="stack" style={{ flex: "2 1 240px", minWidth: 0, gap: 2 }}>
                    <span className="eyebrow">What to do</span>
                    <span className="s15">{cap(a.action.text)}{a.action.by ? ` ${a.action.by}.` : ""}</span>
                  </span>
                  <Chevron />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ))}
      <p className="muted s15" style={{ margin: 0 }}>Each alert opens the measure as it was on that Monday.</p>
    </>
  );
}
