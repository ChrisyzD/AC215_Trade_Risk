import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { brought, casesText } from "../src/components/RecordAlerts";
import type { AlertMeasure, MatchingProfile, Profile, RecordAlert, RecordAlerts } from "../src/types";
import user1201 from "./fixtures/official-user-2026-12-01.json";
import { PROFILE, renderAt, stubApi } from "./helpers";

/** Alerts from the official record (PLAN_V2, step 5): the Alerts page starts from what the record gained for the
 *  reader's goods (a first document, a new step, a start date, a CBP message), each alert with its document and the
 *  news that followed; the duty cases' alerts are behind a link. */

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
const side = (over: Partial<AlertMeasure>): AlertMeasure => ({
  measure_id: "m", row: null, title: "A measure", instrument: "s232", instrument_label: "Section 232 (national security)", kind: null,
  countries: [], kinds: ["step"], step: null, stage_before: "proposal", stage: "proposal", ended: false, start_before: null, start: null, ...over,
});
function alert(over: Partial<RecordAlert> & { id: string; at: string }): RecordAlert {
  const m = side({ measure_id: over.id, title: over.title ?? "A measure", ...over } as Partial<AlertMeasure>);
  return {
    ...m, by_date: false, product: null, all_partners: false, rates: [], measures: [m], documents: [],
    match: { goods: "hs4", headings: ["8708"], lane: lane("MX") }, also: [],
    news: { reports: 0, sources_n: 0, storylines: [], latest: [] }, ...over,
  } as RecordAlert;
}

const TRAILERS = "Van-Type Trailers and Subassemblies Thereof";
const PRELIM = alert({
  id: "adcvd-a-201-869@1", at: "2026-08-03T12:45:19+00:00", kinds: ["step"], step: "preliminary", instrument: "adcvd",
  instrument_label: "Antidumping / countervailing duty", title: `${TRAILERS} (antidumping duty)`, product: TRAILERS, row: "adcvd-c-201-868",
  countries: ["CA", "MX"], also: [{ goods: "hs4", headings: ["8708"], lane: lane("CA") }],
  measures: [
    side({ measure_id: "adcvd-a-201-869", row: "adcvd-c-201-868", title: `${TRAILERS} from Mexico (antidumping duty)`, kind: "AD", countries: ["MX"], step: "preliminary", instrument: "adcvd" }),
    side({ measure_id: "adcvd-a-122-875", row: "adcvd-c-201-868", title: `${TRAILERS} from Canada (antidumping duty)`, kind: "AD", countries: ["CA"], step: "preliminary", instrument: "adcvd" }),
  ],
  documents: [
    { date: "2026-08-03", source: "federal_register", source_label: "Federal Register", stage: "proposal", url: "https://www.federalregister.gov/d/2026-14001", title: `${TRAILERS} From Mexico: Preliminary Affirmative Determination of Sales at Less Than Fair Value` },
    { date: "2026-08-03", source: "federal_register", source_label: "Federal Register", stage: "proposal", url: "https://www.federalregister.gov/d/2026-14002", title: `${TRAILERS} From Canada: Preliminary Affirmative Determination of Sales at Less Than Fair Value` },
  ],
});
const STARTED = alert({
  id: "s301-br@2", at: "2026-07-22T04:01:00+00:00", kinds: ["step"], step: "in_force", by_date: true, stage_before: "passed", stage: "in_force",
  start: "2026-07-22T04:01:00+00:00", instrument: "s301", instrument_label: "Section 301 (unfair practices)", row: "s301-br",
  title: "Brazil's Acts, Policies, and Practices Related to Digital Trade", countries: ["BR"],
  documents: [{ date: "2026-07-17", source: "federal_register", source_label: "Federal Register", stage: "passed", url: "https://www.federalregister.gov/d/2026-13000", title: "Notice of Action: Brazil's Acts, Policies, and Practices" }],
  news: { reports: 4, sources_n: 3, storylines: ["sl-br"], latest: [
    { id: "r9", title: "Brazil tariffs bite as Section 301 duties begin", source: "reuters.com", url: "https://example.com/r9", crawl_time: "2026-09-27 10:15:00+00:00" },
    { id: "r8", title: "Importers count the cost of the Brazil action", source: "joc.com", url: "https://example.com/r8", crawl_time: "2026-09-26 08:00:00+00:00" }] },
});
const MESSAGE = alert({
  id: "s232-steel@3", at: "2026-07-20T13:29:28+00:00", kinds: ["cbp"], stage_before: "in_force", stage: "in_force", title: null, row: "s232-steel",
  all_partners: true, match: { goods: "hs4_shared", headings: ["8708"], lane: lane("MX") },
  measures: [
    side({ measure_id: "s232-steel", row: "s232-steel", title: "Adjusting Imports of Steel Into the United States", kinds: ["cbp"], stage_before: "in_force", stage: "in_force" }),
    side({ measure_id: "s232-alu", row: null, title: "Adjusting Imports of Aluminum Into the United States", kinds: ["cbp"], stage_before: "in_force", stage: "in_force" }),
  ],
  documents: [{ date: "2026-07-20", source: "csms", source_label: "CBP (CSMS)", stage: "in_force", url: "https://content.govdelivery.com/x", title: "CSMS # 70000001 - Section 232 Steel and Aluminum Derivatives: Updated Guidance" }],
});
const FIRST = alert({
  id: "s122@4", at: "2026-07-10T00:40:00+00:00", kinds: ["first_document", "start_date"], stage_before: null, stage: "passed",
  start: "2026-07-24T04:01:00+00:00", instrument: "s122", instrument_label: "Section 122 (balance of payments)",
  title: "Imposing a Temporary Import Surcharge To Address Fundamental International Payments Problems", all_partners: true,
  match: { goods: "unstated", headings: [], lane: lane("MX") }, also: [{ goods: "unstated", headings: [], lane: lane("CA") }],
  documents: [{ date: "2026-07-10", source: "white_house", source_label: "White House", stage: "passed", url: "https://www.whitehouse.gov/y", title: "Imposing a Temporary Import Surcharge" }],
});

const served = (items: RecordAlert[], over: Partial<RecordAlerts> = {}): RecordAlerts => ({
  source: "official", built_at: "2026-12-05T22:33:32+00:00", as_of: "2026-09-27T23:45:00+00:00", from: "2026-07-05T23:45:00+00:00", weeks: 12,
  total: items.length, kinds: { first_document: 0, step: 0, start_date: 0, cbp: 0, goods: 0 }, quiet: 7, items, ...over,
});
const api = (data: RecordAlerts) => (m: string, p: string) => (p === "/v2/official/alerts" && m === "POST" ? data : undefined);
const rows = () => [...document.querySelectorAll<HTMLElement>("article.arow")];

describe("Alerts from the official record", () => {
  it("lists what the record gained for the reader's goods, the newest first, each with its document and the news since", async () => {
    const calls = stubApi(api(served([PRELIM, STARTED, MESSAGE, FIRST])));
    renderAt("/alerts", TRADER);
    expect(await screen.findByRole("heading", { level: 1, name: "Four changes in the official record on your goods." })).toBeInTheDocument();
    // the page says what an alert is in a line; what raises one waits behind the mark
    const lede = screen.getByText(/^In the 12 weeks to 27 Sep 2026\. Raised by an official document, never by the news\./);
    expect(within(lede).getByRole("button", { name: "What raises an alert" })).toHaveAccessibleDescription(
      /gets its first official document, takes a new step, gets or changes its start date, or CBP tells the trade/);
    // asked with the reader's trade, for the default span
    const asked = calls.find((c) => c.path === "/v2/official/alerts")!;
    expect([asked.body.matching.buys[0].label, asked.body.weeks]).toEqual(["auto parts", 12]);
    const [prelim, started, message, first] = rows();
    expect(rows()).toHaveLength(4);

    // cases on one product are one alert: the step in the case's own words, the cases, and both documents linked
    expect(prelim.querySelector(".status")).toHaveTextContent("Commerce's preliminary determination");
    expect(prelim.querySelector(".mrow-when")).toHaveTextContent("Mon3 Aug2026");
    expect(within(prelim).getByRole("heading", { level: 3 })).toHaveTextContent(`${TRAILERS} (antidumping duty)`);
    expect(prelim).toHaveTextContent("2 cases · Canada and Mexico");
    expect(prelim).toHaveTextContent("Antidumping duty on Mexico and Canada");
    // a match on the HS heading says the lane and no more: how it meets it is in the measure's own view
    expect(prelim.querySelector(".upd-you")).toHaveTextContent(/^On\s*your auto parts from Mexico and Canada$/);
    expect(within(prelim).getAllByRole("link", { name: /Preliminary Affirmative Determination/ }).map((a) => a.getAttribute("href"))).toEqual([
      "https://www.federalregister.gov/d/2026-14001", "https://www.federalregister.gov/d/2026-14002"]);
    // no report followed it: the row says nothing about news
    expect(within(prelim).queryByRole("group", { name: "News since" })).toBeNull();
    expect(prelim).not.toHaveTextContent(/No report/);
    // it is still among the reader's measures: the alert leads to its row on the first page
    expect(within(prelim).getByRole("link", { name: "Where it stands now, among your measures" })).toHaveAttribute("href", "/#upd-m:adcvd-c-201-868");

    // a start reached on its date has no document of its own: the one that states the date is linked, and the news since
    expect(started.querySelector(".status")).toHaveTextContent("In force: its start date was reached");
    expect(started.querySelector(".a-docs")).toHaveTextContent("States the date17 Jul 2026 · Federal Register · Notice of Action");
    const news = within(started).getByRole("group", { name: "News since" });
    expect(news).toHaveTextContent("News since4 reports from 3 sources");
    // how the reports were linked is behind the mark beside them
    expect(within(news).getByRole("button", { name: "How reports are linked to a measure" })).toHaveAccessibleDescription(
      /^Linked by rules, on what the reports themselves name: the measure, its legal basis, goods, a rate or a date\. Check the document before you act\.$/);
    expect(within(news).getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["Brazil tariffs bite as Section 301 duties begin", "https://example.com/r9"], ["Importers count the cost of the Brazil action", "https://example.com/r8"]]);

    // one CBP message about two of the reader's measures is one alert that names both
    expect(message.querySelector(".status")).toHaveTextContent("CBP message to the trade");
    expect(within(message).getByRole("heading", { level: 3 })).toHaveTextContent("2 of your measures");
    expect(within(message).getByRole("link", { name: "Adjusting Imports of Steel Into the United States" })).toHaveAttribute("href", "/#upd-m:s232-steel");
    // one that is no longer among the reader's measures opens in the record instead
    expect(within(message).getByRole("link", { name: "Adjusting Imports of Aluminum Into the United States" }).getAttribute("href")).toMatch(/^\/explore\?q=Adjusting/);
    expect(within(message).getByRole("link", { name: /^CSMS # 70000001/ })).toHaveAttribute("href", "https://content.govdelivery.com/x");
    expect(message.querySelector(".upd-you")).toHaveTextContent(/^On\s*your auto parts from Mexico$/);

    // a first document that also states a start: both are said, and a match that is not on an HS heading still says so
    expect(first.querySelector(".status")).toHaveTextContent("First official document");
    expect(first.querySelector(".upd-meta")).toHaveTextContent("Start date set: 24 Jul 2026");
    expect(first.querySelector(".upd-you")).toHaveTextContent(/^On\s*your auto parts from Mexico and Canada · its documents state no goods$/);
    expect(within(first).getByRole("link", { name: "Its timeline in the official record" }).getAttribute("href")).toMatch(/^\/explore\?q=/);

    // what raised nothing is counted; which kinds of document those are is behind its mark
    const quiet = screen.getByText(/^7 other documents on your measures in the same weeks raised no alert$/);
    expect(within(quiet).getByRole("button", { name: "What raises no alert" })).toHaveAccessibleDescription(/^A postponement, a hearing notice, a correction/);
    // the duty cases' alerts are behind a link
    expect(screen.getByRole("link", { name: "Alerts of the duty cases, to 2024" })).toHaveAttribute("href", "/alerts?list=duty");
  });

  it("asks again for another span of weeks", async () => {
    const calls = stubApi(api(served([PRELIM])));
    renderAt("/alerts", TRADER);
    const span = await screen.findByRole("group", { name: "How far back" });
    expect(within(span).getByRole("button", { name: "12 weeks" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(within(span).getByRole("button", { name: "52 weeks" }));
    await waitFor(() => expect(calls.filter((c) => c.path === "/v2/official/alerts").map((c) => c.body.weeks)).toEqual([12, 52]));
    expect(screen.getByRole("button", { name: "52 weeks" })).toHaveAttribute("aria-pressed", "true");
    expect(await screen.findByText(/^In the 52 weeks to/)).toBeInTheDocument();
  });

  it("says so when the record gained nothing for the reader, and when no record is served", async () => {
    stubApi(api(served([], { quiet: 3 })));
    const first = renderAt("/alerts", TRADER);
    expect(await screen.findByRole("heading", { level: 1, name: "No change in the official record on your goods." })).toBeInTheDocument();
    expect(screen.getByText(/^Nothing the record gained in these weeks/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Your measures" })).toHaveAttribute("href", "/");
    expect(screen.getByText(/^3 other documents on your measures/)).toBeInTheDocument();
    expect(rows()).toHaveLength(0);
    first.unmount();

    stubApi(api(served([], { source: "none", as_of: null, from: null, quiet: 0 })));
    renderAt("/alerts", TRADER);
    expect(await screen.findByRole("heading", { level: 1, name: "No official record is served here, so no alert can be raised." })).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "How far back" })).toBeNull();
    expect(screen.getByRole("link", { name: "Alerts of the duty cases, to 2024" })).toBeInTheDocument();
  });

  it("leaves what a model read off the alerts: an alert is raised by a document, and read whole", async () => {
    // the values a model read on the wooden fence cases, as the API sends them (tests/fixtures/official-user-2026-12-01.json)
    const read = user1201.in_process.items[0].read as RecordAlert["read"];
    stubApi(api(served([{ ...PRELIM, read }])));
    renderAt("/alerts", TRADER);
    const [row] = await waitFor(() => { const r = rows(); expect(r).toHaveLength(1); return r; });
    expect(row).toHaveTextContent("Commerce's preliminary determination");
    expect(document.body).not.toHaveTextContent(/Read by a model|scope rebuttal comments deadline/);
  });

  it("keeps the duty cases' alerts behind the link, as they were", async () => {
    const item = {
      id: "a1", week: "2023-08-28", kind: "step", what: "Preliminary duty set", when: "2023-08-30", measure: "c1", title: "Pressure washers from Vietnam",
      touches: "your pressure washers", number: null, action: { text: "ask your broker for the deposit rate", by: null }, line: "Before your order",
    };
    const calls = stubApi((m, p) => (p.startsWith("/v2/alerts") && m === "POST" ? { as_of: "2023-09-04", items: [item] } : undefined));
    renderAt("/alerts?list=duty");
    expect(await screen.findByRole("heading", { level: 1, name: "1 change worth acting on." })).toBeInTheDocument();
    expect(screen.getByText("Preliminary duty set (30 Aug 2023)")).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/v2/official/alerts")).toBe(false);
    expect(screen.getByRole("link", { name: "Alerts from the official record, 2025 on" })).toHaveAttribute("href", "/alerts");
  });
});

describe("what an alert brought, in words", () => {
  const base = { by_date: false, instrument: "s232", start: null, start_before: null, step: null } as const;
  it("names a case's step as the law does, and any other measure's as decided, in force or ended", () => {
    const step = (s: RecordAlert["step"], instrument = "adcvd", by_date = false) => brought({ ...base, kinds: ["step"], step: s, instrument, by_date })[0];
    expect([step("preliminary"), step("passed"), step("itc_final"), step("in_force"), step("ended")]).toEqual([
      "Commerce's preliminary determination", "Commerce's final determination", "USITC's final vote: affirmative", "Duty order published", "Case ended"]);
    expect([step("passed", "s232"), step("in_force", "s232"), step("in_force", "s232", true), step("ended", "s122", true)]).toEqual([
      "Decided", "In force", "In force: its start date was reached", "Ended: its end date was reached"]);
  });

  it("says a start date that was set, and one that moved with the date before", () => {
    expect(brought({ ...base, kinds: ["first_document", "start_date"], start: "2026-09-29T04:01:00+00:00" })).toEqual([
      "First official document", "Start date set: 29 Sep 2026"]);
    expect(brought({ ...base, kinds: ["start_date", "cbp", "goods"], start_before: "2026-08-19T04:01:00+00:00", start: "2026-10-22T04:01:00+00:00" })).toEqual([
      "Start moved from 19 Aug 2026 to 22 Oct 2026", "CBP message to the trade", "Now covers your goods"]);
  });

  it("groups an alert's cases by kind", () => {
    expect(casesText([{ kind: "CVD", countries: ["MX"] }, { kind: "AD", countries: ["MX"] }, { kind: "AD", countries: ["CA"] }])).toBe(
      "Countervailing duty on Mexico; antidumping duty on Mexico and Canada");
  });
});
