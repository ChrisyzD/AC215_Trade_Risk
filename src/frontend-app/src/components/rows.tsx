import { Link } from "react-router-dom";

import { fmt, pct } from "../format";
import { useApp } from "../state";
import type { Summary } from "../types";
import { Arrow, Chevron, Trend } from "./icons";
import { StepDots } from "./steps";

export function cap(s: string): string {
  return s ? s[0].toUpperCase() + s.slice(1) : s;
}

function changeText(s: Summary): string {
  const n = s.number;
  if (!n) return "";
  return { up: "up this week", down: "down this week", none: "no change", first: "first reading" }[n.change];
}

function nextText(s: Summary): string {
  if (!s.next) return s.status === "news_only" ? "Next: a first official notice, if it goes ahead" : "";
  const when = s.next.when.replace(/^Next,?\s*/, "");
  return `Next: ${s.next.label.toLowerCase()}${when ? `, ${when}` : ""}`;
}

function NumberCell({ s, onHero = false, size = 28 }: { s: Summary; onHero?: boolean; size?: number }) {
  if (s.status === "news_only")
    return (
      <span className="stack" style={{ flex: "1 1 150px", minWidth: 0 }}>
        <span className="row-num" style={{ fontSize: size * 0.8 }}>No number yet</span>
        <span style={{ fontSize: 13 }} className={onHero ? "on-hero-muted" : "muted"}>nothing official published</span>
      </span>
    );
  if (!s.number) return <span style={{ flex: "1 1 150px" }} />;
  return (
    <span className="stack" style={{ flex: "1 1 150px", minWidth: 0 }}>
      <span className="row-num" style={{ fontSize: size, lineHeight: 1 }}>{pct(s.number.main)}</span>
      <span style={{ fontSize: 13 }} className={onHero ? "on-hero-muted" : "muted"}>{s.number.label} · {changeText(s)}</span>
    </span>
  );
}

/** The blue card for the one change that matters this week. */
export function HeroCard({ s, first = false }: { s: Summary; first?: boolean }) {
  const { link } = useApp();
  const n = s.number;
  return (
    <article className="hero">
      <div className="stack" style={{ flex: "2 1 240px", minWidth: 0, gap: 16 }}>
        {s.status === "news_only" ? (
          <>
            <div className="semibold s15">Early warning</div>
            <div className="hero-num words">No number yet</div>
            <div className="s15 on-hero-muted">We give a number when the first official notice appears.</div>
          </>
        ) : n ? (
          <>
            <div className="semibold s15">{cap(n.label)}</div>
            <div className="hero-num">{pct(n.main)}</div>
            {first || n.p8_main_prev == null ? (
              <div className="s15 semibold">First reading. No change to show yet.</div>
            ) : (
              <div className="row s15 semibold" style={{ alignItems: "center", gap: 8 }}>
                {n.change !== "none" && <Trend dir={n.change === "down" ? "down" : "up"} />}
                <span>
                  {n.change === "up" ? "Up" : n.change === "down" ? "Down" : "No change"}: 8-week outlook {pct(n.p8_main_prev)} to {pct(n.p8_main)}
                </span>
              </div>
            )}
            <div className="pill-dashed">Second opinion: {pct(n.second)}</div>
          </>
        ) : null}
      </div>
      <div className="stack" style={{ flex: "3 1 340px", minWidth: 0, gap: 12 }}>
        {s.reason && !first && <div className="chip on-hero" style={{ alignSelf: "flex-start" }}>{s.reason.split(",")[0]}</div>}
        <h3 className="h2" style={{ fontSize: 28, lineHeight: 1.1, textWrap: "balance" }}>{s.title}</h3>
        {s.touches ? <p className="on-hero-muted" style={{ margin: 0 }}>Touches {s.touches}.</p> : s.followed ? <p className="on-hero-muted" style={{ margin: 0 }}>You follow this measure.</p> : null}
        <p style={{ margin: 0 }}>{s.line}</p>
        <div className="row" style={{ marginTop: "auto", paddingTop: 8, alignItems: "center", gap: "8px 14px" }}>
          <StepDots states={s.steps.states} onHero large />
          <span className="small on-hero-muted">
            {s.steps.done} of {s.steps.total} steps done
          </span>
        </div>
      </div>
      <div className="todo-card" style={{ flex: "2 1 300px" }}>
        <div className="eyebrow link">What to do</div>
        <p className="todo-title">{s.action.text}</p>
        {s.action.by && <div className="pill-flag">{s.action.by}</div>}
        <Link to={link(`/measures/${s.id}`)} className="open-btn">Open measure<Arrow /></Link>
      </div>
    </article>
  );
}

/** One line per measure: what, which goods, the number, the step, the action. */
export function WatchRow({ s }: { s: Summary }) {
  const { link } = useApp();
  return (
    <Link to={link(`/measures/${s.id}`)} className="list-row">
      <span className="stack" style={{ flex: "3 1 260px", minWidth: 0, gap: 2 }}>
        <span className="row-title">{s.title}</span>
        <span className="small muted">{s.touches ? `Touches ${s.touches}` : s.followed ? "You follow this" : `${s.kind} · ${s.countries.map((c) => c.name).join(", ")}`}</span>
      </span>
      <NumberCell s={s} />
      <span className="stack" style={{ flex: "2 1 220px", minWidth: 0, gap: 6 }}>
        <StepDots states={s.steps.states} />
        <span className="small">{s.settled ? (s.settled.outcome === "in_force" ? `In force since ${fmt(s.settled.date)}` : `Ended ${fmt(s.settled.date)}`) : nextText(s)}</span>
      </span>
      <span className="s15" style={{ flex: "2 1 220px", minWidth: 0 }}>{s.action.text}</span>
      <Chevron />
    </Link>
  );
}

export function SettledRow({ s }: { s: Summary }) {
  const { link } = useApp();
  const inForce = s.settled?.outcome === "in_force";
  return (
    <Link to={link(`/measures/${s.id}`)} className="list-row" style={{ padding: "16px 0", gap: "10px 28px" }}>
      <span className="row-title" style={{ flex: "3 1 260px", minWidth: 0 }}>{s.title}</span>
      {inForce ? (
        <span className="chip ink" style={{ flex: "none" }}>In force since {fmt(s.settled!.date)}</span>
      ) : (
        <span className="chip outline" style={{ flex: "none" }}>Did not take effect</span>
      )}
      <span className="s15 muted" style={{ flex: "2 1 220px", minWidth: 0 }}>
        {s.we_said ? `We said ${pct(s.we_said.p)} by ${inForce ? "that date" : fmt(s.we_said.by)}, on ${fmt(s.we_said.week)}` : "No forecast before it settled"}
      </span>
      <span className="semibold s15" style={{ color: "var(--link)" }}>See what we said</span>
    </Link>
  );
}

/** A numbered row for briefs with many changes; the first one is blue. */
export function RankedRow({ s, i }: { s: Summary; i: number }) {
  const { link } = useApp();
  const first = i === 0;
  return (
    <li className={first ? "first" : ""}>
      <Link to={link(`/measures/${s.id}`)} className="ranked-row" style={first ? { padding: "22px 28px" } : undefined}>
        <span className="ranked-n">{i + 1}</span>
        <span className="stack" style={{ flex: "3 1 260px", minWidth: 0, gap: 4 }}>
          {s.reason && <span className={first ? "chip on-hero" : "chip inset"} style={{ alignSelf: "flex-start" }}>{s.reason}</span>}
          <span style={first ? { fontFamily: "var(--display)", fontWeight: 700, fontSize: 21, lineHeight: 1.15 } : { fontWeight: 700, fontSize: 17, lineHeight: 1.25 }}>{s.title}</span>
          <span className={`small ${first ? "on-hero-muted" : "muted"}`}>{s.touches ? `${s.status === "news_only" ? "Would touch" : "Touches"} ${s.touches}` : s.followed ? "You follow this" : ""}</span>
        </span>
        <NumberCell s={s} onHero={first} size={first ? 44 : 28} />
        <span className="stack" style={{ flex: "2 1 220px", minWidth: 0, gap: 6 }}>
          <StepDots states={s.steps.states} onHero={first} />
          <span className="small">{nextText(s)}</span>
        </span>
        <span className="s15" style={{ flex: "2 1 220px", minWidth: 0, fontWeight: first ? 600 : 400 }}>{s.action.text}</span>
        <Chevron color={first ? "var(--on-hero)" : "var(--ink)"} />
      </Link>
    </li>
  );
}
