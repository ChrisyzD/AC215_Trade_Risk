import { useState } from "react";
import { country, joinNames, plural } from "../format";
import { CHOKE_NAME, chokeAt, route } from "../route";
import type { MatchingProfile } from "../types";
import { HEIGHT, LAND, TOP } from "../worldmap";

/** One update, as the map needs it: where it stands, the lanes it touches, and the chokepoint it is about. */
export interface MapUpdate {
  id: string;
  title: string;
  word: string;
  /** act: in effect or under way; watch: proposed, threatened or in talks; none: it does not colour the map. */
  weight: "act" | "watch" | "none";
  chokepoint: string | null;
  /** `route`: the update is about a strait or canal on this lane's sea route. */
  lanes: { good: string; origin: string | null; dest: string | null; route: boolean }[];
}

type P = [number, number];
const cap = (t: string) => t[0].toUpperCase() + t.slice(1);
type Weight = MapUpdate["weight"];
const RANK: Record<Weight, number> = { act: 2, watch: 1, none: 0 };
const ASPECT = 2.6;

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

/** The reader's lanes on a map: each as an indicative sea route, the straits and canals it passes, and which of
 *  them the news reports a disruption at. A line is coloured by the firmest update on that lane. Everything on it is
 *  also in the rows and in the lanes table: the map adds where, not what. */
export function RouteMap({ matching: m, updates, name }: { matching: MatchingProfile; updates: MapUpdate[]; name: (good: string) => string }) {
  const [tip, setTip] = useState<string | null>(null);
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
  if (!drawn.length) return null;
  const skipped = [...pairs.values()].filter((p) => p.origin !== p.dest && !drawn.some((d) => d.origin === p.origin && d.dest === p.dest));

  const chokes = [...new Set(drawn.flatMap((d) => d.r.passes))].map((name) => {
    const on = updates.filter((u) => u.chokepoint === name);
    const weight = on.reduce<Weight>((w, u) => (RANK[u.weight] > RANK[w] ? u.weight : w), "none");
    const [lon, lat] = chokeAt(name)!;
    return { name, on, weight, p: [lon + 180, TOP - lat] as P };
  });
  // every end of a line gets a dot; a country is named once, at the end of its firmest lane
  const ends = [...drawn].sort((a, b) => RANK[b.weight] - RANK[a.weight]).flatMap((d) => {
    const first = d.r.points[0], last = d.r.points[d.r.points.length - 1];
    return [{ code: d.origin, p: [first[0] + 180, TOP - first[1]] as P }, { code: d.dest, p: [last[0] + 180, TOP - last[1]] as P }];
  });
  const places = ends.filter((e, i) => ends.findIndex((x) => x.p[0] === e.p[0] && x.p[1] === e.p[1]) === i)
    .map((e, i, all) => ({ ...e, named: all.findIndex((x) => x.code === e.code) === i }));
  const v = box(drawn.flatMap((d) => d.lines), [...chokes.map((c) => c.p), ...places.map((c) => c.p)]);
  const pct = ([x, y]: P) => ({ left: `${((x - v.x) / v.w) * 100}%`, top: `${((y - v.y) / v.h) * 100}%` });
  const inView = ([x, y]: P) => x >= v.x && x <= v.x + v.w && y >= v.y && y <= v.y + v.h;
  const laneTip = (d: (typeof drawn)[number]) =>
    `${cap(joinNames(d.goods.map(name)))} from ${country(d.origin)} to ${country(d.dest)}` +
    (d.r.overland ? ", over the land border" : d.r.passes.length ? `, by way of ${joinNames(d.r.passes.map((c) => `the ${CHOKE_NAME[c]}`))}` : "") +
    (d.on.length ? `. ${d.on.map((u) => `${u.word}: ${u.title}`).join("; ")}.` : ". Nothing found on this lane in these reports.");
  // a name goes to the left of its dot when another dot sits close on its right, so names do not run over each other
  const dots = [...places.map((c) => c.p), ...chokes.map((c) => c.p)];
  // ... or under it, when the left would push it off the map's edge
  const side = (p: P) => (p[0] - v.x > v.w * 0.86 ? "left"   // at the right edge a name on the right would be cut off
    : !dots.some((q) => q !== p && q[0] > p[0] && q[0] - p[0] < v.w * 0.16 && Math.abs(q[1] - p[1]) < v.h * 0.09) ? ""
    : p[0] - v.x > v.w * 0.28 ? "left" : "below");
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
      <div className="section-head" style={{ padding: 0 }}>
        <h2 className="h2">Your lanes on a map</h2>
        <span className="muted s15">The usual way between the two countries, not a ship's track</span>
      </div>
      <div className="routemap-frame" style={{ aspectRatio: `${v.w} / ${v.h}` }}>
        <svg viewBox={`${v.x} ${v.y} ${v.w} ${v.h}`} preserveAspectRatio="xMidYMid meet" role="img"
          aria-label={`Map of ${drawn.length} ${plural(drawn.length, "lane")}. ${drawn.map(laneTip).join(" ")}`}>
          <path d={LAND} className="routemap-land" />
          {order.map((d) => d.lines.map((line, i) => (
            <g key={`${d.origin}>${d.dest}:${i}`} onMouseEnter={() => setTip(laneTip(d))} onMouseLeave={() => setTip(null)}>
              <polyline points={line.map((p) => p.join(",")).join(" ")} className="routemap-hit" />
              <polyline points={line.map((p) => p.join(",")).join(" ")} className={`routemap-line ${d.weight}`} />
            </g>
          )))}
        </svg>
        {places.filter((c) => inView(c.p)).map((c) => (
          <span key={`${c.code}${c.p.join()}`} className={`routemap-place ${sideOf(c)}${c.code === m.home ? " home" : ""}`} style={pct(c.p)}><i />{c.named && label(c)}</span>
        ))}
        {chokes.filter((c) => inView(c.p)).map((c) => {
          const text = c.on.length ? `${CHOKE_NAME[c.name]}. ${c.on.map((u) => `${u.word}: ${u.title}`).join("; ")}.`
            : `${CHOKE_NAME[c.name]}: on your route; no disruption found in these reports.`;
          const go = () => {
            const row = document.getElementById(`upd-${c.on[0]?.id}`);
            row?.scrollIntoView({ behavior: "smooth", block: "nearest" });
            row?.querySelector<HTMLElement>("details.pick > summary")?.click();   // beside the list: open it in the panel
          };
          return (
            <button key={c.name} type="button" className={`routemap-choke ${c.weight} ${c.on.length ? side(c.p) : ""}`} style={pct(c.p)} aria-label={text}
              onMouseEnter={() => setTip(text)} onMouseLeave={() => setTip(null)} onFocus={() => setTip(text)} onBlur={() => setTip(null)}
              onClick={c.on.length ? go : undefined}>
              <i />{c.on.length > 0 && <span>{CHOKE_NAME[c.name]}</span>}
            </button>
          );
        })}
      </div>
      <p className="routemap-tip small" aria-live="polite">{tip ?? "Point at a line or a dot for what is on it. A dot with a name has an update: press it to go there."}</p>
      <ul className="routemap-key small muted">
        {has("act") && <li><i className="k-line act" />in effect or under way</li>}
        {has("watch") && <li><i className="k-line watch" />proposed or in talks</li>}
        {has("none") && <li><i className="k-line none" />nothing confirmed for your goods</li>}
        {chokes.length > 0 && <li><i className="k-dot" />strait or canal on a route</li>}
        {chokes.some((c) => c.weight === "act") && <li><i className="k-dot act" />disruption reported there</li>}
      </ul>
      {skipped.length > 0 && <p className="small muted" style={{ margin: 0 }}>Not drawn: {joinNames(skipped.map((p) => `${country(p.origin)} to ${country(p.dest)}`))} (no port on file for one of the two).</p>}
    </section>
  );
}
