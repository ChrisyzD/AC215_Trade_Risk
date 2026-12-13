import { useEffect, useLayoutEffect, useRef, useState, type MouseEvent } from "react";
import { country, joinNames, plural } from "../format";
import { bringIntoView, opening } from "../motion";
import { CHOKE_NAME, chokeAt, route } from "../route";
import type { MatchingProfile } from "../types";
import { HEIGHT, LAND, TOP } from "../worldmap";
import { Info } from "./Info";

/** One update, as the map needs it: where it stands, the lanes it touches, and the chokepoint it is about. */
export interface MapUpdate {
  id: string;
  title: string;
  word: string;
  /** act: in effect or under way; watch: proposed, threatened or in talks; none: it does not colour the map. */
  weight: "act" | "watch" | "none";
  chokepoint: string | null;
  /** How many reports the update rests on: shown beside a strait's name. */
  reports?: number;
  /** `route`: the update is about a strait or canal on this lane's sea route. */
  lanes: { good: string; origin: string | null; dest: string | null; route: boolean }[];
}

type P = [number, number];
const cap = (t: string) => t[0].toUpperCase() + t.slice(1);
type Weight = MapUpdate["weight"];
const RANK: Record<Weight, number> = { act: 2, watch: 1, none: 0 };
const ASPECT = 2.6;
/** What a line's colour says, in the words of the page's groups. */
const WEIGHT: Record<Weight, string> = { act: "in effect or under way", watch: "decided, proposed or in talks", none: "not confirmed, or not naming your goods" };
const WEIGHTS: Weight[] = ["act", "watch", "none"];

/** What is on a lane or at a strait, as the pointer finds it: a name, how the lane runs, and a line per standing. Never
 *  the updates themselves: those are the rows under the map, and a lane can carry a dozen. */
type Tip = { head: string; sub?: string; rows: { tone: Weight; text: string }[]; note?: string };

/** How many updates stand where, firmest first. */
function tally(on: MapUpdate[]): { tone: Weight; n: number }[] {
  return WEIGHTS.map((tone) => ({ tone, n: on.filter((u) => u.weight === tone).length })).filter((r) => r.n > 0);
}

/** A route in the map's units, cut where it leaves one edge of the world and comes back on the other. */
function pieces(points: P[]): P[][] {
  const out: P[][] = [[]];
  points.forEach((p, i) => {
    const q: P = [p[0] + 180, TOP - p[1]];
    const prev = points[i - 1];
    if (prev && Math.abs(p[0] - prev[0]) > 180) {
      const west = p[0] < prev[0];                                  // going east over the date line
      const span = west ? 180 - prev[0] + (p[0] + 180) : prev[0] + 180 + (180 - p[0]);
      const t = (west ? 180 - prev[0] : prev[0] + 180) / span;
      const y = TOP - (prev[1] + (p[1] - prev[1]) * t);
      out[out.length - 1].push([west ? 360 : 0, y]);
      out.push([[west ? 0 : 360, y]]);
    }
    out[out.length - 1].push(q);
  });
  return out;
}

function box(lines: P[][], dots: P[]): { x: number; y: number; w: number; h: number } {
  const pts = [...lines.flat(), ...dots];
  if (lines.some((l) => l.some(([x]) => x === 0 || x === 360))) return { x: 0, y: 0, w: 360, h: HEIGHT };   // a route crosses the date line
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  let w = Math.max(...xs) - Math.min(...xs) + 36, h = Math.max(...ys) - Math.min(...ys) + 24;
  w = Math.max(w, 110, h * ASPECT);
  h = w / ASPECT;
  if (w >= 360) return { x: 0, y: 0, w: 360, h: HEIGHT };
  const cx = (Math.max(...xs) + Math.min(...xs)) / 2, cy = (Math.max(...ys) + Math.min(...ys)) / 2;
  return { x: Math.min(Math.max(0, cx - w / 2), 360 - w), y: Math.min(Math.max(0, cy - h / 2), Math.max(0, HEIGHT - h)), w, h: Math.min(h, HEIGHT) };
}

type Box = { x: number; y: number; w: number; h: number };

/** The part of the map around some points, in the frame's own proportions: where the view goes when an update is
 *  picked. Never wider than the whole view, and never so close that the place loses its surroundings. */
function around(pts: P[], full: Box): Box {
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  const ratio = full.w / full.h;
  let w = Math.max(Math.max(...xs) - Math.min(...xs) + 30, (Math.max(...ys) - Math.min(...ys) + 20) * ratio, full.w * 0.42, 64);
  w = Math.min(w, full.w);
  const h = w / ratio;
  const cx = (Math.max(...xs) + Math.min(...xs)) / 2, cy = (Math.max(...ys) + Math.min(...ys)) / 2;
  return { x: Math.min(Math.max(full.x, cx - w / 2), full.x + full.w - w), y: Math.min(Math.max(full.y, cy - h / 2), full.y + full.h - h), w, h };
}

/** Where the land and the lanes stand for a view. The map is drawn once, in the units of the whole view, and this
 *  moves and scales it so that `v` fills the frame. The stylesheet carries it from one view to the next (a transition
 *  on this transform, and on each name's place): the map travels to a place, it does not jump, and nothing is drawn
 *  again by us on the way. A reader who asked for less motion, or who picked with a key, gets the new view at once. */
function camera(v: Box, full: Box): string {
  const k = full.w / v.w;
  return `translate(${(full.x - v.x * k).toFixed(3)}px, ${(full.y - v.y * k).toFixed(3)}px) scale(${k.toFixed(5)})`;
}

/** A second tip asked for this soon after the last one went is there at once: the pointer is reading along the map. */
const WARM_MS = 300;

/** As the page opens the map comes in a little wide and settles on the lanes, as it did before step 3 of the redesign
 *  (abd37b8): from a view 36% wider, over 950ms, its width easing out as 1 - (1 - t)^4 (the stylesheet's
 *  --ease-settle draws the same frames), its names fading in from 350ms. Not on a page opened with a key, nor for a
 *  reader who asked for less motion (motion.ts, `opening`). */
const SETTLE_MS = 950;
const wide = (v: Box): Box => ({ x: v.x - v.w * 0.18, y: v.y - v.h * 0.18, w: v.w * 1.36, h: v.h * 1.36 });

/** The reader's lanes on a map: each as an indicative sea route, the straits and canals it passes, and which of
 *  them the news reports a disruption at. A line is coloured by the firmest update on that lane. Everything on it is
 *  also in the rows and in the lanes table: the map adds where, not what. */
export function RouteMap({ matching: m, updates, news, name, focus, onReset, onOpen, onLane }: {
  matching: MatchingProfile; updates: MapUpdate[]; name: (good: string) => string;
  /** The reports are still being read, or could not be: the lanes are drawn all the same (they are the reader's own
   *  trade, and need no report), and where the map would say that nothing was found it says this. */
  news?: "reading" | "failed";
  /** The update the reader picked: the map travels to its lane or its strait. */
  focus?: string | null; onReset?: () => void;
  /** A strait's dot was pressed: show this update, wherever on the page it is. */
  onOpen?: (id: string) => void;
  /** A lane was pressed: show the list of what is on each lane. */
  onLane?: () => void;
}) {
  const [tip, setTipState] = useState<Tip | null>(null);
  // the first tip grows out of the pointer; the next, asked for as the pointer moves along the map, is simply there
  const [instant, setInstant] = useState(false);
  const gone = useRef(-1e9);
  const setTip = (t: Tip | null) => {
    if (t) setInstant(performance.now() - gone.current < WARM_MS);
    else gone.current = performance.now();
    setTipState(t);
  };
  // once the map has been drawn, a label that appears is one whose side or words changed with the view, and the
  // stylesheet lets it wait for the map to arrive (`settled`); at the page's first sight every label comes with the map
  const [settled, setSettled] = useState(false);
  useEffect(() => setSettled(true), []);
  // as the page opens: drawn wide for a frame, then carried to the lanes; the frame is marked until it has settled
  const [arriving, setArriving] = useState<"wide" | "settle" | null>(() => (opening() ? "wide" : null));
  useEffect(() => {
    if (arriving === "wide") {
      // two frames: the first draws the map wide, and only then is it carried in
      let raf = requestAnimationFrame(() => { raf = requestAnimationFrame(() => setArriving("settle")); });
      return () => cancelAnimationFrame(raf);
    }
    if (arriving === "settle") {
      const t = setTimeout(() => setArriving(null), SETTLE_MS);
      return () => clearTimeout(t);
    }
    return undefined;
  }, [arriving]);
  // the tip follows the pointer without drawing the map again: its place is written straight to the element, as a
  // move (not a new left and top), so following lays nothing out
  const frame = useRef<HTMLDivElement | null>(null);
  const pop = useRef<HTMLDivElement | null>(null);
  const at = useRef({ x: 0.5, y: 0.5 });
  const put = () => {
    const el = pop.current, f = frame.current;
    if (!el || !f) return;
    const W = f.offsetWidth, H = f.offsetHeight, w = el.offsetWidth, h = el.offsetHeight;
    const x = at.current.x * W, y = at.current.y * H;
    // beside the pointer, on the side that has room, and never off the map's sides; over it in the lower half
    const right = x + 14 + w <= W - 4;
    const left = right ? x + 14 : Math.max(4, Math.min(x - 14 - w, W - w - 4));
    const over = at.current.y > 0.55;
    el.style.translate = `${left}px ${over ? y - 12 - h : y + 16}px`;
    el.style.transformOrigin = `${right ? "left" : "right"} ${over ? "bottom" : "top"}`;      // it grows from the pointer's corner
  };
  useLayoutEffect(put);
  const follow = (e: MouseEvent) => {
    const r = frame.current?.getBoundingClientRect();
    if (!r?.width || !r.height) return;
    at.current = { x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height };
    put();
  };
  const pairs = new Map<string, { origin: string; dest: string; goods: string[] }>();
  const add = (good: string, origin: string, dest: string) => {
    const k = `${origin}>${dest}`;
    const e = pairs.get(k) ?? { origin, dest, goods: [] };
    if (!e.goods.includes(good)) e.goods.push(good);
    pairs.set(k, e);
  };
  for (const b of m.buys) for (const c of b.from) add(b.label, c, m.home);
  for (const s of m.sells) for (const c of s.to) add(s.label, m.home, c);

  const drawn = [...pairs.values()].flatMap((p) => {
    const on = updates.filter((u) => u.lanes.some((l) => l.origin === p.origin && l.dest === p.dest));
    // only a strait the lane is matched to by its route is put on the line; a port attack near the supplier is not
    const via = on.filter((u) => u.lanes.some((l) => l.origin === p.origin && l.dest === p.dest && l.route)).map((u) => u.chokepoint).filter((c): c is string => !!c);
    const r = route(p.origin, p.dest, via);
    if (!r) return [];
    const weight = on.reduce<Weight>((w, u) => (RANK[u.weight] > RANK[w] ? u.weight : w), "none");
    return [{ ...p, r, on, weight, lines: pieces(r.points) }];
  });
  const skipped = [...pairs.values()].filter((p) => p.origin !== p.dest && !drawn.some((d) => d.origin === p.origin && d.dest === p.dest));

  const chokes = [...new Set(drawn.flatMap((d) => d.r.passes))].map((name) => {
    const on = updates.filter((u) => u.chokepoint === name);
    const weight = on.reduce<Weight>((w, u) => (RANK[u.weight] > RANK[w] ? u.weight : w), "none");
    const [lon, lat] = chokeAt(name)!;
    return { name, on, weight, reports: on.reduce((n, u) => n + (u.reports ?? 0), 0), p: [lon + 180, TOP - lat] as P };
  });
  // every end of a line gets a dot; a country is named once, at the end of its firmest lane
  const ends = [...drawn].sort((a, b) => RANK[b.weight] - RANK[a.weight]).flatMap((d) => {
    const first = d.r.points[0], last = d.r.points[d.r.points.length - 1];
    return [{ code: d.origin, p: [first[0] + 180, TOP - first[1]] as P }, { code: d.dest, p: [last[0] + 180, TOP - last[1]] as P }];
  });
  const places = ends.filter((e, i) => ends.findIndex((x) => x.p[0] === e.p[0] && x.p[1] === e.p[1]) === i)
    .map((e, i, all) => ({ ...e, named: all.findIndex((x) => x.code === e.code) === i }));
  // the whole of the reader's lanes; with nothing to draw, the world, so the hooks below still have a view
  const full: Box = drawn.length ? box(drawn.flatMap((d) => d.lines), [...chokes.map((c) => c.p), ...places.map((c) => c.p)]) : { x: 0, y: 0, w: 360, h: HEIGHT };
  // the picked update: its strait when it is about one on these routes, otherwise the lanes it touches
  const picked = focus ? updates.find((u) => u.id === focus) : undefined;
  const strait = picked?.chokepoint ? chokes.find((c) => c.name === picked.chokepoint) : undefined;
  const lanesOn = picked ? drawn.filter((d) => d.on.includes(picked)) : [];
  const zoomed = !!picked && (!!strait || lanesOn.length > 0) && full.w < 360;      // a view over the date line stays whole
  const v = zoomed ? around(strait ? [strait.p] : lanesOn.flatMap((d) => d.lines.flat()), full) : full;
  const view = arriving === "wide" ? wide(v) : v;      // where the map is drawn: wide for its first frame as the page opens
  if (!drawn.length) return null;

  // a name's place in the view, as a share of the frame's width and height. Each name sits at the corner of a layer
  // the size of the frame (`routemap-at`), and the layer is moved by that share of itself: so the stylesheet can carry
  // a name along with the map when the view changes, and a resized window moves it at once (the share is the same)
  const spot = ([x, y]: P) => ({ translate: `${(((x - view.x) / view.w) * 100).toFixed(3)}% ${(((y - view.y) / view.h) * 100).toFixed(3)}%` });
  // every name is on the page all the time, so it can travel with the map; one outside the view is hidden (`out`)
  const inView = ([x, y]: P) => x >= v.x + v.w * 0.02 && x <= v.x + v.w * 0.98 && y >= v.y + v.h * 0.04 && y <= v.y + v.h * 0.96;
  type Lane = (typeof drawn)[number];
  // with no report read, an empty lane is not a finding
  const unread = news === "reading" ? "the latest reports are still being read" : news === "failed" ? "the latest reports could not be read" : null;
  const way = (d: Lane) => (d.r.overland ? "over the land border" : d.r.passes.length ? `by way of ${joinNames(d.r.passes.map((c) => `the ${CHOKE_NAME[c]}`))}` : "");
  // a lane in a sentence, for a reader who cannot see the map: how many updates stand where, not each of them
  const laneText = (d: Lane) =>
    `${cap(joinNames(d.goods.map(name)))} from ${country(d.origin)} to ${country(d.dest)}${way(d) ? `, ${way(d)}` : ""}: ` +
    (d.on.length ? `${tally(d.on).map((r) => `${r.n} ${WEIGHT[r.tone]}`).join(", ")}.` : unread ? `${unread}.` : "nothing found in these reports.");
  const laneTip = (d: Lane): Tip => ({
    head: `${cap(joinNames(d.goods.map(name)))} · ${cap(country(d.origin))} → ${country(d.dest)}`,
    sub: way(d),
    rows: tally(d.on).map((r) => ({ tone: r.tone, text: `${r.n} ${WEIGHT[r.tone]}` })),
    note: d.on.length ? (onLane ? "Press the line to open Your lanes." : "") : unread ? `${cap(unread)}.` : "Nothing found on this lane in these reports.",
  });
  // the firmest update at a strait stands for it; the others are counted
  const firmest = (on: MapUpdate[]) => [...on].sort((a, b) => RANK[b.weight] - RANK[a.weight])[0];
  const pressLane = () => {
    if (typeof window.matchMedia === "function" && window.matchMedia("(hover: none)").matches) return;   // a touch shows the tip; it does not leave the map
    onLane?.();
  };
  // a name goes to the left of its dot when another dot sits close on its right, so names do not run over each other
  const dots = [...places.map((c) => c.p), ...chokes.map((c) => c.p)];
  // ... or under it, when the left would push it off the map's edge; or over it, when that dot sits lower.
  // Sides are worked out for where the view is going. A label that has to change sides is drawn anew (its key is its
  // side): it goes from the old side at once and is on the new one when the map arrives, not half-way, where it
  // could stand off the map's edge.
  const side = (p: P, long = false) => {
    if (p[0] - v.x > v.w * (long ? 0.68 : 0.86)) return "left";   // near the right edge a name on the right would be cut off
    const near = dots.filter((q) => q !== p && q[0] > p[0] && q[0] - p[0] < v.w * 0.16 && Math.abs(q[1] - p[1]) < v.h * 0.09);
    if (!near.length) return "";
    if (p[0] - v.x > v.w * 0.28) return "left";
    return near.some((q) => q[1] > p[1]) ? "above" : "below";
  };
  // countries whose dots sit almost on each other (Qatar and Saudi Arabia) share one name tag, on the first of them
  const close = (a: P, b: P) => Math.abs(a[0] - b[0]) < v.w * 0.05 && Math.abs(a[1] - b[1]) < v.h * 0.09;
  const named = places.filter((c) => c.named);
  // ... and a tag that goes to the left hangs on the leftmost of them, or it would run over the others' dots
  const groupOf = (c: (typeof places)[number]) => named.filter((x) => close(x.p, c.p));
  const sideOf = (c: (typeof places)[number]) => side((groupOf(c)[0] ?? c).p);
  const label = (c: (typeof places)[number]) => {
    const group = groupOf(c);
    const holder = sideOf(c) === "left" ? group.reduce((a, x) => (x.p[0] < a.p[0] ? x : a), group[0]) : group[0];
    return holder === c ? cap(joinNames(group.map((x) => country(x.code)))) : "";
  };
  const order = [...drawn].sort((a, b) => RANK[a.weight] - RANK[b.weight]);      // the firmest drawn last, on top
  const has = (w: Weight) => drawn.some((d) => d.weight === w);

  return (
    <section className="stack routemap" style={{ gap: 8 }} aria-label="Your lanes on a map">
      <div className="section-head sr-only">
        <h2 className="h2">Your lanes on a map</h2>
        <span className="muted s15">The usual way between the two countries, not a ship's track</span>
      </div>
      <div className={`routemap-frame${settled ? " settled" : ""}${arriving ? " arriving" : ""}`} style={{ aspectRatio: `${full.w} / ${full.h}` }} ref={frame}>
        <svg viewBox={`${full.x} ${full.y} ${full.w} ${full.h}`} preserveAspectRatio="xMidYMid meet" role="img"
          aria-label={`Map of ${drawn.length} ${plural(drawn.length, "lane")}. ${drawn.map(laneText).join(" ")}`}>
          <g className="routemap-cam" style={{ transform: camera(view, full) }}>
            <path d={LAND} className="routemap-land" />
            {order.map((d) => d.lines.map((line, i) => (
              <g key={`${d.origin}>${d.dest}:${i}`} className={[picked && !d.on.includes(picked) ? "dim" : "", onLane && d.on.length ? "press" : ""].filter(Boolean).join(" ") || undefined}
                onMouseEnter={(e) => { follow(e); setTip(laneTip(d)); }} onMouseMove={follow} onMouseLeave={() => setTip(null)}
                onClick={onLane && d.on.length ? pressLane : undefined}>
                <polyline points={line.map((p) => p.join(",")).join(" ")} className="routemap-hit" />
                <polyline points={line.map((p) => p.join(",")).join(" ")} className={`routemap-line ${d.weight}`} />
              </g>
            )))}
          </g>
        </svg>
        {/* the names, in a layer that cuts off the ones that have travelled out of the view; the tip is not in it */}
        <div className="routemap-names">
        {places.map((c) => {
          const seen = inView(c.p);
          return (
            <span key={`${c.code}${c.p.join()}`} className="routemap-at" style={spot(c.p)}>
              <span className={`routemap-place ${sideOf(c)}${c.code === m.home ? " home" : ""}${seen ? "" : " out"}`}
                aria-hidden={seen ? undefined : true}><i />{c.named && label(c) && <b key={`${sideOf(c)}:${label(c)}`}>{label(c)}</b>}</span>
            </span>
          );
        })}
        {chokes.map((c) => {
          const seen = inView(c.p);
          const top = c.on.length ? firmest(c.on) : null;
          const more = c.on.length - 1;
          // an update titled by its strait ("Strait of Hormuz: route closed") does not say the name twice
          const what = top ? (top.title.startsWith(`${CHOKE_NAME[c.name]}: `) ? top.title.slice(CHOKE_NAME[c.name].length + 2) : top.title) : "";
          const text = top ? `${CHOKE_NAME[c.name]}. ${top.word}: ${what}${more > 0 ? `, and ${more} more ${plural(more, "update")}` : ""}.`
            : `${CHOKE_NAME[c.name]}: on your route; ${unread ?? "no disruption found in these reports"}.`;
          const tipOf: Tip = top
            ? { head: CHOKE_NAME[c.name], rows: [{ tone: top.weight, text: `${top.word}: ${what}` }],
              note: `Press the dot to open this update.${more > 0 ? ` ${more} more here.` : ""}` }
            : { head: CHOKE_NAME[c.name], rows: [], note: `On your route. ${unread ? cap(unread) : "No disruption found in these reports"}.` };
          const show = () => {
            at.current = { x: (c.p[0] - v.x) / v.w, y: (c.p[1] - v.y) / v.h };
            setTip(tipOf);
          };
          const go = () => {
            if (!top) return;
            if (onOpen) return onOpen(top.id);
            const row = document.getElementById(`upd-${top.id}`);
            bringIntoView(row, "nearest");
            row?.querySelector<HTMLElement>("details.pick > summary")?.click();   // beside the list: open it in the panel
          };
          return (
            <span key={c.name} className="routemap-at" style={spot(c.p)}>
              <button type="button" className={`routemap-choke ${c.weight} ${c.on.length ? side(c.p, true) : ""}${seen ? "" : " out"}`} aria-label={text}
                aria-hidden={seen ? undefined : true} tabIndex={seen ? undefined : -1}
                onMouseEnter={show} onMouseLeave={() => setTip(null)} onFocus={show} onBlur={() => setTip(null)}
                onClick={top ? go : undefined}>
                <i />{c.on.length > 0 && <span key={side(c.p, true)}>{CHOKE_NAME[c.name]}{c.reports > 0 && <em>{c.reports.toLocaleString("en-US")} {plural(c.reports, "report")}</em>}</span>}
              </button>
            </span>
          );
        })}
        </div>
        {tip && (
          <div ref={pop} className="routemap-pop" role="tooltip" data-instant={instant ? "" : undefined}>
            <b>{tip.head}</b>
            {tip.sub && <span className="sub">{tip.sub}</span>}
            {tip.rows.map((r) => <span key={r.tone + r.text} className="r"><i className={r.tone} />{r.text}</span>)}
            {tip.note && <span className="sub">{tip.note}</span>}
          </div>
        )}
        {/* the key to the lines and dots waits behind the mark: the tip names each standing in its own colour */}
        <Info label="How to read the map" className="routemap-info">
          <span className="ip">Each line is one of your lanes: the usual way between the two countries, not a ship's track. Point at a line or a dot for what is on it.</span>
          <span className="ip routemap-key">
            {has("act") && <span><i className="k-line act" />in effect or under way</span>}
            {has("watch") && <span><i className="k-line watch" />decided, proposed or in talks</span>}
            {has("none") && <span><i className="k-line none" />{unread ?? "nothing confirmed for your goods"}</span>}
            {chokes.length > 0 && <span><i className="k-dot" />strait or canal on a route</span>}
            {chokes.some((c) => c.weight === "act") && <span><i className="k-dot act" />disruption reported there</span>}
          </span>
          {skipped.length > 0 && <span className="ip">Not drawn: {joinNames(skipped.map((p) => `${country(p.origin)} to ${country(p.dest)}`))} (no port on file for one of the two).</span>}
        </Info>
        {zoomed && onReset && <button type="button" className="routemap-reset" onClick={onReset}>All lanes</button>}
      </div>
    </section>
  );
}
