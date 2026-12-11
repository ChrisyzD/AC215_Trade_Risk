import { useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties, type MouseEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";

import { canHover } from "../motion";

/* A circle with an "i": how a number was counted, how a match was made, what a mark means. The page says the result;
 * the account of it waits here until it is asked for. It shows while the pointer is on the mark or the mark has the
 * keyboard's focus, stays when pressed (a touch screen has no hover), and closes on Escape or a press elsewhere.
 *
 * The words are in the page twice: once in place, hidden, as the mark's description for a screen reader; and, while
 * shown, in a bubble at the end of the document, so no card, fold or panel can clip it or paint over it. Give it text
 * (and <b>, or `.ip` spans for separate lines): it sits inside headings and paragraphs, and nothing in it can be
 * pressed.
 *
 * How it comes: under a pointer that is only passing, not at all (it waits `WAIT_MS` for the pointer to settle);
 * then it grows out of the mark (the stylesheet, from the point given here). A second bubble asked for straight
 * after another is there at once, with no wait and no motion: the reader is going from mark to mark. A press or the
 * keyboard's focus does not wait. */

type Open = false | "hover" | "pin";
const GAP = 8;        // between the mark and the bubble
const EDGE = 8;       // between the bubble and the window's edge
const WAIT_MS = 120;  // how long the pointer rests on the mark before the bubble shows
const WARM_MS = 400;  // after a bubble goes, how long the next one comes at once
let lastShown = -1e9; // when a bubble was last on the page (any mark's)

export function Info({ label = "How this is worked out", children, className }: { label?: string; children: ReactNode; className?: string }) {
  const id = useId();
  const btn = useRef<HTMLButtonElement | null>(null);
  const pop = useRef<HTMLSpanElement | null>(null);
  const [open, setOpen] = useState<Open>(false);
  const [instant, setInstant] = useState(false);
  const wait = useRef<number | undefined>(undefined);
  const [at, setAt] = useState<CSSProperties>({ left: 0, top: 0, visibility: "hidden" });

  // where the bubble goes: under the mark, or over it when there is no room under; never off the window
  useLayoutEffect(() => {
    if (!open) return;
    const place = () => {
      const b = btn.current, p = pop.current;
      if (!b || !p) return;
      const r = b.getBoundingClientRect();
      // the page may be scaled up on a wide screen (html { zoom }): the bubble is placed in the page's own units
      const k = (b.offsetWidth ? r.width / b.offsetWidth : 1) || 1;
      const w = p.offsetWidth * k, h = p.offsetHeight * k;
      const vw = Math.min(window.innerWidth, document.documentElement.clientWidth * k || window.innerWidth);   // less the scroll bar
      const vh = window.innerHeight;
      const left = Math.max(EDGE, Math.min(r.left + r.width / 2 - 22 * k, vw - w - EDGE));
      const under = r.bottom + GAP + h <= vh - EDGE || r.top - GAP - h < EDGE;
      const top = under ? r.bottom + GAP : r.top - GAP - h;
      // it grows from the mark: the point on its near edge that is level with the mark's middle
      const from = `${((r.left + r.width / 2 - left) / k).toFixed(1)}px ${under ? "0%" : "100%"}`;
      setAt({ left: left / k, top: top / k, visibility: "visible", transformOrigin: from });
    };
    place();
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    return () => {
      window.removeEventListener("scroll", place, true);
      window.removeEventListener("resize", place);
    };
  }, [open]);

  // while a bubble is up, and for a moment after, the next one comes at once
  const shown = open !== false;
  useEffect(() => {
    if (!shown) return;
    return () => { lastShown = performance.now(); };
  }, [shown]);
  useEffect(() => () => window.clearTimeout(wait.current), []);

  useEffect(() => {
    if (!open) return;
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    const away = (e: Event) => { if (!btn.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("keydown", key);
    if (open === "pin") {
      document.addEventListener("mousedown", away);
      document.addEventListener("touchstart", away);
    }
    return () => {
      document.removeEventListener("keydown", key);
      document.removeEventListener("mousedown", away);
      document.removeEventListener("touchstart", away);
    };
  }, [open]);

  // inside a row that is itself pressed (a summary, a picked row), the mark is its own control
  const press = (e: MouseEvent) => {
    e.preventDefault();
    e.stopPropagation();
    window.clearTimeout(wait.current);
    if (!open) setInstant(false);
    setOpen(open === "pin" ? false : "pin");
  };
  // a pointer that can hover may only be passing over the mark: the bubble waits for it to settle, unless another
  // bubble was up a moment ago. A finger has no hover: its touch shows the bubble as before
  const enter = () => {
    if (open) return;
    const warm = performance.now() - lastShown < WARM_MS;
    window.clearTimeout(wait.current);
    if (warm || !canHover()) {
      setInstant(warm);
      setOpen((o) => o || "hover");
      return;
    }
    wait.current = window.setTimeout(() => { setInstant(false); setOpen((o) => o || "hover"); }, WAIT_MS);
  };
  const leave = () => {
    window.clearTimeout(wait.current);
    setOpen((o) => (o === "hover" ? false : o));
  };
  const focus = () => {
    window.clearTimeout(wait.current);
    if (!open) setInstant(false);
    setOpen((o) => o || "hover");
  };
  return (
    <span className={`info${className ? ` ${className}` : ""}`}>
      <button ref={btn} type="button" className="info-btn" aria-label={label} aria-describedby={id} aria-expanded={open !== false}
        onClick={press}
        onMouseEnter={enter} onMouseLeave={leave}
        onFocus={focus} onBlur={() => { window.clearTimeout(wait.current); setOpen(false); }} />
      <span id={id} hidden>{children}</span>
      {open && typeof document !== "undefined" && createPortal(
        <span ref={pop} className="info-pop" role="tooltip" style={at} data-instant={instant ? "" : undefined}>{children}</span>, document.body)}
    </span>
  );
}

/** A part's heading with its mark beside it, on one line. The mark is the heading's neighbour, not its child, so the
 *  heading keeps its own name. */
export function Head({ children, info, label }: { children: ReactNode; info?: ReactNode; label?: string }) {
  if (!info) return <h4>{children}</h4>;
  return <div className="h4i"><h4>{children}</h4><Info label={label}>{info}</Info></div>;
}
