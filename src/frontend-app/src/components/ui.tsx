import type { ReactNode } from "react";

import { useApp } from "../context";
import { fmtDate, pct } from "../format";
import type { Meta, Severity, Stage } from "../types";

const STAGES: Stage[] = ["rumor", "proposal", "passed", "in_force"];

export function StageLadder({ stage }: { stage: Stage }) {
  const { label } = useApp();
  const at = STAGES.indexOf(stage);
  return (
    <ol className="ladder" aria-label={`Stage: ${label("stage", stage)}`}>
      {STAGES.map((s, i) => (
        <li key={s} className={i < at ? "done" : i === at ? "now" : ""} aria-current={i === at ? "step" : undefined}>
          {label("stage", s)}
        </li>
      ))}
    </ol>
  );
}

export function ProbabilityBar({ p, caption = "In force within 8 weeks" }: { p: number; caption?: string }) {
  return (
    <div className="prob">
      <span className="prob-caption">{caption}</span>
      <span className="bar" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(p * 100)}>
        <i style={{ width: `${Math.round(p * 100)}%` }} />
      </span>
      <b className="prob-value">{pct(p)}</b>
    </div>
  );
}

const SEV_ICON: Record<Severity, string> = { low: "○", medium: "◐", high: "●" };

export function SeverityChip({ severity }: { severity: Severity }) {
  return (
    <span className={`chip sev-${severity}`}>
      <span aria-hidden="true">{SEV_ICON[severity]}</span> {severity[0].toUpperCase() + severity.slice(1)} severity
    </span>
  );
}

export function Chip({ children, kind = "", title }: { children: ReactNode; kind?: string; title?: string }) {
  return (
    <span className={`chip ${kind}`} title={title}>
      {children}
    </span>
  );
}

export function ImpactChip({ channel }: { channel: string | null }) {
  const { label } = useApp();
  if (!channel) return null;
  return <Chip kind="impact">{label("impact_channel", channel)}</Chip>;
}

export function DemoTag() {
  return (
    <Chip kind="demo" title="Contains synthetic demo data">
      Demo data
    </Chip>
  );
}

export function DemoBanner({ meta, text }: { meta?: Meta; text?: string }) {
  if (!text && !meta?.demo_data) return null;
  return (
    <div className="banner" role="note">
      {text ?? meta?.note}
    </div>
  );
}

export function Loading({ what = "Loading" }: { what?: string }) {
  return <p className="status">{what}…</p>;
}

export function ErrorBox({ error }: { error: Error }) {
  return (
    <div className="status error" role="alert">
      {error.message}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}

export function Markets({ implementer, affected }: { implementer: string; affected: string[] }) {
  const { label } = useApp();
  const named = affected.map((m) => (m === "other" ? "others" : m)).join(", ");
  return (
    <span title={`${label("country", implementer)} → ${affected.map((m) => label("country", m)).join(", ")}`}>
      {implementer}
      {affected.length > 0 && <> → {named}</>}
    </span>
  );
}

export function EffectiveDate({ iso }: { iso: string | null }) {
  if (!iso) return null;
  return <span>Effective {fmtDate(iso)}</span>;
}

export function Section({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  return (
    <section className="section">
      <h2 className="section-label">
        {title}
        {count !== undefined && <span className="count">{count}</span>}
      </h2>
      {children}
    </section>
  );
}
