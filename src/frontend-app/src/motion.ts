/* When the page moves, and when it does not. The motion itself is in the stylesheet (its last section); this file
 * holds what the stylesheet and the components need to know about the reader:
 *
 *  - whether they asked their system for less motion (`motionOk`),
 *  - whether their last action was a key or a pointer (`byKeys`; `data-input="keys"` on the root element), and
 *  - whether the page is still opening: they have done nothing on it yet (`opening`).
 *
 * What a key asks for happens at once, with no motion: j and k go down the list a row at a press, and an animation on
 * each press would only hold the reader up. What a pointer asks for may move. What is on a page as it opens comes in
 * with it, as it did before step 3 of the redesign (abd37b8). */

/** True where the reader has not asked for less motion (and false where it cannot be asked, as in the tests). */
export function motionOk(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: no-preference)").matches;
}

/** True where a pointer can rest on a thing without pressing it: a mouse, not a finger. */
export function canHover(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia("(hover: hover) and (pointer: fine)").matches;
}

let keys = false;
let acts = 0;                  // keys and presses, from the first on
let page: string | null = null;
let openedAt = 0;              // how many there had been when this page opened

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
  const key = (e: KeyboardEvent) => { if (!MODIFIERS.has(e.key)) { acts += 1; set(true); } };
  const down = () => { acts += 1; set(false); };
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

const here = () => (typeof window === "undefined" ? "" : window.location.pathname);

/** Another page has opened (its path is not the last one seen): what the reader does from here on, they do on it.
 *  App notes each page as it is entered, and `opening` notes it too: the parts of a page are drawn before App hears
 *  of it. */
export function notePage(): void {
  if (here() !== page) newPage();
}

/** Another page opens on the same path: the first page after the onboarding, which is on "/" as well. The press that
 *  asked for it was made on the page before; from here on, what the reader does, they do on this one. */
export function newPage(): void {
  page = here();
  openedAt = acts;
}

/** True while the page is opening: since it opened, the reader has pressed no key and nothing with a pointer, they did
 *  not open it with a key, and they have not asked for less motion. What is on the page as it opens then comes in
 *  with it: the map settles on the lanes, a count counts up, the dots of a tally fall into place, the panel beside the
 *  list comes into focus. Each part asks once, as it is drawn; what the reader asks for later keeps the rules above. */
export function opening(): boolean {
  notePage();
  return motionOk() && !keys && acts === openedAt;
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
