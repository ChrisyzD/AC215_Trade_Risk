import { useState } from "react";

import { fmtDate, pct } from "../format";
import type { CalibrationBin, EventVersion } from "../types";

/* Charts are plain SVG drawn to one scale per axis, colored from CSS tokens so both themes work.
   Each mark has a larger invisible hit target that shows a tooltip on hover and keyboard focus. */

interface Tip {
  x: number; // percent of the plot box
  y: number;
  lines: string[];
}

function Tooltip({ tip }: { tip: Tip | null }) {
  if (!tip) return null;
  return (
    <div className="tooltip" style={{ left: `${tip.x}%`, top: `${tip.y}%` }} role="status">
      <strong>{tip.lines[0]}</strong>
      {tip.lines.slice(1).map((l) => (
        <span key={l}>{l}</span>
      ))}
    </div>
  );
}

/** Probability of being in force within 8 weeks, one point per version, on a date axis. */
export function ProbabilityHistory({ versions }: { versions: EventVersion[] }) {
  const [tip, setTip] = useState<Tip | null>(null);
  const W = 520,
    H = 170,
    L = 44,
    R = 16,
    T = 14,
    B = 30;
  const times = versions.map((v) => new Date(`${v.as_of}T00:00:00Z`).getTime());
  const t0 = Math.min(...times),
    t1 = Math.max(...times);
  const x = (t: number) => (t1 === t0 ? L + (W - L - R) / 2 : L + ((t - t0) / (t1 - t0)) * (W - L - R));
  const y = (p: number) => T + (1 - p) * (H - T - B);
  const pts = versions.map((v, i) => ({ v, px: x(times[i]), py: y(v.prob_in_force_within_8w) }));
  return (
    <figure className="chart">
      <div className="plot">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Probability of being in force within 8 weeks, by version">
          {[0, 0.5, 1].map((g) => (
            <g key={g}>
              <line x1={L} x2={W - R} y1={y(g)} y2={y(g)} className="gridline" />
              <text x={L - 8} y={y(g) + 4} textAnchor="end" className="axis-label">
                {pct(g)}
              </text>
            </g>
          ))}
          <polyline points={pts.map((p) => `${p.px},${p.py}`).join(" ")} className="series-line" fill="none" />
          {pts.map(({ v, px, py }) => (
            <g key={v.version_no}>
              <circle cx={px} cy={py} r={5} className={v.synthetic ? "point hollow" : "point"} />
              <text x={px} y={H - 10} textAnchor="middle" className="axis-label">
                {fmtDate(v.as_of).replace(/ \d{4}$/, "")}
              </text>
              <circle
                cx={px}
                cy={py}
                r={16}
                className="hit"
                tabIndex={0}
                aria-label={`Version ${v.version_no}, ${fmtDate(v.as_of)}: ${pct(v.prob_in_force_within_8w)}`}
                onMouseEnter={() => setTip(tipFor(v, px, py, W, H))}
                onFocus={() => setTip(tipFor(v, px, py, W, H))}
                onMouseLeave={() => setTip(null)}
                onBlur={() => setTip(null)}
              />
            </g>
          ))}
        </svg>
        <Tooltip tip={tip} />
      </div>
      <figcaption className="small muted">
        Filled points come from the model. Hollow points are synthetic earlier versions made for the demo.
      </figcaption>
    </figure>
  );
}

function tipFor(v: EventVersion, px: number, py: number, W: number, H: number): Tip {
  return {
    x: (px / W) * 100,
    y: (py / H) * 100,
    lines: [pct(v.prob_in_force_within_8w), `Version ${v.version_no} · ${fmtDate(v.as_of)}`, v.stage.replace("_", " ")],
  };
}

/** Predicted vs observed, per probability bin, for the model and the baseline. */
export function CalibrationChart({ model, baseline }: { model: CalibrationBin[]; baseline: CalibrationBin[] }) {
  const [tip, setTip] = useState<Tip | null>(null);
  const S = 300,
    L = 44,
    B = 40,
    T = 12,
    R = 12;
  const W = L + S + R,
    H = T + S + B;
  const x = (p: number) => L + p * S;
  const y = (p: number) => T + (1 - p) * S;
  const ticks = [0, 0.2, 0.4, 0.6, 0.8, 1];
  const series = [
    { name: "Model", bins: model, cls: "s1", shape: "circle" as const },
    { name: "Baseline", bins: baseline, cls: "s2", shape: "square" as const },
  ];
  return (
    <figure className="chart calib">
      <ul className="legend" aria-label="Legend">
        <li>
          <svg width="14" height="14" aria-hidden="true">
            <circle cx="7" cy="7" r="5" className="mark s1" />
          </svg>
          Model
        </li>
        <li>
          <svg width="14" height="14" aria-hidden="true">
            <rect x="2" y="2" width="10" height="10" rx="1" className="mark s2" />
          </svg>
          Baseline
        </li>
        <li>
          <svg width="22" height="14" aria-hidden="true">
            <line x1="1" y1="7" x2="21" y2="7" className="diag" />
          </svg>
          Perfect calibration
        </li>
      </ul>
      <div className="plot">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Calibration: observed rate against predicted probability">
          {ticks.map((t) => (
            <g key={t}>
              <line x1={x(0)} x2={x(1)} y1={y(t)} y2={y(t)} className="gridline" />
              <text x={L - 8} y={y(t) + 4} textAnchor="end" className="axis-label">
                {pct(t)}
              </text>
              <text x={x(t)} y={T + S + 18} textAnchor="middle" className="axis-label">
                {pct(t)}
              </text>
            </g>
          ))}
          <text x={L + S / 2} y={H - 4} textAnchor="middle" className="axis-title">
            Predicted probability
          </text>
          <text x={12} y={T + S / 2} textAnchor="middle" className="axis-title" transform={`rotate(-90 12 ${T + S / 2})`}>
            Observed rate
          </text>
          <line x1={x(0)} y1={y(0)} x2={x(1)} y2={y(1)} className="diag" />
          {series.map((s) =>
            s.bins
              .filter((b) => b.n > 0 && b.mean_predicted !== null && b.observed_rate !== null)
              .map((b) => {
                const px = x(b.mean_predicted!),
                  py = y(b.observed_rate!);
                const show = () =>
                  setTip({
                    x: (px / W) * 100,
                    y: (py / H) * 100,
                    lines: [
                      `${pct(b.observed_rate)} came true`,
                      `${s.name} · predicted ${pct(b.mean_predicted)}`,
                      `${b.n} warning${b.n === 1 ? "" : "s"} in ${pct(b.lo)}–${pct(b.hi)}`,
                    ],
                  });
                return (
                  <g key={`${s.name}-${b.lo}`}>
                    {s.shape === "circle" ? (
                      <circle cx={px} cy={py} r={6} className={`mark ${s.cls}`} />
                    ) : (
                      <rect x={px - 5.5} y={py - 5.5} width={11} height={11} rx={1.5} className={`mark ${s.cls}`} />
                    )}
                    <circle
                      cx={px}
                      cy={py}
                      r={14}
                      className="hit"
                      tabIndex={0}
                      aria-label={`${s.name}: predicted ${pct(b.mean_predicted)}, observed ${pct(b.observed_rate)}, ${b.n} warnings`}
                      onMouseEnter={show}
                      onFocus={show}
                      onMouseLeave={() => setTip(null)}
                      onBlur={() => setTip(null)}
                    />
                  </g>
                );
              }),
          )}
        </svg>
        <Tooltip tip={tip} />
      </div>
    </figure>
  );
}
