/** An indicative sea route between two countries, for the route map: the shortest way through a small graph of sea
 *  waypoints. It shows which straits and canals a lane usually passes, not a ship's track: ports are one or two per
 *  country, and the matching itself works from the two countries (the API's `matching.chokepoints`). */

type P = [lon: number, lat: number];

/** Sea waypoints. The six the news can name as a chokepoint carry that name in `CHOKE`. */
const NODE: Record<string, P> = {
  usw: [-121, 34], use: [-73, 39], usg: [-89, 27.5], van: [-126, 48.5], hal: [-62, 43.5], mexw: [-105.5, 18.5],
  carib: [-76, 16], panama: [-79.6, 9], epac: [-90, 6], npac1: [-150, 40], npac2: [168, 42], hawaii: [-157, 22],
  jp: [141.5, 34.5], eas: [124, 31], kor: [129.5, 34.5], tw: [122.5, 23], scs: [114, 14], phil: [121, 13],
  malacca: [103.2, 1.6], andaman: [96, 6.5], bengal: [89, 15], lanka: [80.5, 5], indw: [71, 17], arab: [62, 16],
  hormuz: [56.6, 26.4], gulf: [51.5, 27], aden: [48.5, 12.8], bab: [43.4, 12.5], redsea: [38.3, 20], suez: [32.5, 30.3],
  emed: [28, 34], aegean: [25.5, 38.5], bosph: [29.1, 41.1], bsea: [34, 43.5], cmed: [15, 36], adri: [15.5, 42.5],
  wmed: [3.5, 38.5], gib: [-5.6, 35.95], iber: [-11, 40], biscay: [-6.5, 47], chan: [0, 50.2], nsea: [3.5, 53.5],
  balt: [15, 55.2], norw: [3, 62], natl: [-40, 44], atl: [-30, 12], wafr: [-18.5, 14], guinea: [1, 2.5],
  brazil: [-36, -11], santos: [-44.5, -25], plata: [-55, -36.5], cape: [18.5, -35.8], mozam: [41, -17],
  eaf: [41.5, -4.5], mad: [57, -19], java: [108, -6], ausn: [130.5, -10.5], ausw: [113, -32], ause: [154, -31],
  nz: [176, -39], peru: [-79, -12], chile: [-73.5, -33.5],
};

const EDGES = `usw-van usw-mexw usw-npac1 usw-hawaii van-npac1 npac1-npac2 npac2-jp hawaii-jp hawaii-phil mexw-epac
  epac-panama epac-peru peru-chile panama-carib carib-usg carib-use carib-natl carib-atl carib-brazil use-hal use-natl
  hal-natl usg-use natl-iber natl-biscay natl-chan natl-norw iber-gib iber-biscay biscay-chan chan-nsea nsea-balt
  nsea-norw gib-wmed wmed-cmed cmed-adri cmed-emed emed-aegean aegean-bosph bosph-bsea emed-suez suez-redsea
  redsea-bab bab-aden aden-arab aden-eaf arab-hormuz hormuz-gulf arab-indw arab-lanka indw-lanka lanka-bengal
  lanka-andaman bengal-andaman andaman-malacca malacca-scs malacca-java scs-tw scs-phil tw-eas tw-jp eas-kor eas-jp
  kor-jp phil-tw java-ausn java-ausw ausn-phil ausn-ause ausw-ause ause-nz ausw-mad lanka-ausw gib-wafr iber-wafr
  wafr-atl atl-brazil atl-natl wafr-guinea guinea-cape brazil-santos santos-plata santos-cape plata-cape cape-mozam
  mozam-eaf mozam-mad eaf-mad mad-lanka nz-chile ause-hawaii atl-guinea`.split(/\s+/).map((e) => e.split("-") as [string, string]);

/** The API's chokepoint names, at their waypoint. */
export const CHOKE: Record<string, string> = {
  hormuz: "hormuz", red_sea_bab_el_mandeb: "bab", suez: "suez", panama: "panama", malacca: "malacca", black_sea: "bosph",
};
export const CHOKE_NAME: Record<string, string> = {
  hormuz: "Strait of Hormuz", red_sea_bab_el_mandeb: "Bab el-Mandeb", suez: "Suez Canal", panama: "Panama Canal",
  malacca: "Strait of Malacca", black_sea: "Bosphorus",
};

/** A country's main seaports and the waypoint each one opens onto. Landlocked countries use the port they ship
 *  through. A few have ports on more than one sea; the route takes whichever is nearer. */
const PORTS: Record<string, [P, string][]> = {
  US: [[[-74, 40.6], "use"], [[-95, 29.3], "usg"], [[-118.2, 33.7], "usw"]],
  CA: [[[-123.1, 49.3], "van"], [[-63.6, 44.6], "hal"]], MX: [[[-104.3, 19.1], "mexw"], [[-96.1, 19.2], "usg"]],
  CN: [[[121.8, 31.2], "eas"], [[114.2, 22.4], "scs"]], HK: [[[114.2, 22.3], "scs"]], MO: [[[113.6, 22.2], "scs"]],
  TW: [[[120.3, 22.6], "tw"]], JP: [[[139.8, 35.5], "jp"]], KR: [[[129.1, 35.1], "kor"]], KP: [[[125.4, 38.7], "eas"]],
  VN: [[[106.8, 10.6], "scs"]], TH: [[[100.9, 13.1], "scs"]], MY: [[[101.4, 3], "malacca"]], SG: [[[103.8, 1.3], "malacca"]],
  ID: [[[106.9, -6.1], "java"]], PH: [[[120.9, 14.6], "phil"]], KH: [[[103.5, 10.6], "scs"]], MM: [[[96.2, 16.8], "andaman"]],
  BN: [[[115, 5], "scs"]], IN: [[[72.9, 18.9], "indw"], [[80.3, 13.1], "bengal"]], PK: [[[67, 24.8], "arab"]],
  BD: [[[91.8, 22.3], "bengal"]], LK: [[[79.9, 6.9], "lanka"]], AE: [[[55.1, 25], "gulf"]], QA: [[[51.6, 25.3], "gulf"]],
  KW: [[[48, 29.3], "gulf"]], BH: [[[50.6, 26.2], "gulf"]], IR: [[[56.3, 27.1], "gulf"]], IQ: [[[47.9, 30], "gulf"]],
  SA: [[[50.2, 26.6], "gulf"]],   // its Gulf terminals, as the matching counts Saudi Arabia: behind Hormuz
  OM: [[[58.6, 23.6], "arab"]], YE: [[[45, 12.8], "aden"]],
  DJ: [[[43.1, 11.6], "bab"]], SD: [[[37.2, 19.6], "redsea"]], ER: [[[39.5, 15.6], "redsea"]], JO: [[[35, 29.5], "redsea"]],
  SO: [[[45.3, 2], "eaf"]], ET: [[[43.1, 11.6], "bab"]], KE: [[[39.7, -4.1], "eaf"]], TZ: [[[39.3, -6.8], "eaf"]],
  MZ: [[[32.6, -26], "mozam"]], MG: [[[49.4, -18.2], "mad"]], MU: [[[57.5, -20.2], "mad"]], ZA: [[[31, -29.9], "mozam"], [[18.4, -33.9], "cape"]],
  EG: [[[29.9, 31.2], "emed"], [[32.5, 30], "suez"]], IL: [[[34.6, 31.8], "emed"]], LB: [[[35.5, 33.9], "emed"]],
  SY: [[[35.8, 35.5], "emed"]], TR: [[[29, 41], "bosph"], [[34.6, 36.8], "emed"]], GR: [[[23.6, 37.9], "aegean"]],
  CY: [[[33, 34.7], "emed"]], UA: [[[30.7, 46.5], "bsea"]], RU: [[[37.8, 44.7], "bsea"], [[30.2, 59.9], "balt"], [[131.9, 43.1], "kor"]],
  GE: [[[41.7, 42.2], "bsea"]], RO: [[[28.7, 44.2], "bsea"]], BG: [[[27.9, 43.2], "bsea"]], MD: [[[30.7, 46.5], "bsea"]],
  IT: [[[8.9, 44.4], "wmed"], [[13.8, 45.6], "adri"]], MT: [[[14.5, 35.9], "cmed"]], HR: [[[14.4, 45.3], "adri"]],
  SI: [[[13.7, 45.5], "adri"]], AL: [[[19.4, 41.3], "adri"]], ME: [[[19.1, 42.1], "adri"]], RS: [[[14.4, 45.3], "adri"]],
  BA: [[[17.4, 43], "adri"]], MK: [[[22.9, 40.6], "aegean"]], XK: [[[22.9, 40.6], "aegean"]], ES: [[[-0.3, 39.4], "wmed"], [[-8.7, 42.2], "iber"]],
  PT: [[[-9.1, 38.7], "iber"]], FR: [[[0.1, 49.5], "chan"], [[5.3, 43.3], "wmed"]], GB: [[[1.3, 51.9], "nsea"]],
  IE: [[[-6.2, 53.3], "biscay"]], BE: [[[4.3, 51.3], "nsea"]], NL: [[[4.1, 51.95], "nsea"]], DE: [[[9.9, 53.5], "nsea"]],
  LU: [[[4.3, 51.3], "nsea"]], CH: [[[4.1, 51.95], "nsea"]], AT: [[[13.8, 45.6], "adri"]], CZ: [[[9.9, 53.5], "nsea"]],
  SK: [[[9.9, 53.5], "nsea"]], HU: [[[13.8, 45.6], "adri"]], PL: [[[18.7, 54.4], "balt"]], DK: [[[12.6, 55.7], "balt"]],
  SE: [[[11.9, 57.7], "balt"]], FI: [[[25, 60.2], "balt"]], EE: [[[24.8, 59.4], "balt"]], LV: [[[24.1, 57], "balt"]],
  LT: [[[21.1, 55.7], "balt"]], BY: [[[21.1, 55.7], "balt"]], NO: [[[5.3, 60.4], "norw"]], IS: [[[-21.9, 64.1], "norw"]],
  EU: [[[4.1, 51.95], "nsea"], [[8.9, 44.4], "wmed"]], MA: [[[-5.8, 35.8], "gib"]], DZ: [[[3.1, 36.8], "wmed"]],
  TN: [[[10.2, 36.8], "cmed"]], LY: [[[13.2, 32.9], "cmed"]], SN: [[[-17.4, 14.7], "wafr"]], GH: [[[0, 5.6], "guinea"]],
  CI: [[[-4, 5.3], "guinea"]], NG: [[[3.4, 6.4], "guinea"]], CM: [[[9.7, 4], "guinea"]], AO: [[[13.2, -8.8], "guinea"]],
  BR: [[[-46.3, -24], "santos"], [[-38.5, -12.9], "brazil"]], AR: [[[-58.4, -34.6], "plata"]], UY: [[[-56.2, -34.9], "plata"]],
  PY: [[[-58.4, -34.6], "plata"]], CL: [[[-71.6, -33], "chile"]], PE: [[[-77.1, -12], "peru"]], EC: [[[-79.9, -2.3], "peru"]],
  BO: [[[-70.3, -18.5], "peru"]], CO: [[[-75.5, 10.4], "carib"], [[-77, 3.9], "epac"]], VE: [[[-66.9, 10.6], "carib"]],
  PA: [[[-79.5, 9], "panama"]], CR: [[[-83, 10], "carib"]], GT: [[[-88.6, 15.7], "carib"]], HN: [[[-87.9, 15.8], "carib"]],
  NI: [[[-83.4, 12], "carib"]], SV: [[[-89.8, 13.6], "epac"]], DO: [[[-69.9, 18.5], "carib"]], CU: [[[-82.4, 23.1], "usg"]],
  JM: [[[-76.8, 18], "carib"]], TT: [[[-61.5, 10.6], "carib"]], AU: [[[151.2, -33.9], "ause"], [[115.7, -32], "ausw"]],
  NZ: [[[174.8, -36.8], "nz"]], PG: [[[147.2, -9.5], "ausn"]], KZ: [[[37.8, 44.7], "bsea"]], UZ: [[[37.8, 44.7], "bsea"]],
  MN: [[[121.8, 31.2], "eas"]], NP: [[[88.3, 22.5], "bengal"]], LA: [[[100.9, 13.1], "scs"]], AF: [[[67, 24.8], "arab"]],
};

const RAD = Math.PI / 180;
function dist(a: P, b: P): number {
  const dLat = (b[1] - a[1]) * RAD, dLon = (b[0] - a[0]) * RAD;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[1] * RAD) * Math.cos(b[1] * RAD) * Math.sin(dLon / 2) ** 2;
  return 2 * Math.asin(Math.sqrt(h));
}

const NEAR: Record<string, [string, number][]> = {};
for (const [a, b] of EDGES) {
  const d = dist(NODE[a], NODE[b]);
  (NEAR[a] ??= []).push([b, d]);
  (NEAR[b] ??= []).push([a, d]);
}

/** Shortest way between two sets of waypoints, each with a starting cost (the leg from the port). */
function shortest(from: [string, number][], to: Map<string, number>): { nodes: string[]; cost: number } | null {
  const best = new Map<string, number>(), prev = new Map<string, string>();
  const open = new Map(from);
  for (const [n, c] of from) best.set(n, c);
  let end: string | null = null, endCost = Infinity;
  while (open.size) {
    let cur = "", c = Infinity;
    for (const [n, x] of open) if (x < c) [cur, c] = [n, x];
    open.delete(cur);
    if (c >= endCost) break;
    if (to.has(cur) && c + to.get(cur)! < endCost) [end, endCost] = [cur, c + to.get(cur)!];
    for (const [n, d] of NEAR[cur] ?? []) {
      if (c + d < (best.get(n) ?? Infinity)) {
        best.set(n, c + d);
        prev.set(n, cur);
        open.set(n, c + d);
      }
    }
  }
  if (!end) return null;
  const nodes = [end];
  while (prev.has(nodes[0]) && !from.some(([n, c]) => n === nodes[0] && best.get(n) === c)) nodes.unshift(prev.get(nodes[0])!);
  return { nodes, cost: endCost };
}

export interface Route {
  /** The route as points, port to port. */
  points: P[];
  /** The named chokepoints it passes, in the API's names. */
  passes: string[];
  /** Neighbours that trade over a land border: a straight line between two inland hubs, no sea route. */
  overland?: boolean;
}

/** Neighbours whose trade mostly crosses a land border, with the hub on each side (alphabetical by code). */
const OVERLAND: Record<string, [P, P]> = {
  "CA>US": [[-79.4, 43.7], [-90.2, 38.6]],      // Toronto; the US Midwest
  "MX>US": [[-100.3, 25.7], [-90.2, 38.6]],     // Monterrey; the same US hub, so the two lines meet
};

export function known(code: string | null): boolean {
  return !!code && code in PORTS;
}

/** The usual sea route between two countries; through `via` (a chokepoint the news says the lane depends on) when
 *  the shortest way would not pass it. Null when either country is not in the table, or they are the same. */
export function route(origin: string | null, dest: string | null, via: string[] = []): Route | null {
  if (!origin || !dest || origin === dest || !PORTS[origin] || !PORTS[dest]) return null;
  const land = OVERLAND[[origin, dest].sort().join(">")];
  if (land && !via.length) return { points: origin < dest ? [land[0], land[1]] : [land[1], land[0]], passes: [], overland: true };
  const ends = (code: string) => PORTS[code].map(([p, n]) => [n, dist(p, NODE[n])] as [string, number]);
  const port = (code: string, node: string) => PORTS[code].find(([, n]) => n === node)![0];
  let path = shortest(ends(origin), new Map(ends(dest)));
  if (!path) return null;
  for (const v of via) {
    const node = CHOKE[v];
    if (!node || path.nodes.includes(node)) continue;
    const a = shortest(ends(origin), new Map([[node, 0]])), b = shortest([[node, 0]], new Map(ends(dest)));
    if (a && b) path = { nodes: [...a.nodes, ...b.nodes.slice(1)], cost: a.cost + b.cost };
  }
  const nodes = path.nodes;
  const points: P[] = [port(origin, nodes[0]), ...nodes.map((n) => NODE[n]), port(dest, nodes[nodes.length - 1])];
  const passes = Object.entries(CHOKE).filter(([, n]) => nodes.includes(n)).map(([k]) => k);
  // the Red Sea is one passage with two named ends
  if (nodes.includes("redsea") && !passes.includes("red_sea_bab_el_mandeb")) passes.push("red_sea_bab_el_mandeb");
  return { points, passes };
}

export function chokeAt(name: string): P | null {
  return CHOKE[name] ? NODE[CHOKE[name]] : null;
}
