import { Link } from "react-router-dom";

import { useApp } from "../context";
import type { BriefItem, EventSummary } from "../types";
import { EvidenceList } from "./EvidenceList";
import { DemoTag, EffectiveDate, ImpactChip, Markets, ProbabilityBar, SeverityChip, StageLadder } from "./ui";

/** One event in the weekly brief: what it is, how likely, why it matches, and what to do. */
export function EventCard({ item }: { item: BriefItem }) {
  const { label } = useApp();
  const e = item.event;
  const changed = item.change.kind !== "unchanged";
  return (
    <article className="card event-card" aria-labelledby={`t-${e.event_id}`}>
      <header className="card-head">
        <h3 id={`t-${e.event_id}`}>
          <Link to={`/events/${e.event_id}`}>{e.title}</Link>
        </h3>
        <span className={`chip change ${changed ? "on" : ""}`}>{item.change.label}</span>
      </header>
      <div className="facts">
        <Markets implementer={e.implementer} affected={e.affected_markets} />
        <span>
          {label("instrument_group", e.instrument_group)} · {e.direction}
        </span>
        <EffectiveDate iso={e.expected_effective_date} />
        <SeverityChip severity={e.severity} />
        <ImpactChip channel={item.impact_channel} />
        {e.synthetic && <DemoTag />}
      </div>
      <StageLadder stage={e.stage} />
      <ProbabilityBar p={e.prob_in_force_within_8w} />
      <div className="action">
        <b>Suggested action: {item.action.title}</b>
        <span>{item.action.text}</span>
      </div>
      <p className="why small muted">Why you see this: {item.match.reasons.join("; ")}.</p>
      <EvidenceList items={item.evidence} more={e.evidence_count - item.evidence.length} />
    </article>
  );
}

/** A compact row for the explorer. */
export function EventRow({ e }: { e: EventSummary }) {
  const { label } = useApp();
  return (
    <article className="card event-row">
      <h3>
        <Link to={`/events/${e.event_id}`}>{e.title}</Link>
      </h3>
      <div className="facts">
        <Markets implementer={e.implementer} affected={e.affected_markets} />
        <span>{label("instrument_group", e.instrument_group)}</span>
        <span>
          {label("stage", e.stage)} · {Math.round(e.prob_in_force_within_8w * 100)}%
        </span>
        <SeverityChip severity={e.severity} />
        {e.settled && <span className="chip">Settled</span>}
        {e.synthetic && <DemoTag />}
      </div>
      <StageLadder stage={e.stage} />
      <p className="small muted">
        {e.version_count} version{e.version_count === 1 ? "" : "s"} · {e.evidence_count} source
        {e.evidence_count === 1 ? "" : "s"} · updated {e.last_updated}
      </p>
    </article>
  );
}
