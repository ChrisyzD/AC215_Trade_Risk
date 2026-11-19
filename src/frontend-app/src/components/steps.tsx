import { countWord, ordinal } from "../format";
import type { Step, StepState } from "../types";

/** Compact progress: filled = done, flag = next, ring = not yet. ``onHero`` for the blue card. */
export function StepDots({ states, onHero = false, large = false }: { states: StepState[]; onHero?: boolean; large?: boolean }) {
  const done = states.filter((s) => s === "done").length;
  const next = states.indexOf("next");
  const label = `${done} of ${states.length} steps done${next >= 0 ? `, the ${ordinal(next)} is next` : ""}`;
  const fill = onHero ? "var(--on-hero)" : "var(--main)";
  const ring = onHero ? "var(--on-hero-muted)" : "var(--edge)";
  const d = large ? 12 : 10;
  return (
    <div role="img" aria-label={label} className="dots" style={{ gap: large ? 5 : 4 }}>
      {states.map((s, i) => {
        if (s === "done") return <span key={i} className="dot" style={{ width: d, height: d, background: fill }} />;
        if (s === "next")
          return <span key={i} className="dot" style={{ width: d - 2, height: d - 2, background: "var(--flag)", border: `2px solid ${onHero ? "var(--on-hero)" : "var(--ink)"}` }} />;
        if (s === "no") return <span key={i} className="dot" style={{ width: d - 4, height: d - 4, border: `2px solid ${fill}`, background: "transparent" }} />;
        if (s === "reported") return <span key={i} className="dot" style={{ width: d - 4, height: d - 4, border: `2px dashed ${onHero ? "var(--on-hero)" : "var(--ink)"}` }} />;
        return <span key={i} className="dot" style={{ width: d - 4, height: d - 4, border: `2px solid ${ring}` }} />;
      })}
    </div>
  );
}

function Marker({ state }: { state: StepState }) {
  if (state === "done")
    return (
      <svg width="28" height="28" viewBox="0 0 28 28" role="img" aria-label="Done" style={{ flex: "none" }}>
        <circle cx="14" cy="14" r="14" style={{ fill: "var(--main)" }} />
        <path d="M8 14.5l4 4L20 10" style={{ fill: "none", stroke: "var(--surface)", strokeWidth: 2.5, strokeLinecap: "round", strokeLinejoin: "round" }} />
      </svg>
    );
  if (state === "next")
    return (
      <svg width="28" height="28" viewBox="0 0 28 28" role="img" aria-label="Next" style={{ flex: "none" }}>
        <circle cx="14" cy="14" r="11.5" style={{ fill: "var(--flag)", stroke: "var(--ink)", strokeWidth: 3 }} />
      </svg>
    );
  if (state === "no")
    return (
      <svg width="28" height="28" viewBox="0 0 28 28" role="img" aria-label="No" style={{ flex: "none" }}>
        <circle cx="14" cy="14" r="12" style={{ fill: "var(--surface)", stroke: "var(--ink)", strokeWidth: 3 }} />
        <path d="M9.5 9.5l9 9M18.5 9.5l-9 9" style={{ stroke: "var(--ink)", strokeWidth: 2.5, strokeLinecap: "round" }} />
      </svg>
    );
  if (state === "reported")
    return (
      <svg width="28" height="28" viewBox="0 0 28 28" role="img" aria-label="Reported in the news" style={{ flex: "none" }}>
        <circle cx="14" cy="14" r="12" style={{ fill: "var(--surface)", stroke: "var(--ink)", strokeWidth: 2.5, strokeDasharray: "4 3" }} />
      </svg>
    );
  return (
    <svg width="28" height="28" viewBox="0 0 28 28" role="img" aria-label="Not yet" style={{ flex: "none" }}>
      <circle cx="14" cy="14" r="12" style={{ fill: "var(--surface)", stroke: "var(--edge)", strokeWidth: 3 }} />
    </svg>
  );
}

/** "Where it stands": every step of the process, what happened and when, and when the next one is due. */
export function Ladder({ steps }: { steps: Step[] }) {
  return (
    <ol className="ladder">
      {steps.map((s, i) => {
        const last = i === steps.length - 1;
        const solid = s.state === "done" && steps[i + 1] && steps[i + 1].state === "done";
        return (
          <li key={s.key}>
            <div className="rail">
              <Marker state={s.state} />
              {!last && <div className={`seg${solid ? "" : " dotted"}`} />}
            </div>
            <div className="txt">
              <span className="bold s15" style={{ lineHeight: 1.25 }}>{s.label}</span>
              {s.state === "next" ? (
                <>
                  <span className="semibold" style={{ fontSize: 13 }}>{s.when}</span>
                  {s.detail && <span className="muted" style={{ fontSize: 13 }}>{s.detail}</span>}
                </>
              ) : (
                <span className="muted" style={{ fontSize: 13 }} title={s.precise}>
                  {[s.when, s.detail].filter(Boolean).join(" · ")}
                </span>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

export function ladderSummary(steps: Step[], kind: string): string {
  const done = steps.filter((s) => s.state === "done").length;
  const left = steps.length - done;
  const process = `a US ${kind.toLowerCase().replace(/ duties$/, " duty")} investigation`;
  if (steps.some((s) => s.state === "no")) return `It ended at a negative finding, in ${process}.`;
  if (left === 0) return `All ${countWord(steps.length, false)} steps done.`;
  return `${countWord(done)} ${done === 1 ? "step" : "steps"} done, ${countWord(left, false)} to go, in ${process}.`;
}
