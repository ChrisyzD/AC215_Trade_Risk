import { Link, useSearchParams } from "react-router-dom";

import { api } from "../api";
import { Chevron } from "../components/icons";
import { goodName } from "../components/News";
import { RecordAlertsList } from "../components/RecordAlerts";
import { cap } from "../components/rows";
import { Loading, Problem } from "../components/Shell";
import { countWord, fmt, fmtDay, pct, plural } from "../format";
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
const WEEKS = [4, 12, 26, 52];

/** Two lists: the alerts the official record raises for the reader's goods (the default), and the alerts of the
 *  duty cases of 2018-2024 (?list=duty). */
export function AlertsPage() {
  const { profile } = useApp();
  const [params] = useSearchParams();
  if (!profile) return <Onboarding />;
  return params.get("list") === "duty" ? <DutyAlerts /> : <RecordAlertsPage />;
}

/** What the official record gained for the reader's measures: raised by a document, never by the news. */
function RecordAlertsPage() {
  const { profile, link } = useApp();
  const [params, setParams] = useSearchParams();
  const asked = Number(params.get("weeks"));
  const weeks = WEEKS.includes(asked) ? asked : 12;
  const { data, error } = useAsync(() => (profile ? api.recordAlerts(profile, weeks) : Promise.resolve(null)), [weeks, JSON.stringify(profile)]);
  if (error) return <Problem message={error} />;
  if (!data) return <Loading label="Loading alerts" />;
  const setWeeks = (w: number) => {
    const next = new URLSearchParams(params);
    if (w === 12) next.delete("weeks");
    else next.set("weeks", String(w));
    setParams(next, { replace: true });
  };
  const none = data.source === "none";
  const n = data.total;
  return (
    <>
      <section className="stack" style={{ gap: 16, paddingTop: 16 }}>
        <h1 className="h1">
          {none ? "No official record is served here, so no alert can be raised."
            : n ? `${countWord(n)} ${plural(n, "change")} in the official record on your goods.`
            : "No change in the official record on your goods."}
        </h1>
        {!none && (
          <p className="lede">
            In the {weeks} weeks to {data.as_of ? fmt(data.as_of) : "now"}. An alert is raised when a US measure on your goods gets its
            first official document, takes a new step, gets or changes its start date, or CBP tells the trade how the duties are
            collected. The document raises it, not the news: reports that follow are listed under it.
          </p>
        )}
        {!none && (
          <div className="row" style={{ gap: 8, alignItems: "center", flexWrap: "wrap" }} role="group" aria-label="How far back">
            {WEEKS.map((w) => (
              <button key={w} type="button" className="seg-btn" aria-pressed={w === weeks} onClick={() => setWeeks(w)}>{w} weeks</button>
            ))}
          </div>
        )}
      </section>
      {!none && <RecordAlertsList data={data} name={goodName} home={link("/")} />}
      {!none && n === 0 && (
        <p className="ledger-none muted">
          Nothing the record gained in these weeks is an alert for your goods. <Link to={link("/")}>Your measures</Link> lists
          where each one stands now.
        </p>
      )}
      <section className="stack" style={{ gap: 8 }} aria-label="Duty cases">
        <p className="muted s15" style={{ margin: 0, maxWidth: "76ch" }}>
          The antidumping and countervailing cases of 2018 to 2024 keep their own alerts: a step taken, a deadline close, the
          chance passing 50% before your order.
        </p>
        <Link to={link("/alerts?list=duty")} className="btn-outline" style={{ alignSelf: "flex-start" }}>Alerts of the duty cases, to 2024</Link>
      </section>
    </>
  );
}

/** Only changes that should change plans: a step, a threshold, a deadline, taking effect. */
function DutyAlerts() {
  const { profile, asOf, link } = useApp();
  const { data, error } = useAsync(() => (profile ? api.alerts(profile, asOf, 12) : Promise.resolve(null)), [asOf, JSON.stringify(profile)]);
  if (error) return <Problem message={error} />;
  if (!data) return <Loading label="Loading alerts" />;
  const weeks = [...new Set(data.items.map((a) => a.week))];
  return (
    <>
      <section className="stack" style={{ gap: 16, paddingTop: 16 }}>
        <div className="eyebrow">Alerts of the duty cases · the 12 weeks to {fmt(asOf)}</div>
        <h1 className="h1">{data.items.length ? `${data.items.length} ${data.items.length === 1 ? "change" : "changes"} worth acting on.` : "No alerts in the last 12 weeks."}</h1>
        <p className="lede">
          We interrupt you only for a step taken, a deadline close, the chance passing 50% before your order, or a measure taking effect.
        </p>
        <Link to={link("/alerts")} className="small" style={{ alignSelf: "flex-start" }}>Alerts from the official record, 2025 on</Link>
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
