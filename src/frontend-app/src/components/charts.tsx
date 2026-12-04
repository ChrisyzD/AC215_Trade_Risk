import { useState, type ReactNode } from "react";

import { addDays, daysBetween, fmt, monthName, parse, pct, pctNum } from "../format";
import type { Band, CalBin, CurvePoint, NewsItem, OfficialItem } from "../types";

/** "Show as table" toggle: every chart has a text or table equivalent (WCAG 1.1.1). */
export function useTableToggle(): [boolean, ReactNode] {
  const [table, setTable] = useState(false);
  return [
    table,
    <button key="t" type="button" className="btn-outline sm" aria-pressed={table} onClick={() => setTable(!table)}>
      {table ? "Show as chart" : "Show as table"}
    </button>,
  ];
}

function scaleX(start: string, end: string, x0: number, x1: number) {
  const span = Math.max(1, daysBetween(start, end));
  return (d: string) => x0 + (daysBetween(start, d) / span) * (x1 - x0);
}

function yMaxOf(values: number[]): number {
  return Math.max(...values, 0) > 0.75 ? 1.0 : 0.8;
}

const T = { muted: { fill: "var(--muted)", fontSize: 12 }, ink: { fill: "var(--ink)", fontSize: 13, fontWeight: 600 } } as const;

function poly(pts: [number, number][]): string {
  return pts.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
}

export interface RoadProps {
  points: CurvePoint[];
  target: { date: string; label: string; own: boolean };
  next?: { label: string; due: string | null } | null;
  quietUntil?: string | null;
  outcome?: { date: string; label: string } | null;
  startLabel?: string;
}

/** P(in force by each date), seen from one Monday, up to a little past the user's date. */
export function RoadChart({ points, target, next, quietUntil, outcome, startLabel }: RoadProps) {
  if (!points.length) return null;
  const start = points[0].date;
  const end = points[points.length - 1].date;
  const X = scaleX(start, end, 40, 720);
  const yMax = yMaxOf(points.flatMap((p) => [p.main, p.second]));
  const Y = (p: number) => 260 - (p / yMax) * 220;
  const before = points.filter((p) => p.date <= target.date);
  const after = points.filter((p) => p.date >= target.date);
  const tx = X(target.date);
  const atT = before[before.length - 1];
  const ticks = [start];
  // every four weeks, or every eight, twelve... when the order is so far off that the dates would run together
  const every = 28 * Math.max(1, Math.ceil(76 / (X(addDays(start, 28)) - X(start))));
  for (let d = addDays(start, every); d < target.date; d = addDays(d, every)) if (X(target.date) - X(d) > 76) ticks.push(d);
  ticks.push(target.date);
  const p8Date = addDays(start, 56);
  const p8 = points.find((p) => p.date === p8Date);
  const flagLeft = tx > 600;
  const showNext = next?.due && next.due > start && next.due < end && !outcome;
  const grid = yMax >= 1 ? [0.25, 0.5, 0.75, 1] : [0.25, 0.5, 0.75];
  const label = `Main estimate by date: ${points.filter((_, i) => i % 2 === 0 || points[i].date === target.date)
    .map((p) => `${pctNum(p.main)} percent by ${fmt(p.date)}`).join(", ")}. Second opinion: ${pctNum(atT.second)} percent by ${fmt(target.date)}.`;
  return (
    <svg viewBox="0 0 760 310" className="chart" style={{ minWidth: 620 }} role="img" aria-label={label}>
      {grid.map((g) => (
        <g key={g}>
          <line x1={40} x2={720} y1={Y(g)} y2={Y(g)} style={{ stroke: "var(--line)" }} />
          <text x={32} y={Y(g) + 4} textAnchor="end" style={T.muted}>{g === 0.75 || g === 1 ? `${g * 100}%` : g * 100}</text>
        </g>
      ))}
      <line x1={40} x2={720} y1={260} y2={260} style={{ stroke: "var(--ink)", strokeWidth: 2 }} />
      <text x={32} y={264} textAnchor="end" style={T.muted}>0</text>
      {outcome && X(outcome.date) <= 720 && (
        <>
          <rect x={X(outcome.date)} y={40} width={720 - X(outcome.date)} height={220} style={{ fill: "var(--ink)", fillOpacity: 0.06 }} />
          <line x1={X(outcome.date)} x2={X(outcome.date)} y1={40} y2={260} style={{ stroke: "var(--ink)", strokeWidth: 2 }} />
          <text x={X(outcome.date) - 6} y={36} textAnchor="end" style={T.ink}>{outcome.label}</text>
        </>
      )}
      {showNext && (
        <>
          <rect x={X(next!.due!) - 10} y={40} width={20} height={220} style={{ fill: "var(--ink)", fillOpacity: 0.08 }} />
          <text x={X(next!.due!)} y={32} textAnchor="middle" style={T.ink}>{next!.label}, around here</text>
        </>
      )}
      <text x={40} y={32} style={T.ink}>{startLabel ?? `Today, ${fmt(start, start)}`}</text>
      <path d={`M${poly(before.map((p) => [X(p.date), Y(p.main)])).replace(/ /g, " L")} L${tx},260 L40,260 Z`} style={{ fill: "var(--main)", fillOpacity: 0.14 }} />
      <polyline points={poly(after.map((p) => [X(p.date), Y(p.second)]))} style={{ fill: "none", stroke: "var(--ink)", strokeWidth: 3, strokeDasharray: "1 8", strokeLinecap: "round", strokeOpacity: 0.45 }} />
      <polyline points={poly(after.map((p) => [X(p.date), Y(p.main)]))} style={{ fill: "none", stroke: "var(--main)", strokeWidth: 6, strokeLinecap: "round", strokeOpacity: 0.4 }} />
      <polyline points={poly(before.map((p) => [X(p.date), Y(p.second)]))} style={{ fill: "none", stroke: "var(--ink)", strokeWidth: 3, strokeDasharray: "1 8", strokeLinecap: "round", strokeLinejoin: "round" }} />
      <polyline points={poly(before.map((p) => [X(p.date), Y(p.main)]))} style={{ fill: "none", stroke: "var(--main)", strokeWidth: 6, strokeLinecap: "round", strokeLinejoin: "round" }} />
      {points.filter((p) => p.date !== target.date && p.second > 0.005).map((p) => (
        <circle key={`s${p.date}`} cx={X(p.date)} cy={Y(p.second)} r={3.5} style={{ fill: "var(--surface)", stroke: "var(--ink)", strokeWidth: 2, strokeOpacity: p.date > target.date ? 0.45 : 1 }} />
      ))}
      {points.filter((p) => p.date !== target.date && p.main > 0.005).map((p) => (
        <circle key={`m${p.date}`} cx={X(p.date)} cy={Y(p.main)} r={2.5} style={{ fill: "var(--surface)" }} />
      ))}
      <line x1={tx} x2={tx} y1={16} y2={260} style={{ stroke: "var(--ink)", strokeWidth: 2 }} />
      <rect x={flagLeft ? tx - 150 : tx} y={16} width={150} height={30} rx={6} style={{ fill: "var(--flag)" }} />
      <text x={flagLeft ? tx - 140 : tx + 10} y={36} style={{ fill: "var(--on-flag)", fontSize: 13, fontWeight: 700 }}>
        {target.own ? `Your order, ${fmt(target.date, start)}` : `8 weeks, ${fmt(target.date, start)}`}
      </text>
      <circle cx={tx} cy={Y(atT.main)} r={9} style={{ fill: "var(--main)", stroke: "var(--surface)", strokeWidth: 3 }} />
      <circle cx={tx} cy={Y(atT.second)} r={7} style={{ fill: "var(--surface)", stroke: "var(--ink)", strokeWidth: 3 }} />
      <text x={tx - 14} y={Math.min(Y(atT.main) - 12, 250)} textAnchor="end" style={{ fill: "var(--link)", fontFamily: "var(--display)", fontSize: 24, fontWeight: 700 }}>{pct(atT.main)}</text>
      <text x={tx - 14} y={Math.max(Y(atT.second) - 13, 60)} textAnchor="end" style={T.ink}>{pct(atT.second)} second opinion</text>
      {p8 && p8Date < target.date && !outcome && (
        <text x={X(p8Date) + 8} y={Math.min(Y(p8.main) + 28, 252)} style={T.ink}>{pct(p8.main)} by {fmt(p8Date, start)}</text>
      )}
      {after.length > 1 && (
        <>
          <text x={X(after[after.length - 1].date) + 8} y={Y(after[after.length - 1].main) + 4} style={T.muted}>{pct(after[after.length - 1].main)}</text>
          <text x={X(after[after.length - 1].date) + 8} y={Y(after[after.length - 1].second) + 4} style={T.muted}>{pct(after[after.length - 1].second)}</text>
        </>
      )}
      {ticks.map((d, i) => (
        <g key={d}>
          <line x1={X(d)} x2={X(d)} y1={260} y2={267} style={{ stroke: "var(--ink)", strokeWidth: 2 }} />
          <text x={X(d)} y={284} textAnchor={i === 0 ? "start" : "middle"} style={T.muted}>{fmt(d, start)}</text>
        </g>
      ))}
      {quietUntil && quietUntil > start && quietUntil < end && !outcome && (
        <>
          <line x1={40} x2={X(quietUntil)} y1={298} y2={298} style={{ stroke: "var(--muted)", strokeWidth: 2 }} />
          <line x1={40} x2={40} y1={293} y2={303} style={{ stroke: "var(--muted)", strokeWidth: 2 }} />
          <line x1={X(quietUntil)} x2={X(quietUntil)} y1={293} y2={303} style={{ stroke: "var(--muted)", strokeWidth: 2 }} />
          <text x={X(quietUntil) + 10} y={302} style={T.muted}>Until about {fmt(quietUntil, start)}: 0% a week in past cases</text>
        </>
      )}
    </svg>
  );
}

export function CurveTable({ points, target }: { points: CurvePoint[]; target: string }) {
  return (
    <table className="data-table">
      <caption className="sr-only">Chance the duties are in force by each date</caption>
      <thead><tr><th scope="col">By</th><th scope="col">Main estimate</th><th scope="col">Second opinion</th></tr></thead>
      <tbody>
        {points.map((p) => (
          <tr key={p.date} className={p.date === target ? "hl" : ""}>
            <td>{fmt(p.date)}{p.date === target ? " (your date)" : ""}</td>
            <td className="bold">{pct(p.main)}</td>
            <td>{pct(p.second)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export interface WhyProps {
  today: string;
  target: { date: string; own: boolean };
  past: CurvePoint[];
  curve: CurvePoint[];
  pattern: Band[];
  weeksInStage: number;
  stageStart: string;
  official: OfficialItem[];
  news: NewsItem[];
  next: { label: string; due: string | null } | null;
  p8: number;
}

/** One time axis: the 8-week outlook each past Monday, today's curve, the past pattern, official steps, news. */
export function WhyChart(p: WhyProps) {
  const start0 = addDays(p.stageStart, -21);
  const start = `${start0.slice(0, 8)}01`;
  const end = addDays(p.target.date > p.today ? p.target.date : p.today, 21);
  const X = scaleX(start, end, 96, 1056);
  const yMax = yMaxOf([...p.past.map((x) => x.main), ...p.curve.flatMap((x) => [x.main, x.second])]);
  const Y = (v: number) => 220 - (v / yMax) * 176;
  const past = p.past.filter((x) => x.date >= start && x.date <= p.today);
  const curve = p.curve.filter((x) => x.date <= p.target.date);
  const tail = p.curve.filter((x) => x.date >= p.target.date);
  const tx = X(p.target.date);
  const atT = curve[curve.length - 1];
  const changes = past.filter((x, i) => i > 0 && pctNum(x.main) !== pctNum(past[i - 1].main));
  const steps = p.official.filter((o) => o.date >= start && o.date <= p.today && (o.step || o.headline.includes("final phase")));
  const news = p.news.filter((n) => n.first_seen.slice(0, 10) >= start);
  const months: string[] = [];
  for (let d = start; d <= end; d = addDays(`${d.slice(0, 8)}01`, 32).slice(0, 8) + "01") months.push(d);
  const maxRate = Math.max(...p.pattern.map((b) => b.weekly), 0.01);
  const lastNews = p.news.length ? p.news[p.news.length - 1].first_seen.slice(0, 10) : null;
  const label = `One time axis, ${fmt(start)} to ${fmt(end)}. Our 8-week outlook rose to ${pct(p.p8)} today. Today's estimate reaches ${pct(atT?.main ?? 0)} by ${fmt(p.target.date)}, second opinion ${pct(atT?.second ?? 0)}. Past pattern at this step: ${p.pattern.map((b) => `${pct(b.weekly)} a week in weeks ${b.from_week} to ${b.to_week ?? "on"}`).join("; ")}. This measure is in week ${p.weeksInStage}. ${steps.length} official steps in this period; ${news.length} news articles.`;
  return (
    <svg viewBox="0 0 1110 404" className="chart" style={{ minWidth: 900 }} role="img" aria-label={label}>
      {[0.25, 0.5, 0.75].map((g) => (
        <g key={g}>
          <line x1={96} x2={1056} y1={Y(g)} y2={Y(g)} style={{ stroke: "var(--line)" }} />
          <text x={88} y={Y(g) + 4} textAnchor="end" style={T.muted}>{g === 0.75 ? "75%" : g * 100}</text>
        </g>
      ))}
      <line x1={96} x2={1056} y1={220} y2={220} style={{ stroke: "var(--ink)", strokeWidth: 2 }} />
      <text x={88} y={224} textAnchor="end" style={T.muted}>0</text>
      <text x={0} y={140} style={{ fill: "var(--ink)", fontSize: 13, fontWeight: 700 }}>Estimate</text>
      <text x={0} y={268} style={{ fill: "var(--ink)", fontSize: 13, fontWeight: 700 }}>Past pattern</text>
      <text x={0} y={326} style={{ fill: "var(--ink)", fontSize: 13, fontWeight: 700 }}>Official</text>
      <text x={0} y={360} style={{ fill: "var(--ink)", fontSize: 13, fontWeight: 700 }}>News</text>
      <text x={104} y={76} style={{ fill: "var(--muted)", fontSize: 13 }}>Our 8-week outlook, each Monday</text>
      {X(p.today) < 900 && <text x={X(p.today) + 10} y={76} style={{ fill: "var(--muted)", fontSize: 13 }}>Today&apos;s estimate for each date</text>}

      <polyline points={poly(past.map((x) => [X(x.date), Y(x.main)]))} style={{ fill: "none", stroke: "var(--ink)", strokeWidth: 3, strokeLinejoin: "round" }} />
      {changes.map((x) => (
        <g key={x.date}>
          <circle cx={X(x.date)} cy={Y(x.main)} r={4} style={{ fill: "var(--ink)" }} />
          <text x={X(x.date)} y={Y(x.main) - 10} textAnchor="middle" style={{ fill: "var(--ink)", fontSize: 12, fontWeight: 600 }}>{pctNum(x.main)}</text>
        </g>
      ))}
      {curve.length > 0 && (
        <>
          <path d={`M${poly(curve.map((x) => [X(x.date), Y(x.main)])).replace(/ /g, " L")} L${tx},220 L${X(p.today)},220 Z`} style={{ fill: "var(--main)", fillOpacity: 0.14 }} />
          <line x1={X(p.today)} x2={X(addDays(p.today, 56))} y1={Y(p.p8)} y2={Y(p.p8)} style={{ stroke: "var(--main)", strokeWidth: 1.5, strokeDasharray: "2 4" }} />
          <text x={X(p.today) + 9} y={Y(p.p8) - 8} style={{ fill: "var(--link)", fontSize: 13, fontWeight: 600 }}>{pct(p.p8)} within 8 weeks</text>
          <polyline points={poly(tail.map((x) => [X(x.date), Y(x.second)]))} style={{ fill: "none", stroke: "var(--ink)", strokeWidth: 3, strokeDasharray: "1 8", strokeLinecap: "round", strokeOpacity: 0.45 }} />
          <polyline points={poly(tail.map((x) => [X(x.date), Y(x.main)]))} style={{ fill: "none", stroke: "var(--main)", strokeWidth: 5, strokeLinecap: "round", strokeOpacity: 0.4 }} />
          <polyline points={poly(curve.map((x) => [X(x.date), Y(x.second)]))} style={{ fill: "none", stroke: "var(--ink)", strokeWidth: 3, strokeDasharray: "1 8", strokeLinecap: "round", strokeLinejoin: "round" }} />
          <polyline points={poly(curve.map((x) => [X(x.date), Y(x.main)]))} style={{ fill: "none", stroke: "var(--main)", strokeWidth: 5, strokeLinecap: "round", strokeLinejoin: "round" }} />
        </>
      )}
      <line x1={X(p.today)} x2={X(p.today)} y1={30} y2={374} style={{ stroke: "var(--ink)", strokeWidth: 1.5, strokeDasharray: "3 3" }} />
      <text x={X(p.today)} y={22} textAnchor="middle" style={T.ink}>Today, {fmt(p.today, p.today)}</text>
      {atT && (
        <>
          <line x1={tx} x2={tx} y1={6} y2={374} style={{ stroke: "var(--ink)", strokeWidth: 2 }} />
          <rect x={tx > 960 ? tx - 150 : tx} y={6} width={150} height={30} rx={6} style={{ fill: "var(--flag)" }} />
          <text x={tx > 960 ? tx - 140 : tx + 10} y={26} style={{ fill: "var(--on-flag)", fontSize: 13, fontWeight: 700 }}>
            {p.target.own ? `Your order, ${fmt(p.target.date, p.today)}` : `8 weeks, ${fmt(p.target.date, p.today)}`}
          </text>
          <circle cx={tx} cy={Y(atT.main)} r={8} style={{ fill: "var(--main)", stroke: "var(--surface)", strokeWidth: 3 }} />
          <circle cx={tx} cy={Y(atT.second)} r={6.5} style={{ fill: "var(--surface)", stroke: "var(--ink)", strokeWidth: 3 }} />
          <text x={tx - 14} y={Y(atT.main) - 13} textAnchor="end" style={{ fill: "var(--link)", fontFamily: "var(--display)", fontSize: 20, fontWeight: 700 }}>{pct(atT.main)}</text>
          <text x={tx - 14} y={Math.max(Y(atT.second) - 14, 50)} textAnchor="end" style={T.ink}>{pct(atT.second)} second opinion</text>
        </>
      )}

      {p.pattern.map((b) => {
        const x0 = Math.max(96, X(b.from_date));
        const x1 = Math.min(1056, b.to_date ? X(b.to_date) : 1056);
        if (x1 <= x0) return null;
        const w = x1 - x0;
        return (
          <g key={b.from_week}>
            <rect x={x0} y={250} width={w} height={26} style={{ fill: "var(--main)", fillOpacity: 0.08 + 0.42 * (b.weekly / maxRate) }} />
            {w > 120 && (
              <text x={x0 + 10} y={268} style={{ fill: "var(--ink)", fontSize: 12, fontWeight: 600 }}>
                {b.to_week == null ? `Week ${b.from_week} on` : `Weeks ${b.from_week} to ${b.to_week - 1}`}: {b.weekly < 0.005 ? "0%" : `about ${pct(b.weekly)}`} a week
              </text>
            )}
            <text x={x0} y={292} style={T.muted}>week {b.from_week}{b.from_week === 0 ? `, ${fmt(b.from_date, p.today)}` : ""}</text>
          </g>
        );
      })}
      <text x={X(p.today) + 6} y={242} style={{ fill: "var(--ink)", fontSize: 12, fontWeight: 700 }}>Week {p.weeksInStage}</text>

      <line x1={96} x2={1056} y1={322} y2={322} style={{ stroke: "var(--line)" }} />
      {steps.map((o) => (
        <rect key={o.document_number} x={X(o.date) - 4.5} y={317.5} width={9} height={9} style={{ fill: "var(--ink)" }}>
          <title>{`${fmt(o.date)}: ${o.headline}`}</title>
        </rect>
      ))}
      {steps.length > 0 && (
        <text x={X(steps[steps.length - 1].date) + 8} y={314} style={{ fill: "var(--ink)", fontSize: 12, fontWeight: 600 }}>
          {steps[steps.length - 1].headline.replace(/^The /, "")}, {fmt(steps[steps.length - 1].date, p.today)}
        </text>
      )}
      {p.next?.due && p.next.due > p.today && p.next.due < end && (
        <>
          <polygon points={`${X(p.next.due)},315 ${X(p.next.due) + 7},322 ${X(p.next.due)},329 ${X(p.next.due) - 7},322`} style={{ fill: "var(--surface)", stroke: "var(--ink)", strokeWidth: 1.5 }} />
          <text x={X(p.next.due) + 12} y={326} style={{ fill: "var(--ink)", fontSize: 12 }}>{p.next.label} expected</text>
        </>
      )}

      <line x1={96} x2={1056} y1={356} y2={356} style={{ stroke: "var(--line)" }} />
      {news.map((n) => (
        <circle key={n.first_seen + n.title} cx={X(n.first_seen.slice(0, 10))} cy={356} r={4} style={{ fill: "var(--surface)", stroke: "var(--ink)", strokeWidth: 2 }} />
      ))}
      {news.length === 0 && (
        <text x={104} y={350} style={{ fill: "var(--muted)", fontSize: 13 }}>
          {lastNews ? `No news since ${monthName(lastNews, false)}. The official record carries the signal.` : "No news linked to this measure yet."}
        </text>
      )}
      <line x1={96} x2={1056} y1={374} y2={374} style={{ stroke: "var(--ink)" }} />
      {months.map((d) => (
        <g key={d}>
          <line x1={X(d)} x2={X(d)} y1={374} y2={381} style={{ stroke: "var(--ink)" }} />
          <text x={X(d) + 4} y={396} style={T.muted}>{monthName(d)}{parse(d).getUTCMonth() === 0 ? ` ${d.slice(0, 4)}` : ""}</text>
        </g>
      ))}
    </svg>
  );
}

export function TwoEstimates({ main, second }: { main: number; second: number }) {
  const X = (p: number) => 14 + p * 312;
  const close = Math.abs(X(main) - X(second)) < 80;
  return (
    <svg viewBox="0 0 340 66" className="chart" role="img" aria-label={`Scale from 0 to 100 percent. Main estimate ${pctNum(main)} percent, second opinion ${pctNum(second)} percent.`}>
      <line x1={14} x2={326} y1={34} y2={34} style={{ stroke: "var(--line)", strokeWidth: 8, strokeLinecap: "round" }} />
      <line x1={X(Math.min(main, second))} x2={X(Math.max(main, second))} y1={34} y2={34} style={{ stroke: "var(--edge)", strokeWidth: 8 }} />
      <circle cx={X(main)} cy={34} r={10} style={{ fill: "var(--main)", stroke: "var(--surface)", strokeWidth: 3 }} />
      <circle cx={X(second)} cy={34} r={8} style={{ fill: "var(--surface)", stroke: "var(--ink)", strokeWidth: 3 }} />
      <text x={Math.max(40, X(main))} y={14} textAnchor="middle" style={{ fill: "var(--link)", fontSize: 14, fontWeight: 700 }}>{pct(main)} main</text>
      <text x={Math.min(300, X(second))} y={close ? 62 : 14} textAnchor="middle" style={{ fill: "var(--ink)", fontSize: 14, fontWeight: 700 }}>{pct(second)} second</text>
      {!close && <text x={14} y={60} style={T.muted}>0</text>}
      {!close && <text x={326} y={60} textAnchor="end" style={T.muted}>100%</text>}
    </svg>
  );
}

/** "When we said X%, it happened Y% of the time", one row per band. */
export function CalibrationTable({ bins, highlight, note, caption }: {
  bins: CalBin[]; highlight?: string | null; note?: Record<string, string>; caption?: string;
}) {
  return (
    <div className="chart-wrap">
      <table className="data-table">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead><tr><th scope="col">We said</th><th scope="col">It happened</th><th scope="col">Cases</th><th scope="col">Note</th></tr></thead>
        <tbody>
          {bins.map((b) => (
            <tr key={b.label} className={b.label === highlight ? "hl" : ""}>
              <td>{b.label}</td>
              <td className="bold">{b.n ? pct(b.observed) : "–"}</td>
              <td className="muted">{b.n}</td>
              <td className={b.label === highlight ? "" : "muted"}>{note?.[b.label] ?? b.note ?? ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Dots of "said" against "happened" with the diagonal: on the line is honest. */
export function CalibrationPlot({ series }: { series: { name: string; bins: CalBin[]; style: "main" | "second" | "base" }[] }) {
  const X = (p: number) => 50 + p * 300;
  const Y = (p: number) => 330 - p * 300;
  const label = series.map((s) => `${s.name}: ${s.bins.filter((b) => b.n).map((b) => `said ${pct(b.said)}, happened ${pct(b.observed)}`).join("; ")}`).join(". ");
  return (
    <svg viewBox="0 0 380 370" className="chart" style={{ maxWidth: 420 }} role="img" aria-label={label}>
      {[0, 0.25, 0.5, 0.75, 1].map((g) => (
        <g key={g}>
          <line x1={X(0)} x2={X(1)} y1={Y(g)} y2={Y(g)} style={{ stroke: "var(--line)" }} />
          <text x={X(0) - 8} y={Y(g) + 4} textAnchor="end" style={T.muted}>{g * 100}%</text>
          <text x={X(g)} y={350} textAnchor="middle" style={T.muted}>{g * 100}%</text>
        </g>
      ))}
      <line x1={X(0)} y1={Y(0)} x2={X(1)} y2={Y(1)} style={{ stroke: "var(--edge)", strokeWidth: 2, strokeDasharray: "4 4" }} />
      <text x={X(0.98)} y={Y(0.98) + 18} textAnchor="end" style={T.muted}>right on</text>
      {series.map((s) =>
        s.bins.filter((b) => b.n && b.said != null && b.observed != null).map((b) => {
          const r = Math.max(4, Math.min(11, Math.sqrt(b.n) / 2));
          const cx = X(b.said!), cy = Y(b.observed!);
          if (s.style === "main") return <circle key={`${s.name}${b.label}`} cx={cx} cy={cy} r={r} style={{ fill: "var(--main)", stroke: "var(--surface)", strokeWidth: 2 }}><title>{`${s.name}, ${b.label}: ${pct(b.observed)} of ${b.n}`}</title></circle>;
          if (s.style === "second") return <circle key={`${s.name}${b.label}`} cx={cx} cy={cy} r={r} style={{ fill: "var(--surface)", stroke: "var(--ink)", strokeWidth: 2.5 }}><title>{`${s.name}, ${b.label}: ${pct(b.observed)} of ${b.n}`}</title></circle>;
          return <rect key={`${s.name}${b.label}`} x={cx - r * 0.8} y={cy - r * 0.8} width={r * 1.6} height={r * 1.6} style={{ fill: "none", stroke: "var(--muted)", strokeWidth: 2 }}><title>{`${s.name}, ${b.label}: ${pct(b.observed)} of ${b.n}`}</title></rect>;
        }),
      )}
      <text x={X(0.5)} y={368} textAnchor="middle" style={{ fill: "var(--ink)", fontSize: 12, fontWeight: 600 }}>We said</text>
      <text x={12} y={Y(0.5)} transform={`rotate(-90 12 ${Y(0.5)})`} textAnchor="middle" style={{ fill: "var(--ink)", fontSize: 12, fontWeight: 600 }}>It happened</text>
    </svg>
  );
}
