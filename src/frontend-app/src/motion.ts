/* When the page moves, and when it does not. The motion itself is in the stylesheet (its last section); this file
 * holds the two things the stylesheet and the components need to know about the reader:
 *
 *  - whether they asked their system for less motion (`motionOk`), and
 *  - whether their last action was a key or a pointer (`byKeys`; `data-input="keys"` on the root element).
 *
 * What a key asks for happens at once, with no motion: j and k go down the list a row at a press, and an animation on
 * each press would only hold the reader up. What a pointer asks for may move. */

/** True where the reader has not asked for less motion (and false where it cannot be asked, as in the tests). */
export function motionOk(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: no-preference)").matches;
}

/** True where a pointer can rest on a thing without pressing it: a mouse, not a finger. */
export function canHover(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia("(hover: hover) and (pointer: fine)").matches;
}

let keys = false;

/** True while the reader's last action was a key and not a pointer. */
export function byKeys(): boolean {
  return keys;
}

const MODIFIERS = new Set(["Shift", "Control", "Alt", "Meta", "CapsLock"]);

/** Follow how the reader acts, from the first event on. Called once, where the app starts; the stylesheet reads the
 *  answer from `data-input` on the root element. */
export function watchInput(): () => void {
  const root = document.documentElement;
  const set = (k: boolean) => {
    if (k === keys) return;
    keys = k;
    if (k) root.dataset.input = "keys";
    else delete root.dataset.input;
  };
  // a page that scrolls under a still pointer can report a move: only a pointer that has changed place counts
  let x: number | null = null, y: number | null = null;
  const key = (e: KeyboardEvent) => { if (!MODIFIERS.has(e.key)) set(true); };
  const down = () => set(false);
  const move = (e: PointerEvent) => {
    const moved = x != null && (e.screenX !== x || e.screenY !== y);
    x = e.screenX;
    y = e.screenY;
    if (moved) set(false);
  };
  window.addEventListener("keydown", key, true);
  window.addEventListener("pointerdown", down, true);
  window.addEventListener("pointermove", move, { capture: true, passive: true });
  return () => {
    window.removeEventListener("keydown", key, true);
    window.removeEventListener("pointerdown", down, true);
    window.removeEventListener("pointermove", move, true);
    set(false);
  };
}

/** Make a change with nothing on the page crossing over: for the one change that touches every colour at once, the
 *  theme. Controls ease their colours on a hover; left on, they would trail the rest of the page by that long. The
 *  stylesheet turns every transition off while the root carries `data-still`. */
export function still(change: () => void): void {
  const root = document.documentElement;
  root.dataset.still = "";
  change();
  const done = () => { delete root.dataset.still; };
  // two frames: the first draws the change with transitions off; only then may they come back
  if (typeof requestAnimationFrame === "function") requestAnimationFrame(() => requestAnimationFrame(done));
  else done();
}

/** Bring a part of the page into view: travelling there when a pointer asked for it and motion is welcome, and at
 *  once otherwise. */
export function bringIntoView(el: Element | null | undefined, block: ScrollLogicalPosition = "start"): void {
  el?.scrollIntoView?.({ behavior: motionOk() && !keys ? "smooth" : "auto", block });
}
