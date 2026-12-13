import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { measureStanding, meets, middle, where } from "../src/components/Measures";
import type { MatchingProfile, Profile, UserMeasure } from "../src/types";
import brief from "./fixtures/brief-2023-09-04.json";
import user0927 from "./fixtures/official-user-2026-09-27.json";
import user1201 from "./fixtures/official-user-2026-12-01.json";
import runs from "./fixtures/verify-runs-2026-12-01.json";
import { NO_DATES, PROFILE, renderAt, stubApi } from "./helpers";

/** The first page starts from the official measures on the reader's goods (PLAN_V2, step 2): two groups read from
 *  the official record, each measure with the news about it under it and listed whether or not there is any; the news
 *  no official document stands behind is below, closed until asked for; everything else comes after. */

const READ: MatchingProfile = {
  method: "gemini", role: "importer", home: "US",
  buys: [{ label: "auto parts", hs: ["8708"], from: ["MX", "CA"], use: "resale", from_text: "auto parts" }],
  sells: [], horizon: { date: "2026-12-29" }, horizon_from: "in a month", country_spans: { MX: "Mexico", CA: "Canada" }, notes: [],
  raw_text: "We import auto parts from Mexico and Canada. Next order in a month.",
};
const TRADER: Profile = {
  ...PROFILE, raw_text: READ.raw_text, matching: READ, order: { date: "2026-12-29" },
  products: [{ label: "auto parts", hs: ["8708"] }], origins: [{ code: "MX", name: "Mexico" }, { code: "CA", name: "Canada" }],
};

const lane = (origin: string) => ({ good: "auto parts", use: "resale", origin, dest: "US", side: "buy" as const });
const doc = (date: string, title: string, url: string, source_label = "Federal Register") => ({ date, source_label, title, url, stage: "passed" });

const DECIDED: UserMeasure = {
  measure_id: "s338-cars", title: "Excluding Certain Canadian Products From Importation Into the United States in Response to Continued Discrimination Against the Commerce of the United States With Respect to Motor Vehicles",
  instrument: "s338", instrument_label: "Section 338 (discrimination)", countries: ["CA"], all_partners: false,
  stage: "passed", status: "active", in_force_evidence: null, passed_at: "2026-09-08T21:00:00+00:00",
  effective_at: "2026-09-29T04:01:00+00:00", ended_at: null, next_date: "2026-09-29T04:01:00+00:00", next_date_kind: "scheduled_effective",
  next_date_label: null, ...NO_DATES, landed: null, read: null, questions: [],
  documents: [doc("2026-09-11", "Excluding Certain Canadian Products From Importation", "https://www.federalregister.gov/d/2026-18100"),
    doc("2026-09-08", "Excluding Certain Canadian Products (signed)", "https://www.whitehouse.gov/x", "White House")],
  n_documents: 2, as_of: "2026-09-27T23:45:00+00:00", product: "", rates: [50], headings: ["8703", "8708"], n_headings: 2, n_headings_shared: 0,
  changed_at: "2026-09-11T15:15:11+00:00", cbp: null, match: { goods: "hs4", headings: ["8708"], lane: lane("CA") }, also: [], cases: null,
  storylines: [{
    storyline: "sl-o1", title: "Section 338 tariffs and import restrictions ({US})", reports: 16, sources_n: 12, group_reports: 82,
    first_seen: "2026-09-26 00:15:00+00:00", last_seen: "2026-09-27 17:15:00+00:00",
    latest: [{ id: "r1", title: "New U.S. bans to take effect Tuesday", source: "globalnews.ca", url: "https://example.com/r1", crawl_time: "2026-09-27 17:15:00+00:00" }],
  }],
  n_storylines: 1, reports: 16,
};
const STEEL: UserMeasure = {
  ...DECIDED, measure_id: "s232-steel", title: "Adjusting Imports of Steel Into the United States", instrument: "s232",
  instrument_label: "Section 232 (national security)", countries: [], all_partners: true, stage: "in_force", in_force_evidence: "cbp",
  passed_at: "2025-02-10T12:00:00+00:00", effective_at: "2025-03-12T04:01:00+00:00", next_date: null, next_date_kind: null,
  documents: [doc("2026-09-25", "CSMS # 70023767 - Information: Quota Bulletin", "https://content.govdelivery.com/x", "CBP (CSMS)")], n_documents: 19,
  product: "Steel", rates: [10, 25, 50], headings: [], n_headings: 0, n_headings_shared: 144, changed_at: "2026-09-25T12:00:00+00:00",
  cbp: { date: "2026-09-25", title: "CSMS # 70023767 - Information: Quota Bulletin", url: "https://content.govdelivery.com/x" },
  match: { goods: "hs4_shared", headings: ["8708"], lane: lane("MX") }, also: [{ goods: "hs4_shared", headings: ["8708"], lane: lane("CA") }],
  storylines: [], n_storylines: 0, reports: 0,
};
const PROBE: UserMeasure = {
  ...DECIDED, measure_id: "adcvd-a-201-867", title: "Van-Type Trailers and Subassemblies Thereof from Mexico (antidumping duty)", instrument: "adcvd",
  instrument_label: "Antidumping / countervailing duty", countries: ["MX"], stage: "proposal", passed_at: null, effective_at: null,
  next_date: null, next_date_kind: null, rates: [], match: { goods: "hs4", headings: ["8708"], lane: lane("MX") }, storylines: [], n_storylines: 0, reports: 0,
};

// three cases on one product, as the API sends them: one row, led by the case with the nearest date
const CASE = { passed_at: null, effective_at: null, next_date: null, next_date_kind: null, next_date_label: null, ...NO_DATES, n_documents: 11, stage: "proposal" as const, landed: null, questions: [] };
const TRAILERS: UserMeasure = {
  ...PROBE, measure_id: "adcvd-c-201-868", title: "Van-Type Trailers and Subassemblies Thereof (antidumping and countervailing duty)",
  countries: ["CA", "MX"], next_date: "2026-12-17T23:59:00+00:00", next_date_kind: "commerce_final", next_date_label: "Commerce's final determination due",
  also: [{ goods: "hs4", headings: ["8708"], lane: lane("CA") }], n_documents: 13,
  cases: [
    { ...CASE, measure_id: "adcvd-c-201-868", kind: "CVD", countries: ["MX"], title: "Van-Type Trailers and Subassemblies Thereof from Mexico (countervailing duty)",
      next_date: "2026-12-17T23:59:00+00:00", next_date_kind: "commerce_final", next_date_label: "Commerce's final determination due" },
    { ...CASE, measure_id: "adcvd-a-201-867", kind: "AD", countries: ["MX"], title: "Van-Type Trailers and Subassemblies Thereof from Mexico (antidumping duty)" },
    { ...CASE, measure_id: "adcvd-a-122-875", kind: "AD", countries: ["CA"], title: "Van-Type Trailers and Subassemblies Thereof from Canada (antidumping duty)",
      stage: "passed", passed_at: "2026-09-01T12:00:00+00:00" },
  ],
};

function story(id: string, line: Record<string, unknown> = {}, over: Record<string, unknown> = {}) {
  const lead = {
    id, title: `Report ${id}`, source: "reuters.com", url: `https://example.com/${id}`, crawl_time: "2026-09-27 17:15:00+00:00",
    category: "policy", summary: "US import bans on select Canadian products take effect Tuesday.", stage: "passed",
    instrument: "import_barrier", implementers: ["US"], affected: ["CA"], products: "motor vehicles", hs_codes: ["8703"],
    effective_date: "2026-09-29", place: null, disruption_type: null,
  };
  return {
    ...lead, countries: ["CA", "US"], chokepoint: null, relevance: "direct", urgency: "high", touches: "",
    why: "The bans name motor vehicles; your parts from Canada may follow.",
    match: { relevance: "direct", channel: "landed_cost", sign: "cost_up", goods: "hs4", reason: "", lane: lane("CA") }, also: [],
    storyline: {
      id: `sl-${id}`, reports: 16, sources: ["reuters.com"], sources_n: 12, events: [], first_seen: "2026-09-26 00:15:00+00:00",
      last_seen: "2026-09-27 17:15:00+00:00", as_of: "2026-09-27T23:45:00+00:00", stage: "passed",
      topic: "tariffs and import limits by {US} on {CA}: motor vehicles", upcoming: { date: "2026-09-29", reports: 4 }, since: null, lead,
      questions: [], activity: { last24h: 6, prev24h: 10, series: [0, 1, 0, 2, 3, 1, 0, 2, 1, 3, 2, 1], step_hours: 4 }, ...line,
    },
    similar: [], consider: [], ...over,
  };
}

const BUILT = "2026-12-02T02:49:34+00:00";
const HISTORY = { k: 10, n: 117, window_days: 90, cell: "q1|all|90", similar: "past groups of reports about US measures of any kind that had no official document" };
// the card linked to the reader's measure, two reported-only cards, and a disruption
const LINKED = story("o1", { stage_source: "official", reported_stage: "in_force",
  official: { links: [{ ...DECIDED, score: 9.5, support: 4, reasons: ["legal basis named"] }], more: 0, record_built_at: BUILT } });
const TALK = story("u1", { stage: "rumor", stage_source: "reports", reported_stage: "rumor", topic: "export limits by {US}: diesel",
  upcoming: null, official: { links: [], more: 0, record_built_at: BUILT }, history: HISTORY });
const RATE = story("u2", { stage: "proposal", stage_source: "reports", reported_stage: "proposal", topic: "tariffs by {US} on {MX}: trucks",
  upcoming: null, official: { links: [], more: 0, record_built_at: BUILT }, history: HISTORY });
const STRAIT = story("d1", { stage: "ongoing", upcoming: null, reports: 338, sources_n: 181, topic: "Strait of Hormuz: attacks on shipping",
  lead: { ...story("x").storyline.lead, category: "disruption", stage: "ongoing", instrument: null, place: "Strait of Hormuz", disruption_type: "shipping_attack", summary: "Attacks continue in the strait." } },
  { match: { relevance: "direct", channel: "route", sign: "delay_and_freight", goods: "sector", reason: "", lane: lane("MX") } });

const page = (items: unknown[]) => ({ days: ["20260926", "20260927"], stories: 974, checked: 24, method: "tuned", model: "m", failed: 0, source: "seed", as_of: "2026-09-27T23:45:00+00:00", items });
const mine = (process: UserMeasure[], force: UserMeasure[], order: string[] = []) => ({
  source: "official", built_at: BUILT, as_of: "2026-09-27T23:45:00+00:00", news: { source: "seed", as_of: "2026-09-27T23:45:00+00:00", storylines: 319 },
  in_process: { total: process.length, items: process }, in_force: { total: force.length, items: force },
  unconfirmed: { total: order.length, items: order.map((storyline) => ({ storyline, signals: { rate_stated: storyline === "sl-u2", formal_proposal: false } })) },
});
const noBrief = { ...brief, changed: [], watching: [], settled: [] };
const api = (items: unknown[], measures: unknown) => (m: string, p: string) =>
  (p === "/v2/brief" ? noBrief : p === "/v2/stories" ? page(items) : p === "/v2/official" && m === "POST" ? measures : undefined);
const cards = (root: ParentNode = document) => [...root.querySelectorAll<HTMLElement>("details.upd")];
const measureRows = (root: ParentNode = document) => [...root.querySelectorAll<HTMLElement>("details.mrow")];

describe("Your measures", () => {
  it("starts from the official measures on the reader's goods, in two groups, with or without news about them", async () => {
    const calls = stubApi(api([LINKED, TALK, RATE, STRAIT], mine([DECIDED, PROBE], [STEEL], ["sl-u2", "sl-u1"])));
    renderAt("/", TRADER);
    expect(await screen.findByRole("heading", { name: "Three official US measures concern your trade." })).toBeInTheDocument();
    // under the headline, only what was read: the counts are the pills under the map, said once
    expect(document.querySelector(".news-read")).toHaveTextContent(/^Checked 974 trade reports\.$/);
    // the measures are asked for with the reader's trade
    const asked = calls.find((c) => c.path === "/v2/official" && c.method === "POST")!;
    expect(asked.body.matching.buys[0].label).toBe("auto parts");
    // the page in one line of counts, in its own order
    const parts = screen.getByRole("navigation", { name: "On this page" });
    expect(within(parts).getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["2 In official process", "#measures-process"], ["1 In force", "#measures-force"], ["2 Unconfirmed news", "#unconfirmed"], ["1 Other updates", "#other-updates"]]);

    const mineRegion = screen.getByRole("region", { name: "Your measures" });
    expect(within(mineRegion).getByText(/^From the official US record, as of 27 Sep 2026$/)).toBeInTheDocument();
    expect(within(mineRegion).getByRole("button", { name: "About your measures" })).toHaveAccessibleDescription(/Each is listed whether or not any news is about it\./);
    const process = within(mineRegion).getByRole("region", { name: "In official process" });
    const [decided, probe] = measureRows(process);
    // the official date the row turns on, where it stands, the lane it meets, its newest document, its news
    expect(decided.querySelector(".mrow-when")).toHaveTextContent("Duties start29 Sep2026");
    expect(decided.querySelector(".status")).toHaveTextContent(/^Decided 8 Sep 2026$/);       // its start is the date on the row's left
    expect(decided).not.toHaveTextContent("in force from");
    expect(decided.querySelector("h4.mrow-title")).toHaveTextContent(/^Excluding Certain Canadian Products .* … .*With Respect to Motor Vehicles$/);
    // matched on the HS heading: the row says the lane, and how it meets it is in the measure's own view
    expect(decided.querySelector(".upd-you")).toHaveTextContent(/^On\s*your auto parts from Canada$/);
    expect(decided).toHaveTextContent("Latest document11 Sep 2026 · Federal Register · Excluding Certain Canadian Products From Importation");
    expect(decided).toHaveTextContent("News16 reports, latest 27 Sep 2026 · New U.S. bans to take effect Tuesday");
    // the record's duty rates are not shown for now: a bare percentage does not say which goods pay it
    expect(decided.querySelector(".chip.rate")).toBeNull();
    expect(decided.querySelector("summary")).not.toHaveTextContent("50%");
    // a measure no report is about is listed all the same, with no line about news; with no date ahead it says so
    expect(probe.querySelector(".mrow-when")).toHaveTextContent("Next datenone set");
    expect(probe.querySelector(".status")).toHaveTextContent("Proposed");
    expect(probe.querySelector(".upd-latest")).toBeNull();
    expect(probe.querySelector("summary")).not.toHaveTextContent(/News/);
    const force = within(mineRegion).getByRole("region", { name: "In force" });
    const [steel] = measureRows(force);
    expect(steel.querySelector(".mrow-when")).toHaveTextContent(/^Since12 Mar2025$/);
    expect(steel.querySelector(".status")).toHaveTextContent(/^In force$/);                    // since when is the date on its left
    expect(steel.querySelector(".upd-you")).toHaveTextContent(/^On\s*your auto parts from Mexico and Canada$/);
    expect(steel.querySelector(".chip.rate")).toBeNull();
    expect(steel.querySelector("summary")).not.toHaveTextContent(/\d%/);

    // the news about a measure hangs under it, and is not listed a second time
    expect(cards(screen.getByRole("region", { name: "Other updates" })).map((c) => c.querySelector(".upd-title")!.textContent)).toEqual(["Strait of Hormuz: attacks on shipping"]);
    expect(cards().filter((c) => c.textContent!.includes("motor vehicles"))).toHaveLength(1);        // once on the page: under its measure
    await userEvent.click(within(decided).getByText("Documents and news"));
    expect(within(decided).getByRole("group", { name: "How it meets your trade" })).toHaveTextContent("Your auto parts from Canada · HS 8708 is on its list of goods");
    const stands = within(decided).getByRole("group", { name: "Where the measure stands" });
    expect(stands).toHaveTextContent("Next official date29 Sep 2026, duties start");
    expect(within(stands).queryByText("Rate")).toBeNull();
    expect(stands).toHaveTextContent("HS headings8703, 8708");
    const docs = within(decided).getByRole("group", { name: "Official documents" });
    expect(within(docs).getByRole("link", { name: "Excluding Certain Canadian Products From Importation" })).toHaveAttribute("href", "https://www.federalregister.gov/d/2026-18100");
    const news = within(decided).getByRole("group", { name: "News about it" });
    // the reports that link to the measure are counted; the event they belong to is larger
    expect(news).toHaveTextContent("Section 338 tariffs and import restrictions (the US) · 16 reports from 12 sources, latest 27 Sep 2026 · part of a story of 82 reports");
    expect(within(news).getByRole("link", { name: "New U.S. bans to take effect Tuesday" })).toHaveAttribute("href", "https://example.com/r1");
    const under = cards(news);
    expect(under).toHaveLength(1);                         // what it means for this reader: the card, under its measure
    expect(under[0]).toHaveTextContent("Official: decided; starts 29 Sep 2026");
    // in force: the headings, CBP's message (no rate, for now); and no news is a plain statement
    await userEvent.click(within(steel).getByText("Documents and news"));
    const inForce = within(steel).getByRole("group", { name: "Where the measure stands" });
    expect(inForce).toHaveTextContent("Applies toAll trading partners");
    expect(within(inForce).queryByText("Rate")).toBeNull();
    expect(inForce).not.toHaveTextContent("10%, 25%, 50%");
    expect(inForce).toHaveTextContent("HS headingsNone listed in its own documents; 144 on documents it shares with other measures");
    expect(inForce).toHaveTextContent("Latest CBP message25 Sep 2026: CSMS # 70023767 - Information: Quota Bulletin");
    expect(within(steel).getByRole("group", { name: "Official documents" })).toHaveTextContent("Its whole timeline, with 18 older documents");
    expect(within(steel).getByRole("group", { name: "News about it" })).toHaveTextContent("No report we hold is about this measure.");
  });

  it("lists antidumping and countervailing cases on one product as one row, and says where each case stands", async () => {
    stubApi(api([STRAIT], mine([TRAILERS], [STEEL])));
    renderAt("/", TRADER);
    expect(await screen.findByRole("heading", { name: "Two official US measures concern your trade." })).toBeInTheDocument();
    const [row] = measureRows(screen.getByRole("region", { name: "In official process" }));
    expect(measureRows(screen.getByRole("region", { name: "In official process" }))).toHaveLength(1);
    expect(row.querySelector("h4.mrow-title")).toHaveTextContent("Van-Type Trailers and Subassemblies Thereof (antidumping and countervailing duty)");
    expect(row.querySelector(".status")).toHaveTextContent("Proposed and decided");          // the cases are at two steps
    expect(row.querySelector(".chip.outline")).toHaveTextContent("3 cases · Canada and Mexico");
    // the date is the nearest of the cases', in the record's own words for it
    expect(row.querySelector(".mrow-when")).toHaveTextContent("Commerce's final determination due17 Dec2026");
    expect(row.querySelector(".upd-you")).toHaveTextContent(/^On\s*your auto parts from Mexico and Canada$/);
    await userEvent.click(within(row).getByText("Documents and news"));
    const cases = within(row).getByRole("group", { name: "Cases on this product" });
    expect(within(cases).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "Countervailing duty, Mexico · Proposed · next: 17 Dec 2026, Commerce's final determination dueIts timeline",
      "Antidumping duty, Mexico · ProposedIts timeline",
      "Antidumping duty, Canada · Decided 1 Sep 2026; no start date yetIts timeline"]);
    expect(within(cases).getAllByRole("link", { name: "Its timeline" })[2]).toHaveAttribute("href", expect.stringContaining("/explore?q=Type%20Trailers%20Subassemblies%20Thereof%20from%20Canada"));
    expect(within(row).getByRole("group", { name: "Where the measure stands" })).toHaveTextContent("Next official date17 Dec 2026, Commerce's final determination due");
    // the row is found in Explore by its product: no one case's title holds both kinds of duty
    expect(within(row).getByRole("link", { name: "The cases' whole timelines, with 11 older documents" }))
      .toHaveAttribute("href", "/explore?q=Type%20Trailers%20Subassemblies%20Thereof&status=all");
  });

  it("keeps unconfirmed news closed until asked for, in the order the API gives, and lists the rest after it", async () => {
    stubApi(api([LINKED, TALK, RATE, STRAIT], mine([DECIDED], [STEEL], ["sl-u2", "sl-u1"])));
    renderAt("/", TRADER);
    await screen.findByRole("region", { name: "Your measures" });
    const unconfirmed = document.querySelector<HTMLDetailsElement>("details.unconfirmed")!;
    expect(unconfirmed.open).toBe(false);
    expect(cards(unconfirmed)).toHaveLength(0);
    expect(unconfirmed.querySelector(".section-head")).toHaveTextContent(/^Unconfirmed news2Reports of a US measure with no official document yet\.$/);
    // how often reports like these got an official document: said once, on the group, and made to stand out there
    const past = unconfirmed.querySelector<HTMLElement>("summary .unc-past")!;
    expect(past.querySelector(".unc-past-said")).toHaveTextContent(/^10 of 117 reports like these got an official document within 90 days\./);
    expect(past.querySelector(".unc-past-said b")).toHaveTextContent(/^10 of 117$/);
    // and the share as a bar: 10 parts of 117
    expect(past.querySelector<HTMLElement>(".stackbar i.happened")!.style.flexGrow).toBe("10");
    expect(past.querySelector<HTMLElement>(".stackbar i.did_not")!.style.flexGrow).toBe("107");
    expect(unconfirmed).not.toHaveTextContent("%");
    // everything else, by standing, under its own heading, with the counts by standing beside it
    const other = screen.getByRole("region", { name: "Other updates" });
    expect(within(other).getByRole("heading", { level: 2 })).toHaveTextContent("Other updates on your lanes");
    expect(within(other).getByRole("navigation", { name: "Updates by standing" })).toHaveTextContent("1 In effect or under way");
    expect(within(within(other).getByRole("region", { name: "In effect or under way" })).getByRole("heading", { level: 3, name: "In effect or under way" })).toBeInTheDocument();
    // opened from the page's counts: a stated rate or a formal proposal first, as the API orders them
    await userEvent.click(within(screen.getByRole("navigation", { name: "On this page" })).getByRole("link", { name: "2 Unconfirmed news" }));
    expect(unconfirmed.open).toBe(true);
    expect(cards(unconfirmed).map((c) => c.querySelector(".upd-title")!.textContent)).toEqual(["Tariffs by the US on Mexico: trucks", "Export limits by the US: diesel"]);
    // the group's name already says no official document stands behind them: a row leads with what the reports say
    expect(cards(unconfirmed)[0].querySelector(".upd-meta")).toHaveTextContent(/^Reports say: proposed/);
    expect(cards(unconfirmed)[0].querySelector(".upd-meta")).not.toHaveTextContent("No official document yet");
    // why the first ranks high: a report states a duty rate (a formal proposal is already its status)
    expect(cards(unconfirmed)[0].querySelector(".upd-meta")).toHaveTextContent("A report states a duty rate");
    expect(cards(unconfirmed)[1]).not.toHaveTextContent("A report states a duty rate");
    // what the count rests on, and why the order, wait behind the group's mark
    expect(within(unconfirmed).getByRole("button", { name: "About unconfirmed news" })).toHaveAccessibleDescription(
      /^Counted on past groups of reports about US measures of any kind that had no official document\.\s*Listed first: reports that state a duty rate or have reached a formal proposal\.$/);
    await userEvent.click(within(unconfirmed).getByText("Hide"));
    expect(unconfirmed.open).toBe(false);
  });

  it("says so when the record holds nothing on the reader's goods, and stays out of the way where no record is served", async () => {
    stubApi(api([STRAIT], mine([], [])));
    const first = renderAt("/", TRADER);
    const mineRegion = await screen.findByRole("region", { name: "Your measures" });
    expect(screen.getByRole("heading", { name: "One update affects your trade." })).toBeInTheDocument();
    expect(screen.getByText("No measure in the official US record is on your goods.")).toBeInTheDocument();
    expect(mineRegion).toHaveTextContent("No measure in process in the official record is on your goods.");
    expect(mineRegion).toHaveTextContent("No measure in force in the official record is on your goods.");
    expect(within(screen.getByRole("navigation", { name: "On this page" })).queryAllByRole("link").map((a) => a.textContent)).toEqual(["1 Other updates"]);
    first.unmount();
    // no official record on this server: the page is the news page it was
    stubApi(api([STRAIT], { ...mine([], []), source: "none" }));
    renderAt("/", TRADER);
    expect(await screen.findByRole("heading", { name: "One update affects your trade." })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Your measures" })).toBeNull();
    expect(screen.queryByRole("navigation", { name: "On this page" })).toBeNull();
    expect(screen.getByRole("navigation", { name: "Updates by standing" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "In effect or under way" })).toBeInTheDocument();
  });

  it("puts the measures first in the text copied for an email", async () => {
    let copied = "";
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: async (t: string) => { copied = t; } } });
    stubApi(api([LINKED, STRAIT], mine([DECIDED], [STEEL])));
    renderAt("/", TRADER);
    await screen.findByRole("region", { name: "Your measures" });
    await userEvent.click(screen.getByRole("button", { name: "Copy short list" }));
    await waitFor(() => expect(copied).toContain("Official US measures on the goods of a business that buys auto parts from Mexico and Canada:"));
    expect(copied).toContain("- [Official: decided 8 Sep 2026; starts 29 Sep 2026] Excluding Certain Canadian Products");
    expect(copied).toContain("On your auto parts from Canada: HS 8708 is on its list of goods. Next official date: 29 Sep 2026, duties start. Latest document: 11 Sep 2026, Federal Register, https://www.federalregister.gov/d/2026-18100. 16 news reports about it.");
    expect(copied).toContain("- [Official: in force since 12 Mar 2025] Adjusting Imports of Steel Into the United States (Section 232 (national security)).");
    expect(copied).toContain("No news about it.");
    expect(copied.indexOf("Official US measures")).toBeLessThan(copied.indexOf("Trade news for a business"));
    await userEvent.click(screen.getByRole("button", { name: "Copy all as text" }));
    await waitFor(() => expect(copied).toContain("== Official US measures on your goods (from the official record, whether or not any news is about them) =="));
    expect(copied).toContain("Trade Risk: official measures and trade news that affect a business that buys auto parts from Mexico and Canada");
  });
});

describe("Your measures, on a wide screen", () => {
  it("opens the first measure beside the list; j and k move through measures, then updates; a measure's news is one press away", async () => {
    const mm = window.matchMedia;
    window.matchMedia = ((q: string) => ({ matches: true, media: q, addEventListener: () => {}, removeEventListener: () => {} })) as unknown as typeof window.matchMedia;
    try {
      stubApi(api([LINKED, TALK, STRAIT], mine([DECIDED], [STEEL], ["sl-u1"])));
      renderAt("/", TRADER);
      const side = await screen.findByRole("complementary", { name: "The selected update" });
      await waitFor(() => expect(side).toHaveTextContent("With Respect to Motor Vehicles"));
      expect(within(side).getByRole("group", { name: "How it meets your trade" })).toBeInTheDocument();
      expect(side.querySelector(".status")).toHaveTextContent("Decided 8 Sep 2026; starts 29 Sep 2026");
      const [decided, steel] = measureRows();
      expect(decided).toHaveClass("sel");
      expect(decided.querySelector(".m-detail")).toBeNull();          // the rows do not open in place
      // the measure's news: what it means for the reader is one press away, with the way back
      await userEvent.click(within(side).getByRole("button", { name: "What these reports mean for your trade" }));
      expect(within(side).getByRole("heading", { level: 3 })).toHaveTextContent("Tariffs and import limits by the US on Canada: motor vehicles");
      await userEvent.click(within(side).getByRole("button", { name: "Back to its official measure" }));
      expect(side).toHaveTextContent("With Respect to Motor Vehicles");
      await userEvent.keyboard("j");
      expect(steel).toHaveClass("sel");
      expect(side).toHaveTextContent("Adjusting Imports of Steel Into the United States");
      // unconfirmed news is closed, so the next stop is the first of the other updates
      await userEvent.keyboard("j");
      expect(cards().find((c) => c.classList.contains("sel"))!).toHaveTextContent("Strait of Hormuz: attacks on shipping");
      await userEvent.keyboard("k");
      expect(steel).toHaveClass("sel");
      await userEvent.click(decided.querySelector("summary")!);
      expect(decided).toHaveClass("sel");
    } finally {
      window.matchMedia = mm;
    }
  });
});

describe("a link to one measure, as an alert gives it", () => {
  it("opens that measure's row on the first page", async () => {
    stubApi(api([LINKED, STRAIT], mine([DECIDED, PROBE], [STEEL])));
    renderAt(`/#upd-m:${STEEL.measure_id}`, TRADER);
    await screen.findByRole("region", { name: "Your measures" });
    const steel = measureRows().find((r) => r.textContent?.includes(STEEL.title))!;
    await waitFor(() => expect(steel).toHaveAttribute("open"));
    expect(measureRows().filter((r) => r.hasAttribute("open"))).toHaveLength(1);
  });

  it("picks it beside the list on a wide screen", async () => {
    const mm = window.matchMedia;
    window.matchMedia = ((q: string) => ({ matches: true, media: q, addEventListener: () => {}, removeEventListener: () => {} })) as unknown as typeof window.matchMedia;
    try {
      stubApi(api([LINKED, STRAIT], mine([DECIDED, PROBE], [STEEL])));
      renderAt(`/#upd-m:${STEEL.measure_id}`, TRADER);
      const side = await screen.findByRole("complementary", { name: "The selected update" });
      await waitFor(() => expect(side).toHaveTextContent(STEEL.title));
      expect(measureRows().find((r) => r.classList.contains("sel"))).toHaveTextContent(STEEL.title);
    } finally {
      window.matchMedia = mm;
    }
  });
});

describe("how a measure meets a lane, in words", () => {
  const name = (g: string) => g;
  it("says which evidence the match rests on, the closest first, and merges lanes that differ only in the country", () => {
    expect(meets(STEEL, name)).toEqual([{ goods: "hs4_shared", text: "your auto parts from Mexico and Canada", how: "HS 8708 is on the list of a document it shares with other measures", caveat: "" }]);
    const words = { ...DECIDED, n_headings: 0, match: { goods: "words" as const, headings: [], lane: lane("CA") } };
    expect(meets(words, name)[0].how).toBe("named in words; its documents list no HS heading");
    // what a row keeps of it: nothing for a match on the HS heading, a few words for any other
    expect(meets(words, name)[0].caveat).toBe("matched by name, not by HS heading");
    expect(meets({ ...words, n_headings: 1 }, name)[0].how).toBe("named in words; your HS heading is not the one it lists");
    expect(meets({ ...words, n_headings: 8 }, name)[0].how).toBe("named in words; your HS heading is not among the 8 it lists");
    const bare = { ...DECIDED, match: { goods: "unstated" as const, headings: [], lane: lane("CA") } };
    expect(meets(bare, name)[0].how).toBe("its documents state no goods: matched on Canada and the legal basis");
    expect(meets(bare, name)[0].caveat).toBe("its documents state no goods");
    const out = { ...bare, match: { goods: "unstated" as const, headings: [], lane: { good: "servers", use: "", origin: "US", dest: "AE", side: "sell" as const } } };
    expect(meets(out, name)[0].text).toBe("your servers to the UAE");
  });

  it("says where a row of several cases stands: the step they share, its dates only when they share those too", () => {
    const at = (stage: "proposal" | "passed" | "in_force", effective_at: string | null = null) => ({ ...TRAILERS.cases![0], stage, effective_at });
    expect(measureStanding(TRAILERS)).toBe("Proposed and decided");
    expect(measureStanding({ ...TRAILERS, cases: [at("proposal"), at("proposal")] })).toBe("Proposed");
    expect(measureStanding({ ...TRAILERS, cases: [at("in_force", "2025-06-02T12:00:00+00:00"), at("in_force", "2025-06-02T12:00:00+00:00")] })).toBe("In force since 2 Jun 2025");
    expect(measureStanding({ ...TRAILERS, cases: [at("in_force", "2025-06-02T12:00:00+00:00"), at("in_force", "2026-01-05T12:00:00+00:00")] })).toBe("In force");
    expect(measureStanding(DECIDED)).toBe("Decided 8 Sep 2026; starts 29 Sep 2026");
  });

  it("names the countries a measure falls on; a long list leads with the reader's own and counts the rest", () => {
    expect(where(STEEL)).toBe("All trading partners");
    expect(where(DECIDED)).toBe("Canada");
    expect(where({ ...DECIDED, countries: [] })).toBe("Countries not stated");
    const many = { ...DECIDED, countries: ["DZ", "AO", "AR", "AU", "BD", "BR", "KH", "CA", "CL", "CN"], match: { goods: "unstated" as const, headings: [], lane: lane("CA") }, also: [] };
    expect(where(many)).toBe("Canada, Algeria, Angola, Argentina, Australia, Bangladesh and 4 more");
  });

  it("cuts a long title in the middle, keeping the end that sets the measure apart", () => {
    expect(middle("Adjusting Imports of Steel Into the United States")).toBe("Adjusting Imports of Steel Into the United States");
    const cut = middle(DECIDED.title, 120);
    expect(cut.length).toBeLessThanOrEqual(124);
    expect(cut).toMatch(/^Excluding Certain Canadian Products .* … .*With Respect to Motor Vehicles$/);
  });
});

/* The rows as POST /v2/official sends them now (tests/fixtures: the importer below, the seed's 27 September; and the
 * same reader with the page's clock at 1 December, when the wooden fence cases' USITC determination was due): Q2 as a
 * count of past measures at the row's step, the dates that went by or are due, how a decision landed, and the values a
 * model read from the documents, all behind what opens in place. */

const BUYS: MatchingProfile = {
  method: "gemini", role: "importer", home: "US", sells: [], horizon: {}, horizon_from: null, country_spans: {}, notes: [],
  buys: [{ label: "anthracite coal", hs: ["2701"], from: ["VN", "CN", "ZA"], use: "resale", from_text: "anthracite coal" },
    { label: "choline chloride", hs: ["2923"], from: ["CN"], use: "resale", from_text: "choline chloride" },
    { label: "steel fencing", hs: ["7308", "7314"], from: ["CN"], use: "resale", from_text: "steel fencing" },
    { label: "wooden fence components", hs: ["4421", "4418"], from: ["CN"], use: "resale", from_text: "wooden fence components" },
    { label: "furniture", hs: ["9403"], from: ["VN"], use: "resale", from_text: "furniture" }],
  raw_text: "We import anthracite coal, choline chloride, steel fencing, wooden fence parts and furniture from China, Vietnam and South Africa into the US.",
};
const BUYER: Profile = {
  ...PROFILE, raw_text: BUYS.raw_text, matching: BUYS, order: { date: "2026-12-29" },
  products: BUYS.buys.map((b) => ({ label: b.label, hs: b.hs })), origins: [{ code: "CN", name: "China" }, { code: "VN", name: "Vietnam" }, { code: "ZA", name: "South Africa" }],
};
const rowOf = (title: RegExp) => measureRows().find((r) => title.test(r.querySelector("h4.mrow-title")!.textContent!))!;
const open = async (row: HTMLElement) => userEvent.click(within(row).getByText("Documents and news"));

describe("Your measures, as the record has them now", () => {
  it("says Q2 as a count of past measures at the measure's step, only once the row is opened", async () => {
    stubApi(api([STRAIT], user0927));
    renderAt("/", BUYER);
    await screen.findByRole("region", { name: "Your measures" });
    const coal = rowOf(/Anthracite Coal/);
    expect(coal.querySelector("summary")).not.toHaveTextContent(/In force by|measures have stood/);     // the row stays quiet
    await open(coal);
    const next = within(coal).getByRole("group", { name: "What may happen next" });
    // one step for both windows, said once; then each window's rate and the sentence it rests on
    expect(next.querySelectorAll(".q2-step")).toHaveLength(1);
    expect(next.querySelector(".q2-step")).toHaveTextContent("This stepSection 232 measure proposed, no start set");
    expect(within(next).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "In force by 22 Nov 2026: very unlikely, 6%13 measures have stood at this step since 2025; in 33 of their 559 weeks there, the measure was in force within 8 weeks.",
      "In force by 20 Dec 2026: very unlikely, 10%13 measures have stood at this step since 2025; in 53 of their 543 weeks there, the measure was in force within 12 weeks.",
    ]);
    expect(next.querySelector(".q2-who")).toBeNull();
    // how the rate is counted is behind the heading's mark, not a paragraph under it
    expect(within(next).getByRole("button", { name: "How this is counted" })).toHaveAccessibleDescription(
      /^Counted on the official record since 2025, week by week: .* A past rate, not a model of this measure; none is given where fewer than 10 measures stood at the step\.$/);
    expect(next.querySelector(".q2-foot")).toBeNull();
  });

  it("gives no rate, and no counts, where too few past measures stood at the step", async () => {
    stubApi(api([STRAIT], user0927));
    renderAt("/", BUYER);
    await screen.findByRole("region", { name: "Your measures" });
    const vn = rowOf(/^Vietnam's Acts, Policies/);
    await open(vn);
    const next = within(vn).getByRole("group", { name: "What may happen next" });
    // both windows say the same: one line, both dates
    expect(within(next).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "In force by 22 Nov 2026 or 20 Dec 2026"
      + "9 measures have stood at this step since 2025: too few to give a rate (at least 10 are needed).",
    ]);
    expect(next.querySelector(".q2-step")).toHaveTextContent("This stepSection 301 measure proposed, no start set");
    expect(next).not.toHaveTextContent(/\d%|No rate/);
    expect(next.querySelector(".meter")).toBeNull();
  });

  it("says the cases' questions once when they read the same", async () => {
    stubApi(api([STRAIT], user0927));
    renderAt("/", BUYER);
    await screen.findByRole("region", { name: "Your measures" });
    const choline = rowOf(/Choline Salts/);
    await open(choline);
    const next = within(choline).getByRole("group", { name: "What may happen next" });
    expect(within(next).getAllByRole("list")).toHaveLength(1);
    expect(next.querySelector(".q2-who")).toBeNull();
    expect(next).toHaveTextContent("The same for each of its 2 cases.");
    expect(next.querySelector(".q2-step")).toHaveTextContent("Antidumping or countervailing case before Commerce's final determination, no start set");
    expect(next).toHaveTextContent("244 measures have stood at this step since 2025; in 189 of their 7,929 weeks there, the measure was in force within 8 weeks.");
    // a measure in force has no question
    const fence = rowOf(/Temporary Steel Fencing/);
    await open(fence);
    expect(within(fence).queryByRole("group", { name: "What may happen next" })).toBeNull();
  });

  it("dates a row by an official date that went by with no document since, drawn as past", async () => {
    stubApi(api([STRAIT], user0927));
    renderAt("/", BUYER);
    await screen.findByRole("region", { name: "Your measures" });
    const coal = rowOf(/Anthracite Coal/);
    const when = coal.querySelector(".mrow-when")!;
    expect(when).toHaveTextContent("Comments closed21 Jul2026no document since");
    expect(when).toHaveClass("passed");
    await open(coal);
    const stands = within(coal).getByRole("group", { name: "Where the measure stands" });
    expect(stands).not.toHaveTextContent("Next official date");            // none is set: the row has no line for it
    expect(stands).toHaveTextContent("Date passed21 Jul 2026, comments closed: no document since");
    expect(stands).not.toHaveTextContent("Notice awaited");
  });

  it("says a determination whose notice may still come is awaited, never passed, in the row, its cases and the copy", async () => {
    let copied = "";
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: async (t: string) => { copied = t; } } });
    stubApi(api([STRAIT], user1201));
    renderAt("/", BUYER);
    await screen.findByRole("region", { name: "Your measures" });
    const fence = rowOf(/Wooden Fence Components/);
    expect(fence.querySelector(".mrow-when")).toHaveTextContent("Commerce's preliminary determination due7 Jan2027");    // a date ahead leads
    await open(fence);
    const stands = within(fence).getByRole("group", { name: "Where the measure stands" });
    expect(stands).toHaveTextContent("Next official date7 Jan 2027, Commerce's preliminary determination due");
    expect(stands).toHaveTextContent("Notice awaited30 Nov 2026, USITC determination due: no notice printed yet (it may still be printed until 9 Dec 2026)");
    expect(fence).not.toHaveTextContent(/passed/i);
    const cases = within(fence).getByRole("group", { name: "Cases on this product" });
    expect(within(cases).getAllByRole("listitem")[0]).toHaveTextContent("Countervailing duty, China · Proposed · next: 7 Jan 2027, Commerce's "
      + "preliminary determination due · notice awaited: 30 Nov 2026, USITC determination due: no notice printed yet");
    await userEvent.click(screen.getByRole("button", { name: "Copy short list" }));
    await waitFor(() => expect(copied).toContain("Next official date: 7 Jan 2027, Commerce's preliminary determination due. "
      + "Notice awaited: 30 Nov 2026, USITC determination due: no notice printed yet. In force by 26 Jan 2027: very unlikely, 2%. "));
    expect(copied).not.toMatch(/passed/i);
  });

  it("dates a row by the awaited notice when no date is ahead", async () => {
    // the same row as the API sends it, with its next date taken away
    const row = { ...user1201.in_process.items[0], next_date: null, next_date_kind: null, next_date_label: null };
    stubApi(api([STRAIT], { ...user1201, in_process: { ...user1201.in_process, items: [row] } }));
    renderAt("/", BUYER);
    await screen.findByRole("region", { name: "Your measures" });
    const when = rowOf(/Wooden Fence Components/).querySelector(".mrow-when")!;
    expect(when).toHaveTextContent("USITC determination due30 Nov2026no notice printed yet");
    expect(when).toHaveClass("due");
  });

  it("shows how a decided measure landed against what was announced, and nothing where there is no line", async () => {
    // a line in the API's shape (none exists locally): tests/fixtures/verify-runs-2026-12-01.json, the Brazil measure
    const landed = runs.f1a7c0de0002.result.measures[0].landed;
    stubApi(api([STRAIT], mine([{ ...DECIDED, landed }], [STEEL])));
    renderAt("/", TRADER);
    await screen.findByRole("region", { name: "Your measures" });
    const [row] = measureRows(screen.getByRole("region", { name: "In official process" }));
    expect(row.querySelector("summary")).not.toHaveTextContent("Announced");
    await open(row);
    const stands = within(row).getByRole("group", { name: "Where the measure stands" });
    expect(stands).toHaveTextContent("Announced, then decidedAnnounced 25% from 22 July 2026; decided 25% from 22 July 2026."
      + "Announced: what 14 reports said before the decision. Decided: its own documents, first USTR of 15 Jul 2026.");
    expect(within(stands).getByRole("link", { name: "USTR of 15 Jul 2026" })).toHaveAttribute("href", landed.decided.document.url);
    const steel = measureRows(screen.getByRole("region", { name: "In force" }))[0];
    await open(steel);
    expect(steel).not.toHaveTextContent("Announced, then decided");
  });

  it("puts the values a model read in their own section, each opening to the document's words", async () => {
    stubApi(api([STRAIT], user1201));
    renderAt("/", BUYER);
    await screen.findByRole("region", { name: "Your measures" });
    const fence = rowOf(/Wooden Fence Components/);
    expect(fence.querySelector("summary")).not.toHaveTextContent(/Read by a model/);
    await open(fence);
    const read = within(fence).getByRole("group", { name: "Read by a model from its documents" });
    // after the record's own facts
    const order = [...fence.querySelectorAll("[role=group]")].map((g) => g.getAttribute("aria-label"));
    expect(order.indexOf("Read by a model from its documents")).toBeGreaterThan(order.indexOf("Where the measure stands"));
    expect(read).toHaveTextContent("Dates ahead3 Dec 2026, 5:00 p.m. ET: comments or briefs due · scope rebuttal comments deadline");
    expect(read).toHaveTextContent("Start3 Nov 2026: Applicable date of initiation");
    expect(read).toHaveTextContent("And 8 more dates read from its documents: past deadlines, hearings and USITC steps.");
    // how good a reading is: behind the heading's mark
    expect(within(read).getByRole("heading", { level: 4 })).toHaveTextContent(/^Read by a model from its documents$/);
    expect(within(read).getByRole("button", { name: "How good a model's reading is" })).toHaveAccessibleDescription(
      /On 80 test documents, all of its rates, 96% of its countries and 89\.7% of its dates were right\./);
    expect(read.querySelector("p.note")).toBeNull();
    const [ahead] = read.querySelectorAll<HTMLDetailsElement>("details.mv");
    expect(ahead.open).toBe(false);
    await userEvent.click(ahead.querySelector("summary")!);
    expect(ahead.open).toBe(true);
    expect(ahead.querySelector("blockquote")).toHaveTextContent("must be filed by 5:00 p.m. ET on December 3, 2026");
    expect(within(ahead).getByRole("link", { name: "Federal Register, 6 Nov 2026" }))
      .toHaveAttribute("href", expect.stringContaining("federalregister.gov/documents/2026/11/09/2026-22764"));
    expect(read).not.toHaveTextContent("A model read other");                // nothing held for review on this one
  });

  it("names each rate's case in a row of cases, shows three until asked, and says where a document was held for review", async () => {
    stubApi(api([STRAIT], user0927));
    renderAt("/", BUYER);
    await screen.findByRole("region", { name: "Your measures" });
    const fence = rowOf(/Temporary Steel Fencing/);
    await open(fence);
    const read = within(fence).getByRole("group", { name: "Read by a model from its documents" });
    const rates = () => [...read.querySelectorAll("dd")[0].querySelectorAll("details.mv > summary")].map((s) => s.textContent);
    expect(rates()).toEqual(["Hebei Minmetals Co., Ltd.: 49.19% (countervailing duty, China)",
      "Shijiazhuang SD Company Ltd.: 178.97% (countervailing duty, China)",
      "non-examine companies that demonstrated eligibility for separate-rate status: 129.7% (antidumping duty, China)"]);
    await userEvent.click(within(read).getByRole("button", { name: "Show all 6" }));
    expect(rates()).toHaveLength(6);
    expect(rates()[4]).toBe("China-Wide Entity: 184.27% (antidumping duty, China)");
    expect(within(read).getByRole("button", { name: "How good a model's reading is" })).toHaveAccessibleDescription(
      /A model read other dates in one of its documents; the record's are shown\.$/);
    // the record's own rates stay where they were, apart from the model's
    expect(within(fence).getByRole("group", { name: "Where the measure stands" })).not.toHaveTextContent("184.27");
  });
});

