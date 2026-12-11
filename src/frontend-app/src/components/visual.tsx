import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type RefObject } from "react";

import { byKeys, motionOk, opening } from "../motion";

/* Small pictures that stand beside the words and say the same thing faster. Each is hidden from assistive
 * technology: the status word, the percentage or the count next to it is the accessible text. */

/** How long a count takes to reach a new value: long enough to be seen to change, short enough not to be waited for. */
const COUNT_MS = 280;
/** As a page opens a count counts up from 0, as it did before step 3 of the redesign (abd37b8): over 700ms, easing
 *  out. */
const OPEN_MS = 700;

/** A number that counts up from 0 as the page opens (motion.ts, `opening`), and later counts to its new value when it
 *  changes while the reader is looking (a new batch of reports): the change is what is worth seeing. The text is the
 *  number itself. */
export function Count({ n }: { n: number }) {
  const [from0] = useState(opening);
  const [shown, setShown] = useState(from0 ? 0 : n);
  const at = useRef(from0 ? 0 : n);          // the number on the page now: a count overtaken by a newer value goes on from here
  const first = useRef(from0 ? n : null);    // the value the count from 0 runs to, until it gets there
  useEffect(() => {
    const a = at.current;
    const show = (v: number) => { at.current = v; setShown(v); };
    const opens = first.current === n;
    if (!opens) first.current = null;
    if (a === n || !motionOk() || byKeys()) { first.current = null; show(n); return; }
    const ms = opens ? OPEN_MS : COUNT_MS;
    // from 0 as before step 3 (cubic); a change later on as the stylesheet's --ease-out, near enough
    const ease = (t: number) => 1 - Math.pow(1 - t, opens ? 3 : 5);
    let raf = 0;
    const t0 = performance.now();
    const step = (now: number) => {
      const t = Math.min(1, Math.max(0, (now - t0) / ms));      // a frame stamped before the start counts as the start
      show(Math.round(a + (n - a) * ease(t)));
      if (t < 1) raf = requestAnimationFrame(step);
      else first.current = null;
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [n]);
  return <>{shown.toLocaleString("en-US")}</>;
}

/** Whether a grid of dots falls into place, one dot after another, as before step 3 (abd37b8; styles.css, motion):
 *  on a page that is opening, and only where the dots are on the page as they are drawn. Dots in a closed row are not,
 *  and are simply there when the row is opened. */
function useArriving<T extends Element>(): [RefObject<T | null>, boolean] {
  const ref = useRef<T | null>(null);
  const [on, setOn] = useState(false);
  useLayoutEffect(() => {
    const el = ref.current;
    if (el && opening() && el.checkVisibility?.() !== false) setOn(true);
  }, []);
  return [ref, on];
}

/** The road from talk to law as four segments (rumoured, proposed, adopted, in force), filled up to where a measure
 *  stands. The colour warms as it gets closer to being collected at the border. */
export function StageRail({ at, large = false }: { at: number; large?: boolean }) {
  return (
    <span className={`rail${large ? " lg" : ""}`} aria-hidden="true">
      {[0, 1, 2, 3].map((i) => <i key={i} className={i <= at ? `on s${i}` : ""} />)}
    </span>
  );
}

/** A probability as a bar, with ticks where the word scale changes (10, 33, 66 and 90%). The fill is the capsule's
 *  full width, slid in from the left as far as the chance goes: a change slides it and lays nothing out again. */
export function Meter({ p, wide = false }: { p: number; wide?: boolean }) {
  const w = Math.min(100, Math.max(3, Math.round(p * 100)));
  return (
    <span className={`meter${wide ? " wide" : ""}`} aria-hidden="true">
      <i style={{ transform: `translateX(${w - 100}%)` }} />
      <b style={{ left: "10%" }} /><b style={{ left: "33%" }} /><b style={{ left: "66%" }} /><b style={{ left: "90%" }} />
    </span>
  );
}

/** Of the forecasts given in one probability range, how often they came true: the range as a shaded band on a
 *  0 to 100% line, the observed share as a dot. A dot inside the band is a range that held. */
export function RangeTrack({ lo, hi, observed }: { lo: number; hi: number; observed: number | null }) {
  const inside = observed != null && observed >= lo - 0.005 && observed <= hi + 0.005;
  return (
    <span className="range-track" aria-hidden="true">
      <i className="band" style={{ left: `${lo * 100}%`, width: `${(hi - lo) * 100}%` }} />
      {observed != null && <i className={`dot ${inside ? "in" : "out"}`} style={{ left: `${observed * 100}%` }} />}
    </span>
  );
}

const DOTS_MAX = 1200;

/** Parts of a whole as one bar: how many forecasts came true, did not, could not be settled, are not yet due. */
export function StackBar({ parts }: { parts: { key: string; n: number; label: string }[] }) {
  const [grid, arriving] = useArriving<HTMLDivElement>();
  const total = parts.reduce((s, x) => s + x.n, 0);
  if (!total) return null;
  // up to about a thousand, every forecast is a dot; beyond that the dots would be dust, and a bar says it better
  const dots = total <= DOTS_MAX ? parts.flatMap((x) => Array.from({ length: x.n }, () => x.key)) : null;
  return (
    <div className="stackbar-wrap">
      {dots ? (
        <div ref={grid} className={`dotgrid${arriving ? " arriving" : ""}`} aria-hidden="true">
          {dots.map((k, i) => <i key={i} className={k} style={{ "--i": i, "--dx": `${((i * 37) % 23) - 11}px`, "--dy": `${((i * 53) % 19) - 9}px` } as CSSProperties} />)}
        </div>
      ) : (
        <div className="stackbar" aria-hidden="true">
          {parts.filter((x) => x.n > 0).map((x) => <i key={x.key} className={x.key} style={{ flexGrow: x.n }} />)}
        </div>
      )}
      <ul className="stackbar-key">
        {parts.filter((x) => x.n > 0).map((x) => (
          <li key={x.key}><i className={x.key} aria-hidden="true" /><b>{x.n.toLocaleString("en-US")}</b> {x.label}</li>
        ))}
      </ul>
    </div>
  );
}

/** `k` of `n` as dots, one per past case, the ones that happened filled: a count drawn as a count, with no bar and no
 *  percentage to read off it. Beyond a few hundred the dots would say nothing, and it is left out. */
export function Tally({ k, n }: { k: number; n: number }) {
  const [grid, arriving] = useArriving<HTMLSpanElement>();
  if (n <= 0 || n > 400) return null;
  return (
    <span ref={grid} className={`dotgrid tally${arriving ? " arriving" : ""}`} aria-hidden="true">
      {Array.from({ length: n }, (_, i) => <i key={i} className={i < k ? "happened" : "did_not"} style={{ "--i": i } as CSSProperties} />)}
    </span>
  );
}

/** What kind of update a row is: a government measure (a document) or a physical disruption (a warning sign). */
export function KindIcon({ kind }: { kind: "policy" | "disruption" }) {
  return kind === "policy" ? (
    <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true" className="kind-icon">
      <path d="M3 1.5h5.5L11 4v8.5H3z" /><path d="M8.5 1.5V4H11M5 7h4M5 9.5h4" />
    </svg>
  ) : (
    <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true" className="kind-icon">
      <path d="M7 1.8l5.6 10.2H1.4z" /><path d="M7 5.6v3M7 10.3v.2" />
    </svg>
  );
}

/** An arrow from the update to the reader's lane: "this is what it does to you". */
export function Hit() {
  return (
    <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true" className="hit-icon">
      <path d="M2 7h9M7.5 3.5L11 7l-3.5 3.5" />
    </svg>
  );
}

/** A document with a tick: the measure is in the official record. */
export function Seal() {
  return (
    <svg width="13" height="13" viewBox="0 0 14 14" aria-hidden="true" className="seal-icon">
      <circle cx="7" cy="7" r="5.6" /><path d="M4.4 7.2l1.8 1.8 3.4-3.7" />
    </svg>
  );
}

const STAGES: [string, string][] = [
  ["Rumoured", "talk, nothing on paper"], ["Proposed", "on paper, not law"], ["Adopted", "decided, the date ahead"], ["In force", "applies now"],
];

/** The four stages with their colours and what each means: the key to every status on the page. */
export function StageLegend() {
  return (
    <ol className="stage-legend" aria-label="The four stages of a measure, from talk to law">
      {STAGES.map(([name, note], i) => <li key={name} className={`s${i}`}><b>{name}</b><span>{note}</span></li>)}
    </ol>
  );
}

/** The pictures in the navigation dock: a page of news, a document with a seal, a lens on a page, and a question. */
export function DockIcon({ kind }: { kind: "news" | "measures" | "how" | "trade" | "check" }) {
  const d = {
    news: <><rect x="2.5" y="3" width="11" height="10" rx="2" /><path d="M5 6.2h6M5 8.5h6M5 10.8h3.5" /></>,
    measures: <><path d="M4 2.5h5.5L12.5 5.5v8H4z" /><path d="M9.5 2.5v3h3" /><path d="M6 9.6l1.4 1.4 2.6-2.8" /></>,
    check: <><circle cx="7" cy="7" r="4.4" /><path d="M10.3 10.3l3.2 3.2M5.2 7.1l1.3 1.3 2.3-2.5" /></>,
    how: <><circle cx="8" cy="8" r="5.6" /><path d="M6.4 6.5a1.7 1.7 0 113 1.1c-.6.5-1.3.8-1.3 1.6M8.1 11.2v.2" /></>,
    trade: <><path d="M2.5 5.5L8 2.8l5.5 2.7v5L8 13.2 2.5 10.5z" /><path d="M2.5 5.5L8 8.2l5.5-2.7M8 8.2v5" /></>,
  }[kind];
  return <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" className="dock-icon">{d}</svg>;
}
