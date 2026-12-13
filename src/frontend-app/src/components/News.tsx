import { Fragment, useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";

import { api } from "../api";
import { country, countWord, fmt, fmtRange, joinNames, named, plural, stamp, topicText, utcTime } from "../format";
import { presets } from "../presets";
import { useApp, useAsync } from "../state";
import { bringIntoView, opening } from "../motion";
import { savedTrades } from "../trades";
import type { ForecastQuestion, OfficialLink, Profile, Stories, Story, StoryMatch, StoryVerdict, UserMeasure } from "../types";
import { EventArticles, EventStoryline, eventDeck, OtherNews } from "./Events";
import { Head, Info } from "./Info";
import { LiveStrip, useLive } from "./Live";
import { exploreLink, MeasureDetail, measureKey, measureStanding, measureText, measureTone, middle, short, YourMeasures } from "./Measures";
import { chance, datesText, dueText, firstRated, LandedLine, ModelValues, NextQuestions, nextWord, passedText, q2s, q2Text } from "./record";
import { RouteMap, type MapUpdate } from "./RouteMap";
import { Count, Hit, KindIcon, Meter, Seal, StageRail, Tally } from "./visual";

/* The news page, built the way its readers' daily reading is built (docs/design/USER_RESEARCH.md): rows, not cards;
 * what is in effect apart from what is only proposed; each row a status, a one-line title, the line of the reader's
 * trade it affects, and labelled facts with their dates; the detail opens in place. Nothing internal (stage codes,
 * model names, "storyline") is shown as it is stored. */

const LADDER = [["rumor", "Rumoured"], ["proposal", "Proposed"], ["passed", "Adopted"], ["in_force", "In force"]] as const;
const STEP: Record<string, number> = { rumor: 0, threatened: 0, proposal: 1, passed: 2, in_force: 3 };
const INSTRUMENT: Record<string, string> = {
  import_barrier: "Import measure (tariff, quota or border rule)", trade_defence: "Trade-defence duty", export_barrier: "Export limit",
  sanctions: "Sanctions", sps_tbt: "Product rule", subsidy: "Subsidy", localisation_requirement: "Local-content rule",
  export_promotion: "Export support", trade_agreement: "Trade agreement or talks",
};
const DISRUPTION: Record<string, string> = {
  route_or_port_closure: "Route or port closed", shipping_attack: "Attack on shipping",
  output_or_export_halt: "Output or exports halted", accident_fire_outage: "Accident or outage",
  natural_disaster: "Natural disaster", strike: "Strike", shortage: "Shortage", congestion_delay: "Congestion and delays",
};

/** What an update does to the reader's lane, by how it touches it and which way. */
const EFFECT: Record<string, string> = {
  "landed_cost/cost_up": "could cost more to import, or be restricted",
  "landed_cost/cost_down": "could cost less to import",
  "landed_cost/changes": "the duty you pay may change",
  "supply/supply_cut": "supply could be cut",
  "supply/supply_eases": "supply could ease",
  "supply/changes": "supply may change",
  "market_access/harder_to_sell": "could be harder to sell there",
  "market_access/easier_to_sell": "could be easier to sell there",
  "market_access/changes": "your access to that market may change",
  "competitor/rivals_hit": "your rivals there are hit",
  "competitor/rivals_helped": "your rivals there are helped",
  "own_government/harder_to_sell": "your own government makes exporting harder",
  "own_government/support": "your own government supports exporting",
  "protection/rivals_hit": "imports that compete with you are hit",
  "protection/rivals_helped": "imports that compete with you get easier",
  "market_supply/tighter_supply": "supply on the market could tighten",
  "market_supply/more_supply": "more supply could reach the market",
  "substitution/relative_price": "other origins of the same goods are hit; prices may shift",
  "same_goods/relative_price": "a measure on the same goods; prices may shift",
  "diversion/prices_and_follow_on": "your supplier is hit in another market; prices may follow",
  "compliance/screening": "sanctions screening may apply",
  "route/delay_and_freight": "transit could be slower and freight could cost more",
  "local_disruption/delay": "shipments could be delayed",
  "commodity/price": "the price could move",
};
const MATCHED: Record<string, string> = {
  hs4: "the same HS heading", words: "the product by name", hs2: "the same HS chapter", sector: "the same sector",
  all_goods: "a measure on all goods",
};
/** A match that does not name the reader's goods must say so where the effect is stated, not in small print. */
const LOOSE: Record<string, string> = {
  hs2: "your goods are not named; the reports name other goods in the same HS chapter",
  sector: "your goods are not named; the match is on the broad sector only",
  all_goods: "your goods are not named; the measure is reported as covering all goods",
};

const ACRONYM = new Set(["pe", "pp", "pes", "rmg", "lng", "lpg", "pvc", "led", "lcd", "pet", "hdpe", "ldpe", "lfp", "ev", "evs", "pcb", "pcbs", "tv", "tvs", "dram", "cpu", "gpu"]);

/** A good's name as written in a sentence: acronyms in capitals, the first letter raised when it starts one. */
export function goodName(label: string, first = false): string {
  const t = label.split(/([\s/]+)/).map((w) => (ACRONYM.has(w.toLowerCase()) ? w.toUpperCase() : w)).join("");
  return first ? t[0].toUpperCase() + t.slice(1) : t;
}

/** "Auto parts from Canada" / "Soybeans to China": the lane of the reader's trade an update lands on. */
function laneText(l: StoryMatch["lane"], first = true): string {
  const good = l.good ? goodName(l.good, first) : first ? "Your goods" : "your goods";
  if (l.side === "sell") return l.dest ? `${good} to ${place(l.dest)}` : good;
  return l.origin ? `${good} from ${place(l.origin)}` : good;
}

/** What the reader wrote for the EU, when it was one country: a lane to "Germany (EU)" must not read as all the EU. */
let EU_AS = "";

function place(code: string): string {
  return code === "EU" && EU_AS ? `${EU_AS} (EU)` : country(code);
}

/** What it does to the lane, worded to the severity the reports give: a route reported closed is not "slower". */
function effectOf(s: Story): string {
  if (allGoods(s)) return "";
  if (s.match.channel === "route" && lead(s).disruption_type === "route_or_port_closure") return "shipments may be blocked or rerouted, and freight could cost more";
  return EFFECT[`${s.match.channel}/${s.match.sign}`] ?? "";
}

/** A measure reported as covering all goods reaches every lane with the countries involved; no one lane leads. */
function allGoods(s: Story): boolean {
  return s.match.goods === "all_goods" && s.match.channel !== "route" && s.match.channel !== "local_disruption";
}

/** Is an effect on the lane claimed? Not for what is over, nor for one unconfirmed report of something on a route:
 *  those are said to concern the lane, no more. */
function claims(s: Story): boolean {
  const t = status(s).tier;
  return !(t === "over" || (t === "single" && s.match.channel === "route"));
}

function affects(s: Story): string {
  if (allGoods(s) && status(s).tier !== "over") {
    const n = 1 + (s.also?.length ?? 0);
    return `${n} of your lanes: the measure is reported as covering all goods, not yours by name. What it changes is in the reports`;
  }
  // what is resolved, lifted or unclear says only what it concerns: the reports do not support an effect
  const effect = claims(s) ? effectOf(s) : "";
  return `${laneText(s.match.lane)}${effect ? `: ${effect}` : ""}${s.relevance === "indirect" ? " (indirect)" : ""}`;
}

/** What to check, in proportion to the evidence: the trader's checklist only for an update on the reader's own goods
 *  that more than one report carries; otherwise one line, to confirm scope first. */
function checks(s: Story): string[] {
  const t = status(s).tier;
  const policy = lead(s).category === "policy";
  if (t === "single") return [...(s.consider ?? []), ...(policy ? ["If it is a government measure, look for the issuing authority's own notice."] : [])];
  if (t === "over") return [];
  if (s.match.channel === "route") {
    return lead(s).disruption_type === "route_or_port_closure"
      ? ["Ask your forwarder whether bookings on this route are still accepted, and which route or port is used instead.",
        "Ask about war-risk and diversion surcharges on your open shipments, and who pays them under your terms."]
      : ["Ask your forwarder whether your sailings are being rerouted, and how many days that adds.",
        "Check your freight contract for surcharges on this route, and who pays them under your terms."];
  }
  if (!policy) {
    return ["Ask your supplier whether output or lead times have changed, and whether they have declared force majeure.",
      "Ask your forwarder how it affects your bookings and what the alternatives are."];
  }
  if (t === "loose") return [`Ask your broker whether the measure covers ${laneText(s.match.lane, false)} before you change any order: the reports do not name your goods.`];
  // rule-making advice does not fit a negotiation between governments
  return (s.consider ?? []).filter((c) => !(lead(s).instrument === "trade_agreement" && /comment periods/.test(c))).map(named);
}

type Tone = "act" | "soon" | "watch" | "info" | "done";
type Tier = "now" | "soon" | "early" | "single" | "loose" | "over";

/** The report that stands for the thread: the same title, summary and facts for every reader. */
function lead(s: Story) {
  return s.storyline.lead ?? s;
}

/** Does the thread rest on one report? A wire story reprinted by several sites is still one. */
function one(s: Story): boolean {
  return (s.storyline.distinct ?? s.storyline.reports) === 1;
}

/** Disruptions to production, which touch the goods they name and no others; a closed port touches every cargo. */
const PRODUCTION = new Set(["natural_disaster", "output_or_export_halt", "shortage", "accident_fire_outage"]);

/** The forecasts the card shows (PLAN_V2, step 1): only whether an official measure's duties are collected by a date
 *  (Q2), said as a fact about past measures at the same step, with a rate where enough of them stood there. The API
 *  also sends the other questions (an official document within 30 to 90 days; later or lower than announced); they
 *  are logged and settled, and not shown. */
function questionsOf(s: Story): ForecastQuestion[] {
  return q2s(s.storyline.questions);
}

/** The forecast a trader times orders by, for the closed row: the nearest date that has a rate. */
function topQuestion(s: Story): ForecastQuestion | null {
  return firstRated(s.storyline.questions);
}

/** For a thread that is only reported: how many past ones like it got an official document within 90 days. Counts,
 *  never a percentage. */
function historyOf(s: Story) {
  const h = s.storyline.history;
  return h && s.storyline.official && !s.storyline.official.links.length ? h : null;
}

function historyText(h: NonNullable<Story["storyline"]["history"]>): string {
  return `${h.k.toLocaleString()} of ${h.n.toLocaleString()} reports like this got an official document within ${h.window_days} days`;
}

/** A probability as the page writes it: a whole percentage, never 0 or 100. */
export const pct = chance;

/** For a measure on goods: say when the reader's goods are not the ones named. A closed strait or port affects
 *  whatever moves through it, so there is nothing to disclose there. */
function looseText(s: Story): string {
  if (s.match.channel === "route" || s.match.goods === "all_goods") return "";
  // for a disruption to production, the reader's sector being the one hit counts as named (a chemicals plant, for chemicals)
  const named = s.match.goods === "hs4" || s.match.goods === "words" || s.match.goods === "hs2" || s.match.goods === "sector";
  if (s.match.channel === "local_disruption" || s.match.channel === "commodity") {
    return PRODUCTION.has(lead(s).disruption_type ?? "") && !named ? "your goods are not named; the reports name other goods or none" : "";
  }
  return s.match.goods ? LOOSE[s.match.goods] ?? "" : "";
}

/** The official measure the thread is about, when the official record links one: its stage is where the thread
 *  stands (the storyline's `stage` is then already the official one). */
function officialOf(s: Story): OfficialLink | null {
  return s.storyline.official?.links?.[0] ?? null;
}

/** The report a card's "Check this report" opens on /verify: the one the card stands for, or else the one matched
 *  to the reader, whichever our pipeline read as about a US measure. None on a thread the official record does not
 *  cover (another government's measure, a disruption): the check would only repeat that reading. */
export function checkable(s: Story): string | null {
  if (s.storyline.official == null) return null;
  const us = (r: { category?: string; implementers?: string[] | null }) => r.category === "policy" && (r.implementers ?? []).includes("US");
  const L = lead(s);
  return us(L) ? L.id : us(s) ? s.id : null;
}

/** Where an official measure stood, in one line, from its own documents. */
function officialStanding(m: OfficialLink): string {
  if (m.status === "ended") return m.ended_at ? `Ended ${fmt(m.ended_at)}` : "Ended";
  if (m.stage === "in_force") return m.effective_at ? `In force since ${fmt(m.effective_at)}` : "In force";
  if (m.stage === "passed") return m.effective_at ? `Decided${m.passed_at ? ` ${fmt(m.passed_at)}` : ""}; starts ${fmt(m.effective_at)}` : `Decided${m.passed_at ? ` ${fmt(m.passed_at)}` : ""}`;
  return "Proposed";
}

/** Where an update stands, in the procedural words its readers use: is it law, or talk. It is a property of the
 *  thread, not of who reads it. Talks are never "adopted": an agreement is in talks until it is agreed. A thread
 *  linked to the official record stands where its measure's documents put it, however many reports there are. */
function status(s: Story): { word: string; tone: Tone; tier: Tier } {
  const L = lead(s);
  const st = s.storyline.stage ?? L.stage;
  const off = officialOf(s);
  if (off?.status === "ended") return { word: "Official: ended", tone: "info", tier: "over" };
  const base = ((): { word: string; tone: Tone; tier: Tier } => {
    if (L.category === "disruption") {
      // one report cannot establish that something is over, any more than that it is happening
      if (st === "resolved") return one(s) ? { word: "One report", tone: "info", tier: "single" } : { word: "Resolved", tone: "info", tier: "over" };
      if (st === "threatened") return { word: "Threatened", tone: "watch", tier: "early" };
      return { word: "Ongoing", tone: "act", tier: "now" };
    }
    if (L.instrument === "trade_agreement") {
      if (st === "in_force") return { word: "Agreement in force", tone: "done", tier: "now" };
      if (st === "passed") return { word: "Agreed, not yet in force", tone: "soon", tier: "soon" };
      return { word: "In talks", tone: "watch", tier: "early" };
    }
    const easing = (s.storyline.direction ?? L.direction) === "liberalising";
    if (off && easing) {
      // the record holds the measure, not the easing the reports tell of: say both, and claim no effect yet
      return { word: `Official: ${off.stage === "in_force" ? "in force" : off.stage === "passed" ? "decided" : "proposed"}; the reports tell of an easing`, tone: "watch", tier: "early" };
    }
    if (off) {   // the official record's own words and dates
      const next = off.next_date ? `; ${nextWord(off, off.instrument === "export_control", true)} ${fmt(off.next_date)}` : "";
      if (off.stage === "in_force") return { word: `Official: in force${next}`, tone: "act", tier: "now" };
      if (off.stage === "passed") {
        // a start still ahead is said as a start: "in force from" would read as in force already
        const ahead = off.effective_at != null && Date.parse(off.effective_at) > Date.parse(off.as_of);
        const when = !off.effective_at ? ", not yet in force" : ahead ? `; starts ${fmt(off.effective_at)}` : `; in force from ${fmt(off.effective_at)}`;
        return { word: `Official: decided${when}`, tone: "soon", tier: "soon" };
      }
      return { word: `Official: proposed${next}`, tone: "watch", tier: "early" };
    }
    // in force with a further change dated ahead: both are said, or the tag would contradict the reports
    const up = s.storyline.upcoming;
    if (easing) {   // a measure being eased or removed
      if (st === "in_force") return { word: "Eased or removed", tone: "done", tier: "now" };
      if (st === "passed") return { word: "Easing decided, not yet in force", tone: "soon", tier: "soon" };
      if (st === "proposal" || st === "rumor" || st === "threatened") return { word: "Easing proposed", tone: "watch", tier: "early" };
    }
    if (st === "in_force") return { word: up ? `In force; more from ${fmt(up.date)}` : "In force", tone: "act", tier: "now" };
    if (st === "passed") return { word: up ? `Adopted; starts ${fmt(up.date)}` : "Adopted, not yet in force", tone: "soon", tier: "soon" };
    if (st === "proposal") return { word: "Proposed", tone: "watch", tier: "early" };
    if (st === "rumor" || st === "threatened") return { word: "Rumoured", tone: "watch", tier: "early" };
    if (st === "suspended_or_lifted") return { word: "Reported suspended or lifted", tone: "info", tier: "over" };
    return { word: "Stage not stated", tone: "info", tier: "over" };
  })();
  if (base.tier === "over" || base.tier === "single") return base;
  // one report is not a fact yet: it is shown apart and quietly, whatever stage it claims (unless the official record
  // says where the measure stands)
  if (one(s) && !off) return { word: `One report says: ${base.word[0].toLowerCase()}${base.word.slice(1)}`, tone: "info", tier: "single" };
  // a US measure with no official document: the stage is what the reports claim, and is said to be theirs
  const said = s.storyline.official && !off ? { ...base, word: `Reports say: ${base.word[0].toLowerCase()}${base.word.slice(1)}` } : base;
  // goods like the reader's are not the ones named: it is shown, apart, as possibly related
  if (s.match.goods !== "all_goods" && looseText(s)) return { ...said, tier: "loose" };
  return said;
}

/** How far along the four steps (rumoured, proposed, adopted, in force) a measure is, when that can be said: not for
 *  talks, a disruption, one unconfirmed report, an easing, or a measure the record says has ended. */
function stageAt(s: Story): number | undefined {
  const L = lead(s);
  const sl = s.storyline;
  const off = officialOf(s);
  const stage = sl.stage ?? null;
  return stage != null && L.category === "policy" && L.instrument !== "trade_agreement" && (!one(s) || off) && off?.status !== "ended"
    && (sl.direction ?? L.direction) !== "liberalising" ? STEP[stage] : undefined;
}

/** The thread's title: built from its facts; without them, what happened in one sentence (not a raw headline). */
function title(s: Story): string {
  if (s.storyline.topic) return topicText(s.storyline.topic);
  const t = lead(s).summary || lead(s).title;
  const cut = t.split(/[,;:]| amid | as | while /)[0];
  return cut.length >= 30 && cut.length < t.length ? `${cut.trim()}…` : t;
}

/** The dates the reports give, as the reader plans by them: what is still to come against their next order, and
 *  since when what applies has applied. */
function effectiveText(s: Story, profile: Profile, none: string): string {
  const { upcoming, since } = s.storyline;
  const order = profile.order?.date;
  const parts = [];
  if (since) parts.push(`Since ${fmt(since.date)}`);
  if (upcoming) {
    const rel = order ? (upcoming.date <= order ? `, before your next order (${fmt(order)})` : `, after your next order (${fmt(order)})`) : "";
    parts.push(`${since ? "more from" : "From"} ${fmt(upcoming.date)}${rel}`);
  }
  return parts.length ? parts.join("; ") : none;
}

/** The reader's other goods and routes the same report touches the same way, by name. */
function alsoText(s: Story): string {
  const more = (s.also ?? []).map((m) => laneText(m.lane, false));
  return more.length ? `Also your ${joinNames(more)}.` : "";
}

/** What may happen next: for each official measure the thread is linked to and not yet in force, whether its duties
 *  are collected by two dates, said as a fact about past measures at its step. Nothing else is forecast on the card.
 *  Measures whose questions read the same (the Section 338 actions on one country, at one step) are said once. */
function QuestionsBlock({ s }: { s: Story }) {
  const by = new Map<string, ForecastQuestion[]>();
  for (const q of questionsOf(s)) by.set(q.measure_id ?? "", [...(by.get(q.measure_id ?? "") ?? []), q]);
  const asked = [...by.entries()].map(([id, qs]) => ({ key: id, label: qs[0].measure_title ? short(qs[0].measure_title, 80) : null, questions: qs }));
  return <NextQuestions asked={asked} same={(n) => `The same for each of the ${n} linked measures not yet in force.`} />;
}

/** Reports over the last two days as bars, newest on the right. The numbers beside it say the same in words. */
function Pulse({ series, step }: { series: number[]; step: number }) {
  const max = Math.max(...series, 1);
  const w = 5, gap = 2, h = 18;
  return (
    <svg className="pulse" width={series.length * (w + gap) - gap} height={h} role="img"
      aria-label={`Reports over the last two days, oldest first: ${series.join(", ")}`}>
      <title>{`Reports per ${step} hours over the last two days, newest on the right`}</title>
      {series.map((n, i) => {
        const bh = n ? Math.max(2, Math.round((n / max) * h)) : 1;
        return <rect key={i} x={i * (w + gap)} y={h - bh} width={w} height={bh} rx={Math.min(w, bh) / 2} className={i >= series.length / 2 ? "new" : ""} />;
      })}
    </svg>
  );
}

/** News wires and trade or shipping press: the sources this reader already trusts. Everything else is counted too,
 *  but a blog and a wire are not the same witness. */
const PRESS = ["reuters.com", "apnews.com", "bloomberg.com", "afp.com", "ft.com", "wsj.com", "nikkei.com", "xinhuanet.com",
  "news.cn", "gcaptain.com", "hellenicshippingnews.com", "splash247.com", "lloydslist.com", "joc.com", "freightwaves.com",
  "maritime-executive.com", "tradewindsnews.com", "seatrade-maritime.com", "theloadstar.com", "container-news.com",
  "porttechnology.org", "marinelink.com", "maritimeprofessional.com", "safety4sea.com", "argusmedia.com", "spglobal.com", "investinglive.com", "cnbc.com", "scmp.com", "economist.com",
  "business-standard.com", "thehindubusinessline.com", "economictimes.indiatimes.com", "livemint.com", "handelsblatt.com",
  "lesechos.fr", "caixinglobal.com", "businesstimes.com.sg", "theedgemalaysia.com", "bnnbloomberg.ca", "politico.com", "politico.eu"];

function isPress(source: string): boolean {
  return PRESS.some((d) => source === d || source.endsWith(`.${d}`));
}

function reported(s: Story): string {
  const sl = s.storyline;
  const sources = sl.sources_n ?? sl.sources.length;
  if (one(s) && sl.reports > 1) return `1 report (${sl.reports} copies)`;
  return `${sl.reports.toLocaleString()} ${plural(sl.reports, "report")} from ${sources.toLocaleString()} ${plural(sources, "source")}`;
}

/** The same on a closed row, under the label "Reports" (so the word is not said again): a thread that rests on one
 *  report names who printed it. */
function reportedBy(s: Story): string {
  const sl = s.storyline;
  const sources = sl.sources_n ?? sl.sources.length;
  if (one(s)) return sl.reports > 1 ? `1 (${sl.reports} copies)` : `1, from ${lead(s).source}`;
  return `${sl.reports.toLocaleString()} from ${sources.toLocaleString()} ${plural(sources, "source")}`;
}

/** The summary under a row's title, when it says more than the title: a thread with no topic is titled by its own
 *  summary, and saying it twice makes a row longer, not clearer. */
function deckOf(s: Story): string {
  const sum = lead(s).summary ?? "";
  const norm = (t: string) => t.toLowerCase().replace(/[^a-z0-9 ]/g, "").replace(/\s+/g, " ").trim();
  const t = norm(title(s)), d = norm(sum);
  return !d || (d.startsWith(t) && t.length >= d.length * 0.85) ? "" : sum;
}

/** How far a tall side panel's end stays above the window's foot: clear of the dock (its height and its 20px offset)
 *  by 12px, so the panel's last lines and buttons are never under it. */
const DOCK_CLEAR = 84;

/** Keeps a side panel in view without a scroll bar of its own. One that fits the window stays at its top. A taller
 *  one moves with the page, both ways, between showing its start and showing its end, above the dock: scrolling down
 *  reads on through it, scrolling up comes back. `toStart` shows it from its start again (a new update was picked). */
function useStickyFit<T extends HTMLElement>(): { ref: React.RefObject<T | null>; toStart: () => void } {
  const ref = useRef<T | null>(null);
  const at = useRef({ top: 16, y: 0 });
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    // the page may be scaled up on a wide screen: work in the panel's own units
    const scale = () => (el.offsetHeight ? el.getBoundingClientRect().height / el.offsetHeight : 1) || 1;
    const place = () => {
      const k = scale();
      const y = window.scrollY / k;
      const low = Math.min(16, window.innerHeight / k - el.offsetHeight - DOCK_CLEAR);
      at.current.top = Math.max(low, Math.min(16, at.current.top - (y - at.current.y)));
      at.current.y = y;
      el.style.top = `${at.current.top}px`;
    };
    const ro = new ResizeObserver(place);
    ro.observe(el);
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, { passive: true });
    at.current.y = window.scrollY / scale();
    place();
    return () => { ro.disconnect(); window.removeEventListener("resize", place); window.removeEventListener("scroll", place); };
  });
  const toStart = () => {
    at.current.top = 16;
    if (ref.current) ref.current.style.top = "16px";
  };
  return { ref, toStart };
}

/** A row opened as the page opens (a link to one measure, on a phone) comes in with the page, as before step 3 of the
 *  redesign (styles.css, motion): marked until what it holds has come in, so the reader's own opening of it later is
 *  as any row's. */
function arrive(d: HTMLElement): void {
  const content = d.querySelector(":scope > .upd-detail");
  if (!content) return;
  d.dataset.arriving = "";
  const done = (e: Event) => {
    if (e.target !== content) return;      // a tally's dots inside it end their own way
    delete d.dataset.arriving;
    content.removeEventListener("animationend", done);
    content.removeEventListener("animationcancel", done);
  };
  content.addEventListener("animationend", done);
  content.addEventListener("animationcancel", done);
}

/** Is the window wide enough for the list and the picked update side by side? */
function useWide(query: string): boolean {
  const can = typeof window !== "undefined" && typeof window.matchMedia === "function";
  const [on, setOn] = useState(() => can && window.matchMedia(query).matches);
  useEffect(() => {
    if (!can) return;
    const mq = window.matchMedia(query);
    const f = () => setOn(mq.matches);
    f();
    mq.addEventListener("change", f);
    return () => mq.removeEventListener("change", f);
  }, [can, query]);
  return on;
}

/** May the model's sentence be shown as it is? Only where the report names the reader's goods, or the update is a
 *  place on their route. Elsewhere the model has been seen to write "directly affects your …" about goods the report
 *  never names, so a sentence built from the match is shown instead. */
function modelSentenceOk(s: Story): boolean {
  const t = status(s).tier;
  if (t === "over" || t === "single" || lead(s).category !== "policy") return false;
  return s.match.goods === "hs4" || s.match.goods === "words";
}

/** A disruption on the route against the reader's next shipment: what is at sea is exposed now; an order weeks away
 *  is a decision still to be made, and the thing to do is ask again before booking. Dated from the data's "now". */
function orderText(s: Story, profile: Profile): string {
  const order = profile.order?.date;
  const now = s.storyline.as_of ?? s.storyline.last_seen;
  if (!order || s.match.channel !== "route" || status(s).tier !== "now") return "";
  const days = Math.round((Date.parse(order) - Date.parse(now.replace(" ", "T"))) / 86400e3);
  if (Number.isNaN(days) || days < 0) return "";
  const away = days < 14 ? `${days} ${plural(days, "day")}` : `${Math.round(days / 7)} weeks`;
  return days < 14
    ? `Your next shipment (${fmt(order)}) is ${away} away: ask your forwarder now which route it will take.`
    : `Your next shipment (${fmt(order)}) is ${away} away, and this can change by then: ask again before you book. Goods already at sea on this route are the ones exposed now.`;
}

function whyText(s: Story): string {
  if (s.why && modelSentenceOk(s)) return s.why;
  const effect = effectOf(s);
  const lane = laneText(s.match.lane, false);
  const t = status(s).tier;
  const onRoute = s.match.channel === "route";
  if (t === "over") {
    return onRoute ? `It was reported on the sea route of your ${lane}, and is reported as over. Nothing in the reports says sailings are affected now.`
      : `The reports concern a measure or an event that touches ${lane}. Whether anything changes for you is not clear from them.`;
  }
  if (t === "single" && onRoute) return `One report places it on the sea route of your ${lane}. It is not confirmed, and the report does not say sailings are affected.`;
  if (allGoods(s)) return "The measure is reported as covering all goods, so it reaches your lanes with the countries involved. Whether it is a duty, a ban, a rebate or a payment rule is in the reports: read them before you act.";
  if (onRoute) return `It is on the sea route of your ${lane}${effect ? `: ${effect}` : ""}.`;
  if (s.match.channel === "local_disruption") return `It is at one end of the route of your ${lane}${effect ? `: ${effect}` : ""}.`;
  const loose = looseText(s);
  if (!loose) return `It concerns your ${lane}${effect ? `: ${effect}` : ""}. Check the goods and the dates in the reports.`;
  return `${loose[0].toUpperCase()}${loose.slice(1)}. If it does cover ${lane}${effect ? `: ${effect}` : ", it would affect you"}. Check the goods in the reports.`;
}

const CAVEAT = "Read from news reports, not from an official notice. Whether goods already in transit are covered is not read from them: check the reports and ask your broker.";
const CAVEAT_ROUTE = "Read from news reports, not from a carrier or an authority. Check your forwarder's advisories for your own sailings.";
/** The same behind the mark of a card's facts, with what the card no longer says on each line. */
const FACTS_INFO = "Read from news reports, not from an official notice: the countries and the goods are as the reports word them, not the legal scope. Whether goods already in transit are covered is not read from them: check the reports and ask your broker.";


/** The official record on a thread about a US measure, in a line of the copied text: the measure and its newest
 *  document, or that there is none, with how often reports like it got one. */
function officialText(s: Story): string {
  const o = s.storyline.official;
  if (!o) return "";
  const m = o.links[0];
  if (!m) {
    const h = historyOf(s);
    return `Official record: no official document yet.${h ? ` ${historyText(h)}.` : ""}`;
  }
  const d = m.documents[0];
  const dates = m.status === "active" ? datesText(m, m.instrument === "export_control") : [];
  return `Official record: ${officialStanding(m)}. ${m.title}${d ? ` (${fmt(d.date)}, ${d.source_label}${d.url ? `: ${d.url}` : ""})` : ""}`
    + `${dates.length ? `. ${dates.map((x) => x[0].toUpperCase() + x.slice(1)).join(". ")}` : ""}${m.landed?.text ? `. ${m.landed.text.replace(/\.$/, "")}` : ""}`;
}

/** Q2 in a line: the nearest window with a rate, or else the sentence of the nearest. */
function nextStep(s: Story): string {
  const q = topQuestion(s) ?? questionsOf(s)[0];
  return q ? q2Text(q) : "";
}

/** The reports of a thread, newest first, the one that stands for it included. */
function reportsOf(s: Story) {
  const L = lead(s);
  const all = [{ id: L.id, title: L.title, source: L.source, url: L.url, crawl_time: L.crawl_time as string | undefined }, ...s.similar]
    .sort((a, b) => String(b.crawl_time ?? "").localeCompare(String(a.crawl_time ?? "")));
  // the report that was matched to the reader is always there to open
  return all.some((r) => r.id === s.id) ? all : [...all, { id: s.id, title: s.title, source: s.source, url: s.url, crawl_time: s.crawl_time }];
}

/** The reports to name when only a few fit: wires and trade or shipping press first, each group newest first. A
 *  thread's newest report is often a reprint or a side story; the one a reader would cite is the trade press's. */
function citable(s: Story, n: number) {
  const all = reportsOf(s);
  return [...all.filter((r) => isPress(r.source)), ...all.filter((r) => !isPress(r.source))].slice(0, n);
}

/** One update as plain text, for an email to a broker or the weekly update: where this reader's work happens. */
function asText(s: Story, profile: Profile): string {
  const st = status(s);
  const L = lead(s);
  const reports = reportsOf(s);
  const loose = looseText(s);
  const more = s.storyline.reports - Math.min(reports.length, 3);
  return [
    `[${st.word}${one(s) ? ` · UNCONFIRMED, single report (${L.source})` : ""}] ${title(s)}`,
    officialText(s),
    L.summary,
    `${claims(s) ? "Affects" : "Concerns"}: ${affects(s)}${loose ? ` (${loose})` : ""}`,
    alsoText(s).replace("Also your", "Also:"),
    L.category === "policy" && L.instrument !== "trade_agreement" ? `Effective: ${effectiveText(s, profile, "not stated in the reports")}` : "",
    nextStep(s) ? `Next step: ${nextStep(s)}` : "",
    `Reported: ${reported(s)}; first ${stamp(s.storyline.first_seen)}, latest ${stamp(s.storyline.last_seen)}`,
    `Why it matters: ${[whyText(s), orderText(s, profile)].filter(Boolean).join(" ")}`,
    ...(checks(s).length ? ["To check:", ...checks(s).map((c, i) => `${i + 1}. ${named(c)}`)] : []),
    `Reports, trade and business press first${more > 0 ? ` (${more.toLocaleString()} more not listed here)` : ""}:`,
    ...citable(s, 3).map((r) => `- ${r.crawl_time ? `${stamp(r.crawl_time)} · ` : ""}${r.source} · ${r.title}\n  ${r.url}`),
    L.category === "policy" ? CAVEAT : CAVEAT_ROUTE,
    s.storyline.as_of ? `Data as of ${stamp(s.storyline.as_of)}.` : "",
  ].filter(Boolean).join("\n");
}

/** The reader's trade in one line, as the page and the copied text say it. */
function tradeLine(profile: Profile): string {
  const m = profile.matching;
  const names = (cs: string[]) => joinNames([...new Set(cs)].map(country));
  if (!m) return profile.products.map((x) => goodName(x.label)).join(", ");
  const abroad = m.sells.filter((x) => x.to.some((c) => c !== m.home));
  return [
    m.buys.length ? `buys ${joinNames(m.buys.map((b) => goodName(b.label)))}${m.buys.some((b) => b.from.length) ? ` from ${names(m.buys.flatMap((b) => b.from))}` : ""}` : "",
    abroad.length ? `sells ${joinNames(abroad.map((x) => goodName(x.label)))} to ${names(abroad.flatMap((x) => x.to.filter((c) => c !== m.home)))}` : "",
  ].filter(Boolean).join("; ");
}

/** One line per update, in the page's order: what a broker pastes into a client email. */
function shortText(data: Stories, items: Story[], profile: Profile, measures: UserMeasure[] = []): string {
  const asOf = data.as_of ? stamp(data.as_of) : "";
  return [
    ...(measures.length ? [`Official US measures on the goods of a business that ${tradeLine(profile)}:`, ...measures.map((m) => measureText(m, goodName)), ""] : []),
    `Trade news for a business that ${tradeLine(profile)}${asOf ? ` (data as of ${asOf})` : ""}:`,
    ...TIERS.flatMap(({ tier }) => items.filter((s) => status(s).tier === tier).map((s) => {
      const eff = lead(s).category === "policy" && lead(s).instrument !== "trade_agreement" ? effectiveText(s, profile, "") : "";
      const more = s.also?.length ?? 0;
      const tags = [status(s).word, status(s).tier === "early" ? "NOT LAW" : "", one(s) ? `UNCONFIRMED, single report (${lead(s).source})` : "", looseText(s) ? "your goods not named" : ""].filter(Boolean).join(" · ");
      return `- [${tags}] ${title(s)}. ${claims(s) ? "Affects" : "Concerns"}: ${affects(s)}${more && !allGoods(s) ? `, and ${more} more of your lanes` : ""}.${eff ? ` ${eff}.` : ""} (${reported(s)}, latest ${fmt(s.storyline.last_seen.replace(" ", "T"))})`;
    })),
    `From news reports, not official notices${data.source === "seed" ? "; a saved sample, not live" : ""}. Confirm before acting.`,
  ].join("\n");
}

/** The whole page as text, in the page's order: what was checked, for whom, as of when, then each update. */
function briefText(data: Stories, items: Story[], profile: Profile, lanes: ReturnType<typeof lanesOf>["rows"], measures: UserMeasure[] = []): string {
  const asOf = data.as_of ? stamp(data.as_of) : "";
  return [
    `Trade Risk: ${measures.length ? "official measures and trade news that affect" : "trade news that affects"} a business that ${tradeLine(profile)}`,
    `${checked(data)}${asOf ? `; data as of ${asOf}` : ""}${data.source === "seed" ? " (a saved sample, not live)" : ""}`,
    profile.order?.date ? `Next order or shipment: ${fmt(profile.order.date)}` : "",
    "",
    ...(measures.length ? ["== Official US measures on your goods (from the official record, whether or not any news is about them) ==", ...measures.map((m) => measureText(m, goodName)), ""] : []),
    ...TIERS.flatMap(({ tier, title: t, note }) => {
      const xs = items.filter((s) => status(s).tier === tier);
      return xs.length ? [`== ${t} (${note}) ==`, ...xs.map((s) => `${asText(s, profile).replace(/\nData as of [^\n]+$/, "")}\n`)] : [];
    }),
    lanes.length ? ["Your lanes:", ...lanes.map((l) => `- ${l.text}: ${l.hits.length ? l.hits.map((x) => `[${x.word}] ${x.title}${x.hidden ? " (hidden by you)" : ""}`).join("; ") : laneNone(l.aside, false).toLowerCase()}`), ""].join("\n") : "",
    `${data.candidates ?? data.checked} groups of reports touch these lanes; ${data.checked} were read, ${data.items.length} are on the page${data.set_aside != null ? `, ${data.set_aside} were set aside as not relevant` : ""}${data.failed ? `, ${data.failed} COULD NOT BE READ (this list is incomplete)` : ""}.\n`,
    data.items.length > items.length ? `${data.items.length - items.length} more on the page, hidden by the reader as not relevant, left out here.\n` : "",
    "Compiled from news reports by Trade Risk. Check the linked reports and official notices before acting.",
  ].join("\n");
}

/** `note` is the group's account of itself in the copied text; `deck` the few words the page keeps beside the name,
 *  where the name does not already say it. `weak`: the evidence is thin (goods not named, one report, over), so a
 *  long group is closed until asked for. */
const TIERS: { tier: Tier; title: string; short: string; note: string; deck?: string; weak?: boolean }[] = [
  { tier: "now", title: "In effect or under way", short: "In effect or under way", note: "In force, or a disruption that is happening" },
  { tier: "soon", title: "Adopted, not yet in force", short: "Adopted, not yet in force", note: "Decided; watch the effective date" },
  { tier: "early", title: "Proposed or in talks", short: "Proposed or in talks", note: "Not law: rumoured, proposed, threatened or being negotiated", deck: "Not law yet" },
  { tier: "loose", title: "Possibly related: your goods are not named", short: "Possibly related", note: "The reports name other goods, or only a broad sector", weak: true },
  { tier: "single", title: "Reported once, not confirmed", short: "Reported once", note: "A single report each: wait for a second source before acting", deck: "Wait for a second source before acting", weak: true },
  { tier: "over", title: "Resolved, lifted or unclear", short: "Resolved or unclear", note: "For information", deck: "For information", weak: true },
];
const FOLD_OVER = 3;      // a group of thin evidence with more rows than this is closed until asked for

/** Is a group closed until asked for? */
function folds(tier: Tier, n: number): boolean {
  return !!TIERS.find((t) => t.tier === tier)?.weak && n > FOLD_OVER;
}

/** The page in one line of counts: how many updates stand where, strongest first. Each count jumps to its group
 *  (`onGo` opens it first, when it is closed), and the colours are the ones the rows and the map use. A standing with
 *  no update has no pill. */
function TierStrip({ counts, onGo }: { counts: Record<Tier, number>; onGo?: (tier: Tier) => void }) {
  return (
    <nav className="tiers" aria-label="Updates by standing">
      {TIERS.filter(({ tier }) => counts[tier] > 0).map(({ tier, short }) => (
        <a key={tier} className={`tier ${tier}`} href={`#tier-${tier}`}
          onClick={(e) => { e.preventDefault(); onGo?.(tier); setTimeout(() => bringIntoView(document.getElementById(`tier-${tier}`))); }}>
          <span className="n"><Count n={counts[tier]} /></span>{" "}<span className="t">{short}</span>
        </a>
      ))}
    </nav>
  );
}

const VERDICTS: { v: StoryVerdict; label: string }[] = [
  { v: "useful", label: "Useful" },
  { v: "not_relevant", label: "Not relevant" },
  { v: "already_knew", label: "Already knew" },
];

/** A part of the detail. Beside the list it is closed until asked for, so the panel fits the window: what to do
 *  and the facts stay open, the list of reports is one press away. */
function Fold({ brief, open, title, info, label, children }: {
  brief?: boolean; open?: boolean; title: React.ReactNode; info?: React.ReactNode; label?: string; children: React.ReactNode;
}) {
  if (!brief) return <section><Head info={info} label={label}>{title}</Head>{children}</section>;
  return (
    <details className="fold" open={open}>
      <summary>{info ? <span className="h4i"><h4>{title}</h4><Info label={label}>{info}</Info></span> : <h4>{title}</h4>}</summary>
      {children}
    </details>
  );
}

const REPORTED: Record<string, string> = {
  rumor: "it is rumoured", threatened: "it is threatened", proposal: "it is proposed", passed: "it is adopted",
  in_force: "it is in force", suspended_or_lifted: "it is suspended or lifted",
};
/** The same for an agreement between governments, in the words of its status: in talks until it is agreed. */
const REPORTED_TALKS: Record<string, string> = { passed: "it is agreed, not yet in force", in_force: "the agreement is in force" };

/** The official US measures the thread is about, each as its own documents put it, or the plain fact that none is
 *  linked yet. Shown only for a thread about a US measure, and only where an official record is served. */
function OfficialBlock({ s }: { s: Story }) {
  const o = s.storyline.official;
  if (!o) return null;
  const rep = s.storyline.reported_stage;
  const said = !rep ? "" : lead(s).instrument === "trade_agreement" ? REPORTED_TALKS[rep] ?? "it is in talks" : REPORTED[rep] ?? "";
  const h = historyOf(s);
  if (!o.links.length) {
    return (
      <section className="official none">
        <Head label="Where we looked" info="Nothing from the Federal Register, the White House, USTR, CBP or the USITC is linked to these reports.">Official record</Head>
        <div className="tile">
          <p>No official document yet{said ? `: the reports say ${said}` : ""}.</p>
          {h && (
            <div className="history">
              <Tally k={h.k} n={h.n} />
              <p><span className="semibold">{historyText(h)}.</span><Info label="How this is counted">Counted on {h.similar}.</Info></p>
            </div>
          )}
        </div>
      </section>
    );
  }
  const measure = (m: OfficialLink) => {
    const active = m.status === "active";
    const due = active ? dueText(m) : null;
    const gone = active ? passedText(m) : null;
    return (
      <div key={m.measure_id} className="official-measure">
        <div className="chips">
          <span className="chip inset">{m.instrument_label}</span>
          <span className={`status ${m.status !== "active" ? "info" : m.stage === "in_force" ? "act" : m.stage === "passed" ? "soon" : "watch"}`}><i aria-hidden />{officialStanding(m)}</span>
          {m.next_date && active && <span className="chip dashed">Next: {nextWord(m, m.instrument === "export_control", true)} {fmt(m.next_date)}</span>}
        </div>
        <Link to={exploreLink(m.title)} title={m.title}>{short(m.title, 140)}</Link>
        {(due || gone) && <p className="small muted">{[due ? `Notice awaited: ${due}` : "", gone ? `Date passed: ${gone}` : ""].filter(Boolean).join(". ")}.</p>}
        <LandedLine landed={m.landed} />
        <ul className="reports">
          {m.documents.slice(0, 3).map((d) => (
            <li key={`${d.date}${d.title}`}>
              <span className="when">{fmt(d.date)}</span>
              <span>{d.url ? <a href={d.url} target="_blank" rel="noreferrer" title={d.title}>{short(d.title)}</a> : short(d.title)} <span className="muted">· {d.source_label}</span></span>
            </li>
          ))}
        </ul>
        {m.n_documents > 3 && <span className="small muted">{m.n_documents - 3} older {plural(m.n_documents - 3, "document")} on its timeline</span>}
        <ModelValues read={m.read} />
      </div>
    );
  };
  // the measure the card's status is read from stays open; the others the reports point to are one press away, so
  // the block can lead the card without pushing the rest off the screen
  const [first, ...rest] = o.links;
  return (
    <section className="official">
      <Head label="How reports are linked to the record"
        info="Linked by rules, on what the reports themselves name: the measure, its legal basis, goods, a rate or a date. Check the documents before you act.">
        Official record
      </Head>
      {measure(first)}
      {rest.length > 0 && (
        <details className="fold">
          <summary><h4>{rest.length} more official {plural(rest.length, "measure")} linked to these reports</h4></summary>
          {rest.map(measure)}
        </details>
      )}
      {o.more > 0 && <p className="small muted">These reports also point to {o.more} more official {plural(o.more, "measure")}.</p>}
    </section>
  );
}

function Detail({ s, profile, onHide, onAnswer, brief }: { s: Story; profile: Profile; onHide: () => void; onAnswer: () => void; brief?: boolean }) {
  const sl = s.storyline;
  const L = lead(s);
  const [sent, setSentState] = useState<StoryVerdict | null>(() => readVerdicts()[sl.id] ?? null);
  const [copied, setCopied] = useState(false);
  const setSent = (v: StoryVerdict | null) => {
    setSentState(v);
    const all = readVerdicts();
    if (v) all[sl.id] = v; else delete all[sl.id];
    localStorage.setItem(VERDICT_KEY + scope(), JSON.stringify(all));
    onAnswer();
  };
  const send = (v: StoryVerdict) => {
    setSent(v);
    api.storyFeedback(profile, s, v).catch(() => setSent(null));
    if (v === "not_relevant") onHide();
  };
  const copy = () => {
    navigator.clipboard?.writeText(asText(s, profile)).then(() => { setCopied(true); setTimeout(() => setCopied(false), 2500); }, () => setCopied(false));
  };
  const policy = L.category === "policy";
  const talks = L.instrument === "trade_agreement";
  const off = officialOf(s);
  const at = stageAt(s);
  const reports = reportsOf(s);
  const by = (L.implementers ?? []).filter((c) => c !== "ALL").map(country);
  const on = (L.affected ?? []).filter((c) => c !== "ALL" && !(L.implementers ?? []).includes(c)).map(country);
  const a = sl.activity;
  const dated = [sl.since, sl.upcoming].filter(Boolean) as { date: string; reports: number }[];
  const also = alsoText(s);
  const route = s.match.channel === "route" || s.match.channel === "local_disruption";
  const press = reports.filter((r) => isPress(r.source)).length;
  const todo = checks(s);
  const check = checkable(s);
  const [all, setAll] = useState(false);
  // beside the list there is room for a few: the ones a reader would cite, then the rest on request
  const few = brief ? 3 : 8;
  const listed = all ? reports : brief ? citable(s, few) : reports.slice(0, few);
  return (
    <div className="upd-detail">
      <OfficialBlock s={s} />

      <section className="why">
        <Head label="How this was matched to your trade" info={<>
          Matched to your {laneText(s.match.lane, false)}
          {!route && s.match.goods && MATCHED[s.match.goods] ? ` on ${MATCHED[s.match.goods]}, in the report “${s.title}” (${s.source})` : ""}
          {s.relevance === "indirect" ? ". An indirect effect: it does not act on your goods themselves." : "."}
          {modelSentenceOk(s) && s.why ? " The sentence here is written by a model from that report." : ""}
          {s.id !== L.id ? " The title and summary describe the whole group of reports; the one matched to you may say something narrower." : ""}
        </>}>Why you are shown this</Head>
        <p>{[whyText(s), also, orderText(s, profile)].filter(Boolean).join(" ")}</p>
      </section>

      <Fold brief={brief} open title="Key facts, as reported" label="Where these facts come from" info={policy ? FACTS_INFO : CAVEAT_ROUTE}>
        <dl className="kv">
          {policy ? (
            <>
              <dt>Measure</dt><dd>{INSTRUMENT[L.instrument ?? ""] ?? "Trade measure"}</dd>
              {talks
                ? <><dt>Parties</dt><dd>{joinNames([...new Set([...by, ...on])])}</dd></>
                : <>
                    {by.length > 0 && <><dt>Applied by</dt><dd>{joinNames(by)}</dd></>}
                    {on.length > 0 && <><dt>Applies to</dt><dd>{joinNames(on)}</dd></>}
                  </>}
              <dt>Goods mentioned</dt>
              <dd>
                {L.products ? `${L.products}${L.hs_codes?.length ? ` (HS ${L.hs_codes.slice(0, 6).join(", ")})` : ""}`
                  : s.products ? `${s.products} (in ${s.source})`
                  : s.hs_codes?.length ? `HS ${s.hs_codes.slice(0, 6).join(", ")} (read from the matched report, ${s.source})`
                  : "Not listed separately: see the summary and the reports"}
              </dd>
              {!talks && dated.length > 0 && (
                <>
                  <dt>Dates stated</dt>
                  <dd>{dated.map((d) => `${fmt(d.date)}, in ${d.reports} of ${sl.reports} ${plural(sl.reports, "report")}`).join("; ")}</dd>
                </>
              )}
            </>
          ) : (
            <>
              <dt>Event</dt><dd>{DISRUPTION[L.disruption_type ?? ""] ?? "Disruption"}</dd>
              {L.place && <><dt>Where</dt><dd>{L.place}</dd></>}
            </>
          )}
          <dt>In our reports</dt><dd>since at least {stamp(sl.first_seen)}; latest {stamp(sl.last_seen)}</dd>
          {one(s) && sl.reports > 1 && <><dt>Evidence</dt><dd>One report, reprinted by {sl.reports} sites</dd></>}
          {!one(s) && (
            <>
              <dt>Kind of source</dt>
              <dd>{press ? `${press} of the ${reports.length} newest ${press === 1 ? "is" : "are"} wire, business or trade press` : `None of the ${reports.length} newest is wire, business or trade press`}</dd>
            </>
          )}
          {a && a.last24h + a.prev24h >= 4 && (
            <>
              <dt>Pace</dt>
              <dd>{a.last24h} reports in the latest 24 hours, {a.prev24h} in the 24 before</dd>
            </>
          )}
        </dl>
      </Fold>

      {at != null && (
        <section role="group" aria-label="Where it stands">
          <h4>Where it stands <span className="h4-src">· {off ? "from the official record" : "as the reports say"}</span></h4>
          <ol className="steps" aria-label={`${LADDER[at][1]}: step ${at + 1} of 4`}>
            {LADDER.map(([k, label], i) => (
              <li key={k} className={`s${i} ${i === at ? "now" : i < at ? "done" : ""}`} aria-current={i === at ? "step" : undefined}>{label}</li>
            ))}
          </ol>
        </section>
      )}

      <QuestionsBlock s={s} />

      {todo.length > 0 && (
        <section className="todo">
          <h4>What to check</h4>
          <ol className="checks">{todo.map((c) => <li key={c}>{named(c)}</li>)}</ol>
        </section>
      )}

      {s.event ? <><EventArticles s={s} brief={brief} /><EventStoryline s={s} brief={brief} /></> : <Fold brief={brief} title={<>{brief && !all ? "Reports, trade and business press first" : "Reports, newest first"}{sl.reports > listed.length ? ` (${listed.length} of ${sl.reports.toLocaleString()})` : ""}</>}>
        <ul className="reports">
          {listed.map((r) => (
            <li key={r.id}>
              <span className="when">{r.crawl_time ? stamp(r.crawl_time) : ""}</span>
              <span><a href={r.url} target="_blank" rel="noreferrer">{r.title}</a> <span className="muted">· {r.source}{isPress(r.source) ? " · wire, business or trade press" : ""}</span></span>
            </li>
          ))}
        </ul>
        {reports.length > few && (
          <button type="button" className="linkish small" style={{ marginTop: 8 }} onClick={() => setAll(!all)}>
            {all ? "Show fewer" : `Show ${reports.length === sl.reports ? `all ${reports.length}` : `the ${reports.length} newest of ${sl.reports.toLocaleString()} (we keep links to the newest only)`}`}
          </button>
        )}
      </Fold>}

      <div className="upd-foot">
        <button type="button" className="btn-outline sm" onClick={copy}>{copied ? <span className="swap">Copied</span> : "Copy as text"}</button>
        {check && (
          <Link className="btn-outline sm" to={`/verify?report=${encodeURIComponent(check)}`}
            title="Look for the official document behind the report this card stands for">Check this report</Link>
        )}
        <span className="sp" />
        <span role="group" aria-label="Was this useful?" className="chips">
          {sent ? (
            <>
              <span className="muted">You marked this “{VERDICTS.find((x) => x.v === sent)?.label.toLowerCase()}”. Sent without your name, to improve the matching.</span>
              <button type="button" className="linkish" onClick={() => setSent(null)}>Change</button>
            </>
          ) : (
            <>
              <span className="muted">Was this useful?</span>
              {VERDICTS.map(({ v, label }) => (
                <button key={v} type="button" className="chip btn" onClick={() => send(v)}>{label}</button>
              ))}
            </>
          )}
        </span>
      </div>
    </div>
  );
}

/** What a card leads with: where the official record puts the measure ("Official: ..." under the record's seal), or
 *  that it holds no document yet, before the stage the reports claim. A thread the record does not cover (another
 *  government's measure, a disruption) has its status alone. A row under "Unconfirmed news" leaves the chip to the
 *  group's own name (`chip` false). */
function Standing({ s, chip = true }: { s: Story; chip?: boolean }) {
  const st = status(s);
  const o = s.storyline.official;
  return (
    <>
      {chip && o && !o.links.length && <span className="chip dashed">No official document yet</span>}
      <span className={`status ${st.tone}`}>{officialOf(s) ? <Seal /> : <i aria-hidden />}{st.word}</span>
    </>
  );
}

/** A closed row answers four things and no more: where it stands, what it is, whether it reaches the reader, and
 *  when. What is said by the group it sits in (one report; no official document; goods not named), by its own title,
 *  or by nothing at all ("not stated") is left out; how it was matched is in the detail. Under who reports it, the
 *  pace of the last two days as a small graph.
 *  `stated`: on unconfirmed news, a report states a duty rate (one of the two things that list it first). */
function Row({ s, profile, newest, onHide, onPick, picked, stated }: {
  s: Story; profile: Profile; newest: string | null; onHide: () => void; onPick?: () => void; picked?: boolean; stated?: boolean;
}) {
  const sl = s.storyline;
  const L = lead(s);
  // it got a report in the newest batch
  const fresh = newest != null && Date.parse(sl.last_seen.replace(" ", "T")) >= Date.parse(newest);
  const st = status(s);
  const rail = stageAt(s);
  const hq = topQuestion(s);
  const doc = officialOf(s)?.documents[0];
  const a = sl.activity;
  const loose = looseText(s);
  const also = (s.also ?? []).map((m) => laneText(m.lane, false));
  const deck = deckOf(s);
  const eff = L.category === "policy" && L.instrument !== "trade_agreement" ? effectiveText(s, profile, "") : "";
  const [, bump] = useState(0);
  const v = readVerdicts()[sl.id];
  const marked = v === "useful" || v === "already_knew" ? v : null;
  return (
    <details className={`upd tone-${st.tone} tier-${st.tier}${onPick ? " pick" : ""}${onPick && picked ? " sel" : ""}`} open={onPick ? false : undefined}>
      <summary onClick={onPick ? (e) => { e.preventDefault(); onPick(); } : undefined} aria-current={onPick && picked ? "true" : undefined}>
        <div className="upd-main">
          <div className="upd-meta">
            <Standing s={s} chip={false} />
            {rail != null && <StageRail at={rail} />}
            <span className="kind"><KindIcon kind={L.category === "policy" ? "policy" : "disruption"} />{L.category === "policy" ? "Trade policy" : "Disruption"}</span>
            {stated && <span className="chip outline">A report states a duty rate</span>}
            {fresh && <span className="chip flag">New report {utcTime(newest)}</span>}
            {marked && <span className="muted">You marked this {marked === "useful" ? "useful" : "already known"}</span>}
          </div>
          <h3 className="upd-title">{title(s)}</h3>
          {doc && (
            <p className="upd-official" title={doc.title}>
              <span className="lbl">Official document</span>{fmt(doc.date)} <span className="muted">· {doc.source_label} ·</span> {doc.title}
            </p>
          )}
          <p className={`upd-you${claims(s) ? "" : " quiet"}`}>
            <Hit /><span className="lbl">{claims(s) ? "Affects" : "Concerns"}</span>{affects(s)}
            {also.length > 0 && !allGoods(s) && <span className="upd-loose"> · also your {also.length > 2 ? `${also.slice(0, 2).join(", ")} and ${also.length - 2} more of your routes` : joinNames(also)}</span>}
            {loose && st.tier !== "loose" && <span className="upd-loose"> · your goods are not named</span>}
          </p>
          {(eventDeck(s) ?? deck) && <p className="upd-deck">{eventDeck(s) ?? deck}</p>}
          <span className="upd-open"><span className="closed">{s.event ? "Explore event" : "Details and reports"}</span><span className="opened">Close</span></span>
        </div>
        <dl className="facts">
          <div><dt>Last report</dt><dd>{fmt(sl.last_seen.replace(" ", "T"))}</dd></div>
          {eff && <div><dt>Effective</dt><dd>{eff}</dd></div>}
          {hq && (
            <div>
              <dt>{hq.text}</dt>
              <dd><Meter p={hq.p!} />{hq.word}, {chance(hq.p!)}</dd>
            </div>
          )}
          <div>
            <dt>Reports</dt>
            <dd>
              {reportedBy(s)}
              {/* how fast it is being reported: the last two days, newest on the right */}
              {a?.series && sl.reports > 2 && a.series.some((n) => n > 0) && (
                <span className="row" style={{ alignItems: "flex-end", gap: 8, marginTop: 4 }}><Pulse series={a.series} step={a.step_hours ?? 4} /><span className="small muted">last 2 days</span></span>
              )}
            </dd>
          </div>
        </dl>
      </summary>
      {!onPick && <Detail s={s} profile={profile} onHide={onHide} onAnswer={() => bump((x) => x + 1)} />}
    </details>
  );
}

/** What the reader told us, in a line. It is changed under "Your trade" in the header. */
function Tracking({ profile }: { profile: Profile }) {
  const { setProfile } = useApp();
  const others = savedTrades().filter((t) => t.raw_text !== profile.raw_text);
  const m = profile.matching;
  const names = (cs: string[]) => joinNames([...new Set(cs)].map(country));
  const o = profile.order;
  // what is sold abroad; a good bought abroad and sold at home is already said by "you buy"
  const abroad = (m?.sells ?? []).filter((x) => x.to.some((c) => c !== m?.home));
  return (
    <p className="news-tracking">
      Your trade:{" "}
      {m ? (
        <>
          {m.buys.length > 0 && <>you buy <b>{joinNames(m.buys.map((b) => goodName(b.label)))}</b>{m.buys.some((b) => b.from.length) && <> from <b>{names(m.buys.flatMap((b) => b.from))}</b></>}</>}
          {m.buys.length > 0 && abroad.length > 0 && "; "}
          {abroad.length > 0 && <>you sell <b>{joinNames(abroad.map((x) => goodName(x.label)))}</b> to <b>{names(abroad.flatMap((x) => x.to.filter((c) => c !== m.home)))}</b></>}
        </>
      ) : (
        <>
          <b>{profile.products.length ? joinNames(profile.products.map((x) => x.label)) : "all goods"}</b>
          {profile.origins.length > 0 && <> from <b>{names(profile.origins.map((c) => c.code))}</b></>}
        </>
      )}
      {(o.date || o.lead_weeks) && <> · next order or shipment <b>{o.date ? fmt(o.date) : `in about ${o.lead_weeks} weeks`}</b></>}
      {others.length > 0 && (
        <>
          {" "}
          <label className="switch-trade">
            <span className="sr-only">Switch to another saved trade</span>
            <select value="" onChange={(e) => { const t = others.find((x) => x.raw_text === e.target.value); if (t) setProfile(t); }}>
              <option value="">Switch trade…</option>
              {others.map((t) => <option key={t.raw_text} value={t.raw_text}>{t.raw_text.length > 56 ? `${t.raw_text.slice(0, 56).replace(/\s+\S*$/, "")}…` : t.raw_text}</option>)}
            </select>
          </label>
        </>
      )}
    </p>
  );
}

const isoDay = (d: string) => `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}`;

/** What was read, and over which days: "974 trade reports from 26 to 27 Sep 2026". */
function checked(data: Stories, days = true): string {
  const d = data.days ?? [];
  const span = !days ? "" : d.length > 1 ? ` from ${fmtRange(isoDay(d[0]), isoDay(d[d.length - 1]))}` : d.length === 1 ? ` on ${fmt(isoDay(d[0]))}` : "";
  return `${data.stories.toLocaleString()} trade reports${span}`;
}

function headline(data: Stories, shown: Story[]): { title: string; none: string; read: string; counts: Record<Tier, number> | null } {
  // under the headline, in a few words; a saved sample's days are already on the pill above it
  const read = `Checked ${checked(data, data.source !== "seed")}.`;
  const count = (t: Tier) => shown.filter((s) => status(s).tier === t).length;
  const counts: Record<Tier, number> = { now: count("now"), soon: count("soon"), early: count("early"), loose: count("loose"), single: count("single"), over: count("over") };
  const strong = counts.now + counts.soon + counts.early;
  const watch = counts.loose + counts.single;
  const info = counts.over;
  if (!strong && !watch && !info) return { title: "No update affects your trade in these reports.", none: "", read, counts: null };
  const title = strong
    ? `${countWord(strong)} ${plural(strong, "update")} ${strong === 1 ? "affects" : "affect"} your trade${watch ? `; ${countWord(watch, false)} more to watch` : ""}.`
    : watch ? `Nothing confirmed on your goods or routes. ${countWord(watch)} to watch.` : "Nothing confirmed on your goods or routes.";
  // a reader who trades goods looks for duties and controls first: when none is on the page, say so
  const none = shown.some((s) => lead(s).category === "policy") || data.failed ? "" : "No report of a duty, quota, ban or control that reaches your goods.";
  return { title, none, read, counts };
}

/** Is the update a trade-policy measure (and not a disruption)? */
function isPolicy(s: Story): boolean {
  return lead(s).category === "policy";
}

/** A business to start onboarding with, handed over when the reader picks one here. */
export const TRY_KEY = "trw.try";
const HIDDEN_KEY = "trw.hidden";
const VERDICT_KEY = "trw.verdicts";

function readVerdicts(): Record<string, StoryVerdict> {
  try {
    return JSON.parse(localStorage.getItem(VERDICT_KEY + scope()) ?? "{}");
  } catch {
    return {};
  }
}

function clearVerdict(id: string) {
  const all = readVerdicts();
  delete all[id];
  localStorage.setItem(VERDICT_KEY + scope(), JSON.stringify(all));
}

/** What was hidden or answered belongs to one trade: a broker with three clients keeps three sets. */
let TRADE = "";

/** Set by the page for the trade on screen: storage is written a moment after the page first renders. */
function useScope(profile: Profile) {
  TRADE = profile.raw_text ?? "";
  const wrote = profile.matching?.country_spans?.EU ?? "";
  EU_AS = !wrote || /^(the )?(eu|europe|european union)$/i.test(wrote) ? "" : /^[A-Za-z]{2}$/.test(wrote) ? country(wrote.toUpperCase()) : wrote[0].toUpperCase() + wrote.slice(1);
}

function scope(): string {
  try {
    const text: string = TRADE || (JSON.parse(localStorage.getItem("trw.profile.v2") ?? "{}").raw_text ?? "");
    let h = 0;
    for (let i = 0; i < text.length; i += 1) h = (h * 31 + text.charCodeAt(i)) | 0;
    return `:${h}`;
  } catch {
    return "";
  }
}

function readHidden(): string[] {
  try {
    return JSON.parse(localStorage.getItem(HIDDEN_KEY + scope()) ?? "[]");
  } catch {
    return [];
  }
}

/** Every lane of the reader's trade with the updates that touch it, or none: "checked, nothing" must not look like
 *  "not checked", and a lane must not be both hit and clean. */
type LaneHit = { title: string; word: string; tone: Tone; firm: boolean; loose: boolean; hidden: boolean; rank: number };

/** A lane with nothing on it: say whether nothing touched it, or reports did and were set aside. */
function laneNone(aside: number, more: boolean): string {
  if (aside) return `Nothing shown: ${aside} ${plural(aside, "group")} of reports ${aside === 1 ? "was" : "were"} read and set aside as not relevant`;
  return more ? "Nothing else found in these reports" : "Checked, nothing found in these reports";
}

function lanesOf(profile: Profile, items: Story[], hidden: string[], aside: StoryMatch["lane"][]): { rows: { text: string; hits: LaneHit[]; aside: number }[]; everywhere: LaneHit[] } {
  const m = profile.matching;
  if (!m) return { rows: [], everywhere: [] };
  const key = (good: string, c: string | null) => `${good}|${c ?? ""}`;
  const laneKey = (l: StoryMatch["lane"]) => key(l.good, l.side === "sell" ? l.dest : l.origin);
  const order: Tier[] = ["now", "soon", "early", "loose", "single", "over"];
  const hit = new Map<string, LaneHit[]>();
  for (const s of items) {
    const st = status(s);
    if (st.tier === "over") continue;
    const e: LaneHit = { title: title(s), word: st.word, tone: st.tone, firm: st.tier !== "single" && st.tier !== "loose", loose: st.tier === "loose",
      hidden: hidden.includes(s.storyline.id), rank: order.indexOf(st.tier) };
    for (const x of [s.match, ...(s.also ?? [])]) {
      const k = laneKey(x.lane);
      if (!(hit.get(k) ?? []).some((y) => y.title === e.title)) hit.set(k, [...(hit.get(k) ?? []), e]);
    }
  }
  const setAside = new Map<string, number>();
  for (const l of aside) setAside.set(laneKey(l), (setAside.get(laneKey(l)) ?? 0) + 1);
  const lanes = [
    ...m.buys.flatMap((b) => (b.from.length ? b.from : [null]).map((c) => ({ k: key(b.label, c), text: `${goodName(b.label, true)}${c ? ` from ${country(c)}` : ""}` }))),
    ...m.sells.flatMap((x) => x.to.filter((c) => c !== m.home).map((c) => ({ k: key(x.label, c), text: `${goodName(x.label, true)} to ${country(c)}` }))),
  ];
  // what touches every lane is said once above the table, not on each row
  const all = lanes.length >= 4 ? [...new Map([...hit.values()].flat().map((e) => [e.title, e])).values()].filter((e) => lanes.every((l) => (hit.get(l.k) ?? []).some((y) => y.title === e.title))) : [];
  const skip = new Set(all.map((e) => e.title));
  const rows = lanes.map((l) => ({ text: l.text, aside: setAside.get(l.k) ?? 0, hits: (hit.get(l.k) ?? []).filter((e) => !skip.has(e.title)).sort((a, b) => a.rank - b.rank) }));
  // lanes that differ only in the good and carry the same updates are one row: "Polyethylene, polypropylene from …"
  const merged: typeof rows = [];
  for (const r of rows) {
    const [good, rest] = r.text.split(/ (?=(?:from|to) )/);
    const same = merged.find((m) => m.text.split(/ (?=(?:from|to) )/)[1] === rest && m.aside === r.aside && m.hits.map((h) => h.title).join("|") === r.hits.map((h) => h.title).join("|"));
    if (same && rest) same.text = `${same.text.split(/ (?=(?:from|to) )/)[0]}, ${good.toLowerCase() === good ? good : good[0].toLowerCase() + good.slice(1)} ${rest}`;
    else merged.push({ ...r });
  }
  return { everywhere: all, rows: merged };
}

const LANE_FOLD = 2;      // a lane with firm updates shows them, and folds more than this many unconfirmed ones

/** What touches one lane, a line each: the status in its colour, then the update. On a lane that has confirmed
 *  updates, a long tail of single reports and loose matches is folded under them. */
function LaneHits({ hits }: { hits: LaneHit[] }) {
  const line = (x: LaneHit) => (
    <li key={x.title} className={x.firm && !x.hidden ? "" : "weak"}>
      <span className={`lane-tag ${x.firm ? x.tone : "info"}`}>{x.word}</span> {x.title}{x.hidden ? " (hidden by you)" : ""}
    </li>
  );
  const firm = hits.filter((x) => x.firm);
  const weak = hits.filter((x) => !x.firm);
  if (!firm.length || weak.length <= LANE_FOLD) return <ul className="lane-hits">{hits.map(line)}</ul>;
  return (
    <>
      <ul className="lane-hits">{firm.map(line)}</ul>
      <details className="lane-more">
        <summary>{weak.length} more, not confirmed or not naming your goods</summary>
        <ul className="lane-hits">{weak.map(line)}</ul>
      </details>
    </>
  );
}

/** The updates as the route map draws them: a single report or a loose match does not colour a lane. */
function mapUpdates(items: Story[], hidden: string[]): MapUpdate[] {
  return items.filter((s) => !hidden.includes(s.storyline.id)).flatMap((s) => {
    const st = status(s);
    if (st.tier === "over") return [];
    const L = lead(s);
    return [{
      id: s.storyline.id, title: title(s), word: st.word, reports: s.storyline.reports,
      weight: st.tier === "now" ? "act" as const : st.tier === "soon" || st.tier === "early" ? "watch" as const : "none" as const,
      chokepoint: L.category === "disruption" ? L.chokepoint ?? s.chokepoint ?? null : null,
      lanes: [s.match, ...(s.also ?? [])].map((x) => ({ good: x.lane.good, origin: x.lane.origin, dest: x.lane.dest, route: x.channel === "route" })),
    }];
  });
}

/** Nothing matched: say what was checked and against what, how to widen it, and offer a business that does match. */
function Empty({ data, profile }: { data: Stories; profile: Profile }) {
  const { meta, setProfile, link } = useApp();
  return (
    <div className="card" role="group" aria-label="Nothing matched">
      <p style={{ margin: 0 }}>
        None of the {checked(data)} names your goods, your countries or a sea route between them.
        That is a result, not an error, but it only covers those days.
      </p>
      <ul className="checks">
        <li>Check that we read your trade correctly: <Link to={link("/profile")}>change your trade</Link>.</li>
        <li>Describe it more widely, for example the product family or every country you buy from{profile.matching?.sells.length ? " and sell to" : ""}.</li>
      </ul>
      <details className="story-more">
        <summary className="muted">See the page on a sample business</summary>
        <ul className="presets" aria-label="Preset businesses" style={{ marginTop: 8 }}>
          {presets(meta).map((p) => (
            <li key={p.label}>
              <button type="button" className="preset" onClick={() => { sessionStorage.setItem(TRY_KEY, p.text); setProfile(null); }}>
                <span className="semibold">{p.label}</span>
                <span className="small muted">{p.text}</span>
              </button>
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

/** The page in one line of counts, in its own order: the reader's official measures by where they stand, the news no
 *  official document stands behind, then everything else. Each count jumps to its part; a part that holds nothing has
 *  no pill (the measures' own groups say so where it matters). */
function PartStrip({ parts }: { parts: { key: string; id: string; n: number; label: string; open?: () => void }[] }) {
  const held = parts.filter((x) => x.n > 0);
  if (!held.length) return null;
  return (
    <nav className="tiers parts" aria-label="On this page">
      {held.map(({ key, id, n, label, open }) => (
        <a key={key} className={`tier ${key}`} href={`#${id}`}
          onClick={(e) => { e.preventDefault(); open?.(); setTimeout(() => bringIntoView(document.getElementById(id))); }}>
          <span className="n"><Count n={n} /></span>{" "}<span className="t">{label}</span>
        </a>
      ))}
    </nav>
  );
}

/** The first page (PLAN_V2, step 2). It starts from the official US measures on the reader's goods, each with the
 *  news about it under it; then, closed until asked for, the news about a US measure that no official document
 *  stands behind; then every other update, by standing: what is in effect first, then what is decided, then talk. */
export function NewsForYou({ profile }: { profile: Profile }) {
  useScope(profile);
  const { live, now, settled } = useLive(profile);
  // The stories are asked for once the feed's state is known (or its request has failed), and again when a new
  // batch arrives; the list stays on screen while it loads. Waiting for the feed avoids asking twice on first load,
  // which would send every shortlisted story to the model twice before either answer is cached.
  const newest = live?.latest?.batch ?? null;
  const [again, setAgain] = useState(0);   // asked again by the reader, after some reports could not be read
  const { data, error, loading } = useAsync(
    () => (settled ? api.stories(profile) : new Promise<never>(() => {})), [JSON.stringify(profile), newest, settled, again]);
  // the official measures on the reader's goods, asked for alongside: the news stands without them
  const mine = useAsync(
    () => (settled ? api.yourMeasures(profile) : new Promise<never>(() => {})), [JSON.stringify(profile), newest, settled]);
  const record = mine.data?.source === "official" ? mine.data : null;
  const measures = record ? [...record.in_process.items, ...record.in_force.items] : [];
  const us = profile.home === "US" || profile.origins.some((o) => o.code === "US");
  const showMeasures = record != null && (measures.length > 0 || us);
  const unread = data?.failed ?? 0;
  const wide = useWide("(min-width: 1200px)");
  const { ref: side, toStart } = useStickyFit<HTMLElement>();
  const [pick, setPick] = useState<string | null>(null);
  const [openUnc, setOpenUnc] = useState(false);   // "Unconfirmed news" is closed until the reader asks for it
  // a long group of thin evidence (one report each, goods not named, over) is closed too, until asked for
  const [openTier, setOpenTier] = useState<Partial<Record<Tier, boolean>>>({});
  const [openLanes, setOpenLanes] = useState(false);
  const [, bump] = useState(0);
  // an update the reader said is not relevant folds to one line, in this browser, and can be brought back
  const [hidden, setHidden] = useState<string[]>(readHidden);
  const tradeText = profile.raw_text;
  const [hiddenFor, setHiddenFor] = useState(tradeText);
  if (hiddenFor !== tradeText) {            // another trade: its own hidden items
    setHiddenFor(tradeText);
    setHidden(readHidden());
  }
  const [copied, setCopied] = useState<"" | "all" | "short">("");
  const setHiddenStored = (next: string[]) => {
    setHidden(next);
    localStorage.setItem(HIDDEN_KEY + scope(), JSON.stringify(next));
  };
  const items = data?.items ?? [];
  const isHidden = (s: Story) => hidden.includes(s.storyline.id);
  // the page's three parts. A card whose storyline is linked to one of the reader's measures hangs under that
  // measure and is not listed again; a card about a US measure with no official document is unconfirmed news, in the
  // order the API gives (a stated duty rate or a formal proposal first); the rest is listed by standing.
  const under = new Map<string, string>();
  if (showMeasures) for (const m of measures) for (const sl of m.storylines) if (!under.has(sl.storyline)) under.set(sl.storyline, m.measure_id);
  const reportedOnly = (s: Story) => s.storyline.official != null && !s.storyline.official.links.length;
  const rank = new Map((record?.unconfirmed.items ?? []).map((u, i) => [u.storyline, i]));
  // why one ranks high: a stated duty rate is shown on its card (a formal proposal is already its status)
  const rateStated = new Set((record?.unconfirmed.items ?? []).filter((u) => u.signals.rate_stated).map((u) => u.storyline));
  const unconfirmed = items.filter((s) => !under.has(s.storyline.id) && reportedOnly(s))
    .sort((a, b) => (rank.get(a.storyline.id) ?? 1e6) - (rank.get(b.storyline.id) ?? 1e6));
  const rest = items.filter((s) => !under.has(s.storyline.id) && !reportedOnly(s));
  const lead = showMeasures || unconfirmed.length > 0;       // the page leads with the record, not with the news
  const shown = items.filter((s) => !isHidden(s));
  const restShown = rest.filter((s) => !isHidden(s));
  // the order the reader moves through with j and k: the page's own
  const inTier = (tier: Tier) => rest.filter((s) => status(s).tier === tier);
  const tierOpen = (tier: Tier) => openTier[tier] ?? !folds(tier, inTier(tier).length);
  // ... through the rows that are on the page: a closed group is stepped over
  const ordered = TIERS.flatMap(({ tier }) => (tierOpen(tier) ? restShown.filter((s) => status(s).tier === tier) : []));
  const keys = [
    ...(showMeasures ? measures.map((m) => measureKey(m.measure_id)) : []),
    ...(openUnc ? unconfirmed.filter((s) => !isHidden(s)).map((s) => s.storyline.id) : []),
    ...ordered.map((s) => s.storyline.id),
  ];
  const orderKey = keys.join(" ");
  useEffect(() => {
    if (!wide || !orderKey) return;
    const ids = orderKey.split(" ");
    const key = (e: KeyboardEvent) => {
      if ((e.key !== "j" && e.key !== "k") || e.metaKey || e.ctrlKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test((e.target as HTMLElement)?.tagName ?? "")) return;
      const at = Math.max(0, ids.indexOf(pick ?? ids[0]));
      const next = ids[Math.min(ids.length - 1, Math.max(0, at + (e.key === "j" ? 1 : -1)))];
      setPick(next);
      toStart();
      document.getElementById(`upd-${next}`)?.scrollIntoView?.({ block: "nearest" });
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [wide, orderKey, pick, toStart]);
  // a link to one measure (an alert's "among your measures"): once it is listed, pick it and bring its row into view
  const { hash } = useLocation();
  const wanted = hash.startsWith("#upd-m:") ? decodeURIComponent(hash.slice(5)) : null;
  const wantedListed = wanted != null && showMeasures && measures.some((m) => measureKey(m.measure_id) === wanted);
  const went = useRef<string | null>(null);
  useEffect(() => {
    if (!wantedListed || went.current === wanted) return;
    went.current = wanted;
    setPick(wanted);
    const row = document.getElementById(`upd-${wanted}`);
    const d = row?.querySelector("details");
    if (!wide && d) {      // beside a panel the row is picked, not opened
      if (opening()) arrive(d);
      d.setAttribute("open", "");
    }
    row?.scrollIntoView?.({ block: "start" });
  }, [wantedListed, wanted, wide]);
  const h = data ? headline(data, lead ? restShown : shown) : null;
  // some groups of reports could not be read: the page is incomplete, and must not read as "nothing found"
  if (h && unread) h.title = shown.length ? `${h.title.replace(/\.$/, "")}, so far.` : "We could not read all the reports on your lanes.";
  // "no report of a duty" is said of the whole page: never beside a measure, or a report of one, listed on it
  if (h && ((showMeasures && measures.length > 0) || shown.some(isPolicy))) h.none = "";
  const { rows: lanes, everywhere } = data ? lanesOf(profile, data.items, hidden, data.aside ?? []) : { rows: [], everywhere: [] };
  const truncated = data ? Math.max(0, (data.candidates ?? 0) - data.checked) : 0;
  const listed = showMeasures ? measures : [];
  const flash = (k: "all" | "short") => {
    setCopied(k);
    setTimeout(() => setCopied(""), 2500);
  };
  const copyAll = () => {
    if (data) navigator.clipboard?.writeText(briefText(data, shown, profile, lanes, listed)).then(() => flash("all"), () => setCopied(""));
  };
  const copyShort = () => {
    if (data) navigator.clipboard?.writeText(shortText(data, shown, profile, listed)).then(() => flash("short"), () => setCopied(""));
  };
  // the news is extra: the duty cases stand without it. Not while the measures are still being asked for: the page
  // would go and come back, its map with it
  if (error && !record && !mine.loading) return null;
  const choose = (id: string) => {
    setPick(id);
    toStart();   // the panel shows what was picked from its start; the list does not move
  };
  const hide = (id: string) => setHiddenStored([...new Set([...hidden, id])]);
  const unhide = (id: string) => { clearVerdict(id); setHiddenStored(hidden.filter((x) => x !== id)); };
  // on a wide screen the list stays put and what is picked opens beside it: a measure, or an update
  const split = wide && (shown.length > 0 || listed.length > 0);
  const current = pick && (keys.includes(pick) || shown.some((s) => s.storyline.id === pick)) ? pick : keys[0] ?? null;
  const pickedM = split ? listed.find((m) => measureKey(m.measure_id) === current) ?? null : null;
  const pickedS = split && !pickedM ? shown.find((s) => s.storyline.id === current) ?? null : null;
  // the panel comes in (styles.css, motion) when the reader picked what it shows; the first of the list, shown
  // because nothing is picked yet, is simply there, as the rest of the page is when it opens
  const unasked = pick == null || current !== pick ? " unasked" : "";
  // the panel on the page as it opens comes into focus with it, as before step 3 (abd37b8); one the reader asks for
  // later brings only its content (motion.ts, opening; styles.css, motion)
  const arriving = opening() ? " arriving" : "";
  const home = pickedS ? under.get(pickedS.storyline.id) : undefined;      // the measure a picked update hangs under
  // the map is the page's backdrop; it travels to the lane or the strait of the update the reader picks
  // show an update wherever on the page it is: open the group that holds it, pick it, bring its row into view
  const reveal = (id: string) => {
    const s = items.find((x) => x.storyline.id === id);
    if (!s) return;
    const home = under.get(id);                                   // it hangs under one of the reader's measures
    if (!home && reportedOnly(s)) setOpenUnc(true);
    else if (!home) setOpenTier((o) => ({ ...o, [status(s).tier]: true }));
    if (split) choose(id);
    setTimeout(() => {
      const row = document.getElementById(`upd-${home ? measureKey(home) : id}`);
      if (!split) row?.querySelector("details")?.setAttribute("open", "");
      bringIntoView(row, "nearest");
    });
  };
  const showLanes = () => {
    setOpenLanes(true);
    setTimeout(() => bringIntoView(document.getElementById("your-lanes")));
  };
  // The lanes are the reader's own trade and need no report, so the map does not wait for the news, which colours it
  // once it has been read. It used to: on 2026-12-13 the news took 17 to 38 seconds on a trade the serving pod had
  // not read yet, the page stood without its map that long, and for good when the request failed. On a wide screen
  // it waits only for the measures (about a second), which decide whether the list has a panel beside it: the map
  // then comes in once, at the width it keeps.
  const map = profile.matching && (data || !wide || !mine.loading) ? (
    <RouteMap matching={profile.matching} updates={data ? mapUpdates(data.items, hidden) : []} news={data ? undefined : error ? "failed" : "reading"} name={(g) => goodName(g)}
      focus={split && pick && !pick.startsWith("m:") ? pick : null} onReset={() => setPick(null)}
      onOpen={reveal} onLane={lanes.length > 0 ? showLanes : undefined} />
  ) : null;
  const card = (s: Story) => (
    <li key={s.id} id={`upd-${s.storyline.id}`}>
      {isHidden(s) ? (
        <p className="upd-hidden">
          <span className="muted">Hidden as not relevant: {title(s)}</span>
          <button type="button" className="linkish" onClick={() => unhide(s.storyline.id)}>Undo</button>
        </p>
      ) : (
        <Row s={s} profile={profile} newest={newest} onHide={() => hide(s.storyline.id)} onPick={split ? () => choose(s.storyline.id) : undefined}
          picked={pickedS?.storyline.id === s.storyline.id} stated={rateStated.has(s.storyline.id)} />
      )}
    </li>
  );
  // what the page holds for this reader on a storyline under a measure: why it matters to them and what to check.
  // Beside the side panel it is one press away; without the panel the whole card sits under the measure.
  const cardOf = (m: UserMeasure, sl: { storyline: string }) => {
    const s = under.get(sl.storyline) === m.measure_id ? items.find((x) => x.storyline.id === sl.storyline) : undefined;
    if (!s) return null;
    if (split && !isHidden(s)) return <button type="button" className="btn-outline sm" style={{ marginTop: 10 }} onClick={() => choose(s.storyline.id)}>What these reports mean for your trade</button>;
    return <ul className="updates nested">{card(s)}</ul>;
  };
  const H = lead ? "h3" : "h2";      // under "Other updates" the groups by standing are one level down
  const tiers = TIERS.map(({ tier, title: t, deck }) => {
    const xs = inTier(tier);
    if (!xs.length) return null;
    const head = (
      <>
        <i className="tier-mark" aria-hidden="true" />
        <H className="h2">{t}</H>
        <span className="tier-count" aria-label={`${xs.length} ${plural(xs.length, "update")}`}>{xs.length}</span>
        {deck && <span className="muted s15">{deck}</span>}
      </>
    );
    if (!folds(tier, xs.length)) {
      return (
        <section key={tier} id={`tier-${tier}`} className={`stack tier-group ${tier}`} style={{ gap: 10 }} aria-label={t}>
          <div className="section-head tier-head" style={{ padding: 0 }}>{head}</div>
          <ul className="updates">{xs.map(card)}</ul>
        </section>
      );
    }
    const open = tierOpen(tier);
    return (
      <section key={tier} id={`tier-${tier}`} className={`tier-group ${tier}`} aria-label={t}>
        <details className="folded" open={open}>
          <summary onClick={(e) => { e.preventDefault(); setOpenTier({ ...openTier, [tier]: !open }); }}>
            <span className="section-head tier-head" style={{ padding: 0 }}>{head}</span>
            <span className="unc-open">{open ? "Hide" : "Show"}</span>
          </summary>
          {open && <ul className="updates">{xs.map(card)}</ul>}
        </details>
      </section>
    );
  });
  const past = unconfirmed.map(historyOf).find((x) => x != null) ?? null;
  const openGroup = (tier: Tier) => setOpenTier((o) => ({ ...o, [tier]: true }));
  // the lanes' index is closed until asked for; its line says what opening it would show
  const touched = everywhere.length > 0 ? lanes.length : lanes.filter((l) => l.hits.length > 0).length;
  const laneDeck = touched === lanes.length ? "Each has updates" : touched === 0 ? "Nothing found on any"
    : `${touched} with updates, ${lanes.length - touched} with nothing found`;
  const lists = (
    <>
      {showMeasures && record && (
        <YourMeasures data={record} name={goodName} picked={split ? current : null} onPick={split ? choose : undefined}
          detail={(m) => <MeasureDetail m={m} name={goodName} card={(sl) => cardOf(m, sl)} />} />
      )}
      {unconfirmed.length > 0 && (
        <details className="unconfirmed" id="unconfirmed" open={openUnc}>
          <summary onClick={(e) => { e.preventDefault(); setOpenUnc(!openUnc); }}>
            <span className="section-head tier-head" style={{ padding: 0 }}>
              <i className="tier-mark" aria-hidden="true" />
              <h2 className="h2">Unconfirmed news</h2>
              <span className="tier-count" aria-label={`${unconfirmed.length} ${plural(unconfirmed.length, "update")}`}>{unconfirmed.length}</span>
              <span className="muted s15">
                Reports of a US measure with no official document yet.
                {!past && <Info label="About unconfirmed news">Listed first: reports that state a duty rate or have reached a formal proposal.</Info>}
              </span>
            </span>
            <span className="unc-open">{openUnc ? "Hide" : "Show"}</span>
            {/* how often reports like these got an official document: said once for the group, so said to be seen */}
            {past && (
              <span className="unc-past">
                {/* the share as a bar: it reads the same for 117 past reports and for 1,033 (a tally of dots stops at 400) */}
                <span className="stackbar unc-share" aria-hidden="true">
                  <i className="happened" style={{ flexGrow: past.k }} /><i className="did_not" style={{ flexGrow: Math.max(0, past.n - past.k) }} />
                </span>
                <span className="unc-past-said">
                  <b>{past.k.toLocaleString()} of {past.n.toLocaleString()}</b> reports like these got an official document within {past.window_days} days.
                  <Info label="About unconfirmed news">
                    <span className="ip">Counted on {past.similar}.</span>
                    <span className="ip">Listed first: reports that state a duty rate or have reached a formal proposal.</span>
                  </Info>
                </span>
              </span>
            )}
          </summary>
          {openUnc && <ul className="updates">{unconfirmed.map(card)}</ul>}
        </details>
      )}
      {lead ? rest.length > 0 && (
        <section className="stack" style={{ gap: 18 }} aria-label="Other updates" id="other-updates">
          <div className="section-head" style={{ padding: 0 }}>
            <h2 className="h2 lead-h">Other updates on your lanes</h2>
            <span className="muted s15">From the news: disruptions, and measures not listed above.</span>
          </div>
          {h?.counts && <TierStrip counts={h.counts} onGo={openGroup} />}
          {tiers}
        </section>
      ) : tiers}
      <OtherNews items={(data?.others ?? []).filter((s) => !isHidden(s))}
        render={(s) => <Row s={s} profile={profile} newest={newest} onHide={() => hide(s.storyline.id)} />} />
      {data && data.items.length > 0 && lanes.length > 0 && (
        <section aria-label="Your lanes" id="your-lanes">
          <details className="folded" open={openLanes}>
            <summary onClick={(e) => { e.preventDefault(); setOpenLanes(!openLanes); }}>
              <span className="section-head tier-head" style={{ padding: 0 }}>
                <h2 className="h2">Your lanes</h2>
                <span className="tier-count" aria-label={`${lanes.length} ${plural(lanes.length, "lane")}`}>{lanes.length}</span>
                <span className="muted s15">
                  {laneDeck}
                  <Info label="How the lanes were checked">
                    <span className="ip">
                      {data.candidates ?? data.checked} groups of reports touch your lanes
                      {truncated > 0 ? `; we read the ${data.checked} strongest (at least three for each lane) and left ${truncated} weaker ones` : `; we read all ${data.checked}`}.
                      {" "}{truncated > 0 ? `Of the ${data.checked} read` : "Of those"}, {data.items.length} {data.items.length === 1 ? "is" : "are"} on this page{data.items.length > shown.length ? ` (${data.items.length - shown.length} hidden by you)` : ""}{data.set_aside != null ? ` and ${data.set_aside} were judged not to matter to your trade` : ""}{unread ? `; ${unread} could not be read` : ""}.
                    </span>
                    <span className="ip">Sea lanes, ports and delivery terms you name are not used yet: routes are worked out from the two countries.</span>
                  </Info>
                </span>
              </span>
              <span className="unc-open">{openLanes ? "Hide" : "Show"}</span>
            </summary>
            {openLanes && (
          <table className="data-table lanes">
            <tbody>
              {everywhere.length > 0 && (
                <tr>
                  <th scope="row">Every lane</th>
                  <td><LaneHits hits={everywhere} /></td>
                </tr>
              )}
              {lanes.map((l) => (
                <tr key={l.text}>
                  <th scope="row">{l.text}</th>
                  <td>
                    {!l.hits.length && <span className="muted">{laneNone(l.aside, everywhere.length > 0)}</span>}
                    {l.hits.length > 0 && !l.hits.some((x) => x.firm) && <span className="lane-caveat muted">{l.hits.some((x) => x.loose) ? "Your goods are not named: " : "Not confirmed: "}</span>}
                    {l.hits.length > 0 && <LaneHits hits={l.hits} />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
            )}
          </details>
        </section>
      )}
    </>
  );
  const nm = listed.length;
  const heroTitle = nm
    ? `${countWord(nm)} official US ${plural(nm, "measure")} ${nm === 1 ? "concerns" : "concern"} your trade.`
    : h && lead && !h.counts && unconfirmed.length ? "No official measure and no confirmed update on your trade." : h?.title;
  const hero = (
    <div className="news-hero">
      <div className="stack news-head" style={{ gap: 10 }}>
        <LiveStrip live={live} now={now} />
        <Tracking profile={profile} />
        {heroTitle ? (
          <>
            <h2 className="h1">{heroTitle}</h2>
            <p className="news-read">
              {showMeasures && !nm && <strong>No measure in the official US record is on your goods. </strong>}
              {h?.none && <strong>{h.none} </strong>}
              {h && <span className="lede-read">{h.read}</span>}
              {/* said on every screen: the line above it is left out on a phone, this one is the page's state */}
              {!data && loading && <span>Reading the latest reports for you…</span>}
            </p>
          </>
        ) : loading && <p className="lede">Reading the latest reports for you…</p>}
      </div>
      {map}
      {lead && data ? (
        <PartStrip parts={[
          ...(showMeasures && record ? [
            { key: "process", id: "measures-process", n: record.in_process.total, label: "In official process" },
            { key: "force", id: "measures-force", n: record.in_force.total, label: "In force" },
          ] : []),
          { key: "unconfirmed", id: "unconfirmed", n: unconfirmed.length, label: "Unconfirmed news", open: () => setOpenUnc(true) },
          { key: "other", id: "other-updates", n: rest.length, label: "Other updates" },
        ]} />
      ) : h?.counts && <TierStrip counts={h.counts} onGo={openGroup} />}
    </div>
  );
  const notices = (
    <>
      {data && unread > 0 && (
        <div className="card" role="alert">
          <p style={{ margin: 0 }}>
            <strong>This page is incomplete.</strong> {unread} of the {data.checked} groups of reports on your lanes could not be read just now:
            the model that reads them was busy. {data.items.length ? "There may be more than what is below." : "That is not a result: nothing has been ruled out."}
          </p>
          <button type="button" className="btn-outline sm" style={{ marginTop: 10 }} disabled={loading} onClick={() => setAgain(again + 1)}>{loading ? "Reading…" : "Read them again"}</button>
        </div>
      )}
      {error && !data && (
        <div className="card" role="alert">
          <p style={{ margin: 0 }}>
            <strong>The latest reports could not be read just now,</strong> so the news is missing from this page. That is not a result: nothing has been ruled out.
            {showMeasures && measures.length > 0 && " The official measures below do not depend on it."}
          </p>
          <button type="button" className="btn-outline sm" style={{ marginTop: 10 }} onClick={() => setAgain(again + 1)}>Read them again</button>
        </div>
      )}
      {data && !data.items.length && !unread && <Empty data={data} profile={profile} />}
    </>
  );
  return (
    <section className="stack" style={{ gap: 24 }} aria-label="From the news">
      {/* One shape for both layouts: the head of the page, with its map, stays the same elements when the panel comes
          in beside the list, so the map is not drawn (and does not arrive) a second time. The lists are made anew
          for each layout, as they always were: a row is opened in place in one and picked in the other. */}
      <div className={split ? "news-split" : undefined}>
        <div className="stack news-list" style={{ gap: 24 }}>
          {hero}
          <Fragment key={split ? "split" : "one"}>{notices}{lists}</Fragment>
        </div>
        {split && (
          <aside className="news-side" aria-label="The selected update" ref={side}>
            {pickedM && (
              <div className={`side-detail tone-${measureTone(pickedM)}${unasked}${arriving}`} key={pickedM.measure_id}>
                <div className="upd-meta">
                  <span className="row" style={{ gap: "6px 10px" }}><span className={`status ${measureTone(pickedM)}`}><Seal />{measureStanding(pickedM)}</span></span>
                  <span className="muted small">j / k: next, previous</span>
                </div>
                <h3 className="upd-title" title={pickedM.title}>{middle(pickedM.title, 170)}</h3>
                <MeasureDetail m={pickedM} name={goodName} card={(sl) => cardOf(pickedM, sl)} />
              </div>
            )}
            {pickedS && (
              <div className={`side-detail tone-${status(pickedS).tone}${unasked}${arriving}`} key={pickedS.storyline.id}>
                <div className="upd-meta"><span className="row" style={{ gap: "6px 10px" }}><Standing s={pickedS} /></span><span className="muted small">j / k: next, previous</span></div>
                {home && <button type="button" className="linkish back" onClick={() => choose(measureKey(home))}>Back to its official measure</button>}
                <h3 className="upd-title">{title(pickedS)}</h3>
                <Detail brief s={pickedS} profile={profile} onHide={() => hide(pickedS.storyline.id)} onAnswer={() => bump((x) => x + 1)} />
              </div>
            )}
          </aside>
        )}
      </div>
      {(shown.length > 0 || nm > 0) && data && (
        <div className="row" style={{ gap: 12, alignItems: "center" }}>
          <button type="button" className="btn-outline sm" onClick={copyShort} title={`One line per ${nm ? "measure and update" : "update"}, for an email`}>{copied === "short" ? <span className="swap">Copied</span> : "Copy short list"}</button>
          <button type="button" className="btn-outline sm" onClick={copyAll} title="The whole page as text, for an email">{copied === "all" ? <span className="swap">Copied</span> : "Copy all as text"}</button>
        </div>
      )}
      {data?.note && <p className="muted s15" style={{ margin: 0 }}>{data.note}</p>}
    </section>
  );
}
