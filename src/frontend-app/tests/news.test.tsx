import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { country, fmtRange, named, stamp, topicText } from "../src/format";
import type { MatchingProfile, Profile } from "../src/types";
import brief from "./fixtures/brief-2023-09-04.json";
import cards from "./fixtures/cards-2026-09-27.json";
import { PROFILE, renderAt, stubApi } from "./helpers";

/** The news page and the box that leads to it, as docs/design/USER_RESEARCH.md sets them out: rows by legal standing,
 *  a status that is a property of the thread, facts with their dates, nothing claimed that the reports do not say. */

const READ: MatchingProfile = {
  method: "gemini", role: "both", home: "US",
  buys: [{ label: "auto parts", hs: ["8708"], from: ["MX", "CA"], use: "resale", from_text: "auto parts" }],
  sells: [{ label: "used machinery", hs: ["8479"], to: ["MX"], from_text: "used machinery" }],
  horizon: { date: "2026-12-29" }, horizon_from: "in a month", country_spans: { MX: "Mexico", CA: "Canada" }, notes: [],
  raw_text: "We import auto parts from Mexico and Canada and export used machinery to Mexico. Next order in a month.",
};
const TRADER: Profile = {
  ...PROFILE, raw_text: READ.raw_text, matching: READ, order: { date: "2026-12-29" },
  products: [{ label: "auto parts", hs: ["8708"] }], origins: [{ code: "MX", name: "Mexico" }, { code: "CA", name: "Canada" }],
};

function story(id: string, over: Record<string, unknown> = {}, line: Record<string, unknown> = {}) {
  const lead = {
    id, title: `Report ${id}`, source: "reuters.com", url: `https://example.com/${id}`, crawl_time: "2026-09-27 17:15:00+00:00",
    category: "policy", summary: "US import bans on select Canadian products take effect Tuesday.", stage: "passed",
    instrument: "import_barrier", implementers: ["US"], affected: ["CA"], products: "alcohol, dairy and motorcycles",
    hs_codes: ["2208"], effective_date: "2026-09-29", place: null, disruption_type: null,
  };
  return {
    ...lead, countries: ["CA", "US"], chokepoint: null, relevance: "direct", urgency: "high", touches: "",
    why: "The bans name auto parts; your parts from Canada would pay 50%.",
    match: { relevance: "direct", channel: "landed_cost", sign: "cost_up", goods: "hs4", reason: "",
      lane: { good: "auto parts", use: "resale", origin: "CA", dest: "US", side: "buy" } },
    also: [],
    storyline: {
      id: `sl-${id}`, reports: 16, sources: ["reuters.com"], sources_n: 12, events: [], first_seen: "2026-09-26 00:15:00+00:00",
      last_seen: "2026-09-27 17:15:00+00:00", as_of: "2026-09-27T23:45:00+00:00", stage: "in_force",
      topic: "tariffs and import limits by {US} on {CA}: alcohol, dairy and motorcycles",
      upcoming: { date: "2026-09-29", reports: 4 }, since: null, lead, questions: [],
      activity: { last24h: 6, prev24h: 10, series: [0, 1, 0, 2, 3, 1, 0, 2, 1, 3, 2, 1], step_hours: 4 }, ...line,
    },
    similar: [{ id: `${id}-b`, title: "New U.S. bans to take effect Tuesday", source: "globalnews.ca", url: "https://example.com/b", crawl_time: "2026-09-27 16:00:00+00:00" }],
    consider: ["Ask for quotes on auto parts from origins other than {CA}: new suppliers take weeks to qualify."],
    ...over,
  };
}

/** Three cards' storylines as POST /v2/stories sent them (Canada profile, the seed's 27 September): questions and official links. */
const CARDS = cards as Record<string, Record<string, any> & { questions: unknown[] }>;

const page = (items: unknown[]) => ({ days: ["20260926", "20260927"], stories: 974, checked: 24, method: "tuned", model: "m", failed: 0, source: "seed", as_of: "2026-09-27T23:45:00+00:00", items });
const none = { ...brief, changed: [], watching: [], settled: [] };
const api = (items: unknown[]) => (_m: string, p: string) => (p === "/v2/brief" ? none : p === "/v2/stories" ? page(items) : undefined);
const rows = () => [...screen.getByRole("region", { name: "From the news" }).querySelectorAll<HTMLElement>("details.upd")];

describe("format", () => {
  it("writes countries, API titles and time stamps the way the page shows them", () => {
    expect([country("US"), country("CA"), country("SA"), country("EU")]).toEqual(["the US", "Canada", "Saudi Arabia", "the EU"]);
    expect(named("other than {CA}")).toBe("other than Canada");
    expect(topicText("sanctions by {US} on {IR}")).toBe("Sanctions by the US on Iran");
    expect(stamp("2026-09-27 23:45:00+00:00")).toBe("27 Sep 2026, 23:45 UTC");       // always with the year
  });

  it("says a span of days with the month and the year once where the two days share them", () => {
    expect(fmtRange("2026-09-26", "2026-09-27")).toBe("26 to 27 Sep 2026");
    expect(fmtRange("2026-09-28", "2026-10-03")).toBe("28 Sep to 3 Oct 2026");
    expect(fmtRange("2026-12-30", "2027-01-02")).toBe("30 Dec 2026 to 2 Jan 2027");
    expect(fmtRange("2026-09-27", "2026-09-27")).toBe("27 Sep 2026");
  });
});

describe("Stating your trade", () => {
  it("reads the sentence as a trade, shows what it understood with the words it came from, and keeps it", async () => {
    const calls = stubApi((_m, p) => (p === "/v2/profile/read" ? READ : p === "/v2/brief" ? none : p === "/v2/stories" ? page([]) : undefined));
    renderAt("/", null);
    expect(screen.getByRole("heading", { name: "Tell us what you trade." })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Type your trade on the left first" })).toBeDisabled();
    expect(screen.getByText(/sent to our server and to a language model/)).toBeInTheDocument();      // what happens to the words
    await userEvent.type(screen.getByLabelText(/What do you buy or sell/), "auto parts ex MX/CA, used machinery to MX");
    const side = screen.getByRole("complementary", { name: "Your trade and what it shows" });
    expect(await within(side).findByText("You import and export", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(side).toHaveTextContent("auto parts · HS 8708from Mexico and Canada");
    expect(side).toHaveTextContent("used machinery · HS 8479to Mexico");
    expect(side).toHaveTextContent("29 Dec 2026 · you wrote “in a month”");
    // how to put a wrong reading right is said; how the trade is read waits behind the mark
    expect(within(side).getByText(/^Something wrong\? Change your sentence, or press × to drop an item\.$/)).toBeInTheDocument();
    expect(within(side).getByRole("button", { name: "How your trade is read" })).toHaveAccessibleDescription(
      /^HS codes are our reading of your words, not a classification\.\s*Ports, sea lanes and delivery terms you name/);
    await userEvent.click(within(side).getByRole("button", { name: "Remove used machinery" }));   // drop one, and take it back
    expect(side).not.toHaveTextContent("You sell");
    await userEvent.click(within(side).getByRole("button", { name: "Undo" }));
    expect(side).toHaveTextContent("You sell");
    await userEvent.click(within(side).getByRole("button", { name: "Show what affects my trade" }));
    await waitFor(() => expect(calls.find((c) => c.path === "/v2/stories")?.body.matching).toMatchObject({ role: "both", home: "US" }));
    const saved = JSON.parse(localStorage.getItem("trw.profile.v2")!);
    expect(saved.matching.sells[0].label).toBe("used machinery");
    expect(saved.origins.map((o: { code: string }) => o.code)).toEqual(["MX", "CA"]);
  });

  it("says so when it cannot read a trade, and does not let the reader continue", async () => {
    stubApi((_m, p) => (p === "/v2/profile/read" ? { ...READ, role: "importer", buys: [], sells: [] } : undefined));
    renderAt("/", null);
    await userEvent.type(screen.getByLabelText(/What do you buy or sell/), "asdf");
    const side = screen.getByRole("complementary", { name: "Your trade and what it shows" });
    expect(await within(side).findByText(/We could not read a trade in that/, {}, { timeout: 3000 })).toBeInTheDocument();
    expect(side).not.toHaveTextContent("You import");
    expect(within(side).getByRole("button", { name: "Type your trade on the left first" })).toBeDisabled();
  });

  it("says how to use it and offers businesses to start from; one click fills the box", async () => {
    stubApi((_m, p) => (p === "/v2/profile/read" ? READ : undefined));
    renderAt("/", null);
    const how = screen.getByRole("region", { name: "How to use" });
    expect(within(how).getAllByRole("listitem").slice(0, 3).map((li) => li.textContent)).toEqual([
      expect.stringMatching(/^Describe your business/), expect.stringMatching(/^Check what we understood/), expect.stringMatching(/^See what affects you/)]);
    const list = within(how).getByRole("list", { name: "Preset businesses" });
    expect(within(list).getAllByRole("button")).toHaveLength(4);
    await userEvent.click(within(list).getByRole("button", { name: /Energy importer, Japan/ }));
    expect(screen.getByLabelText(/What do you buy or sell/)).toHaveValue("We import LNG and crude oil from Qatar and Saudi Arabia into Japan.");
    expect(screen.queryByRole("region", { name: "How to use" })).not.toBeInTheDocument();   // out of the way once there is text
  });
});

describe("The news page", () => {
  it("leads with the count by legal standing, and a row says what it is, what it does to the reader and when", async () => {
    stubApi(api([story("s1")]));
    renderAt("/", TRADER);
    expect(await screen.findByRole("heading", { name: "One update affects your trade." })).toBeInTheDocument();
    const tiers = screen.getByRole("navigation", { name: "Updates by standing" });        // the page as counts, strongest first
    expect(within(tiers).getByRole("link", { name: "1 In effect or under way" })).toHaveAttribute("href", "#tier-now");
    expect(within(tiers).getAllByRole("link")).toHaveLength(1);                           // a standing with no update has no pill
    expect(tiers).not.toHaveTextContent("Proposed or in talks");
    // what was read, in a few words (a saved sample's days are on the pill above the headline)
    expect(document.querySelector(".news-read")).toHaveTextContent(/^Checked 974 trade reports\.$/);
    expect(screen.getByText(/you buy/).closest("p")).toHaveTextContent("Your trade: you buy auto parts from Mexico and Canada; you sell used machinery to Mexico · next order or shipment 29 Dec 2026");
    const group = screen.getByRole("region", { name: "In effect or under way" });
    const row = group.querySelector<HTMLElement>("details.upd")!;
    // in force already, with a further change dated ahead: both are said, and the date is set against the next order
    expect(row).toHaveTextContent("In force; more from 29 Sep 2026");
    expect(within(row).getByRole("heading", { level: 3 })).toHaveTextContent("Tariffs and import limits by the US on Canada: alcohol, dairy and motorcycles");
    expect(row).toHaveTextContent("AffectsAuto parts from Canada: could cost more to import, or be restricted");
    expect(row).toHaveTextContent("EffectiveFrom 29 Sep 2026, before your next order (29 Dec 2026)");
    expect(row).toHaveTextContent("Reports16 from 12 sources");
    // the closed row holds no more than that: the newest headline and how it was matched are in the detail
    expect(row.querySelector("dl.facts")).toHaveTextContent(/^Last report27 Sep 2026EffectiveFrom 29 Sep 2026, before your next order \(29 Dec 2026\)Reports16 from 12 sources.*last 2 days$/);
    // under who reports it, how fast: a small graph of the last two days, newest on the right
    const pace = within(row.querySelector<HTMLElement>("dl.facts")!).getByRole("img", { name: "Reports over the last two days, oldest first: 0, 1, 0, 2, 3, 1, 0, 2, 1, 3, 2, 1" });
    expect(pace.querySelectorAll("rect")).toHaveLength(12);
    expect(pace.querySelectorAll("rect.new")).toHaveLength(6);
    expect(row.querySelector(".upd-latest")).toBeNull();
    expect(row.querySelector("summary")).not.toHaveTextContent(/Matched|not stated/);
  });

  it("opens in place: labelled facts, why with its basis, what to check in words, the reports newest first", async () => {
    stubApi(api([story("s1")]));
    renderAt("/", TRADER);
    await screen.findByRole("heading", { name: "One update affects your trade." });
    const row = rows()[0];
    await userEvent.click(within(row).getByText("Details and reports"));
    const facts = within(row).getByRole("heading", { name: "Key facts, as reported" }).closest("section")!;
    expect(facts).toHaveTextContent("Applied bythe US");
    expect(facts).toHaveTextContent("Applies toCanada");
    expect(within(facts).getByText("Goods mentioned").nextElementSibling).toHaveTextContent(/^alcohol, dairy and motorcycles \(HS 2208\)$/);
    expect(facts).toHaveTextContent("Dates stated29 Sep 2026, in 4 of 16 reports");
    // whose words the facts are, and what they do not settle: behind the heading's mark, said once
    expect(within(facts).getByRole("button", { name: "Where these facts come from" })).toHaveAccessibleDescription(
      "Read from news reports, not from an official notice: the countries and the goods are as the reports word them, not the legal scope. "
      + "Whether goods already in transit are covered is not read from them: check the reports and ask your broker.");
    expect(facts.querySelector("p.note")).toBeNull();
    const why = within(row).getByRole("heading", { name: "Why you are shown this" }).closest("section")!;
    expect(why.querySelector("p")).toHaveTextContent(/^The bans name auto parts; your parts from Canada would pay 50%\.$/);
    // how it was matched is behind the mark, not small print under the sentence
    expect(within(why).getByRole("button", { name: "How this was matched to your trade" })).toHaveAccessibleDescription(
      /^Matched to your auto parts from Canada on the same HS heading, in the report “Report s1” \(reuters\.com\)\. The sentence here is written by a model from that report\.$/);
    expect(within(row).getByText("Ask for quotes on auto parts from origins other than Canada: new suppliers take weeks to qualify.")).toBeInTheDocument();
    const reports = within(row).getByText(/^Reports, newest first/).parentElement!;
    expect(within(reports).getAllByRole("link").map((a) => a.textContent)).toEqual(["Report s1", "New U.S. bans to take effect Tuesday"]);
    expect(reports).toHaveTextContent("reuters.com · wire, business or trade press");
  });

  it("does not print the model's sentence where the report does not name the reader's goods, and files it apart", async () => {
    const loose = story("s2", { match: { relevance: "direct", channel: "landed_cost", sign: "cost_up", goods: "hs2", reason: "",
      lane: { good: "auto parts", use: "resale", origin: "CA", dest: "US", side: "buy" } }, why: "This directly raises the duty on your auto parts." });
    stubApi(api([loose]));
    renderAt("/", TRADER);
    // nothing names the reader's goods, so the headline does not say "affects"
    expect(await screen.findByRole("heading", { name: "Nothing confirmed on your goods or routes. One to watch." })).toBeInTheDocument();
    const group = screen.getByRole("region", { name: "Possibly related: your goods are not named" });
    expect(group).toHaveTextContent("Your goods are not named; the reports name other goods in the same HS chapter");
    await userEvent.click(within(group).getByText("Details and reports"));
    expect(group).not.toHaveTextContent("This directly raises the duty");
    // and the advice is in proportion: confirm scope, not the importer's full checklist
    expect(group).toHaveTextContent("Ask your broker whether the measure covers auto parts from Canada before you change any order");
    expect(group).not.toHaveTextContent("Ask for quotes on auto parts");
    expect(group).toHaveTextContent("If it does cover auto parts from Canada: could cost more to import, or be restricted. Check the goods in the reports.");
  });

  it("takes where it stands from the official record when a measure is linked, and says so when none is", async () => {
    const doc = (date: string, title: string, url: string) => ({ date, source_label: "Federal Register", title, url, stage: "passed" });
    const measure = {
      measure_id: "s338-wh-2026-09-excluding", title: "Excluding Certain Canadian Products From Importation Into the United States",
      instrument: "s338", instrument_label: "Section 338 (discrimination)", countries: ["CA"], all_partners: false,
      stage: "passed", status: "active", in_force_evidence: null, passed_at: "2026-09-08T21:00:00+00:00",
      effective_at: "2026-09-29T04:01:00+00:00", ended_at: null, next_date: "2026-09-29T04:01:00+00:00",
      next_date_kind: "scheduled_effective", n_documents: 2, as_of: "2026-09-27T23:45:00+00:00", score: 9.5, support: 4,
      reasons: ["legal basis named"],
      documents: [doc("2026-09-11", "Excluding Certain Canadian Products From Importation", "https://www.federalregister.gov/d/2026-18100"),
        doc("2026-09-08", "Excluding Certain Canadian Products (signed)", "https://www.whitehouse.gov/x")],
    };
    const linked = story("o1", {}, { stage: "passed", stage_source: "official", reported_stage: "in_force",
      official: { links: [measure], more: 2, record_built_at: "2026-12-02T02:49:34+00:00" } });
    const bare = story("o2", { title: "Report o2" }, { stage: "proposal", stage_source: "reports", reported_stage: "proposal",
      topic: "export limits by {US}: diesel", official: { links: [], more: 0, record_built_at: "2026-12-02T02:49:34+00:00" },
      history: { k: 10, n: 117, window_days: 90, cell: "q1|all|90", similar: "past groups of reports about US measures of any kind that had no official document" } });
    // the reports' own date ahead is said the same way, with no official document behind it
    const dated = story("o3", { title: "Report o3" }, { stage: "passed", topic: "tariffs by {US} on {CA}: lumber" });
    stubApi(api([linked, bare, dated]));
    renderAt("/", TRADER);
    await waitFor(() => expect(rows()).toHaveLength(2));
    const [a, c] = rows();             // by standing: decided, the record's and then the reports'
    expect(c.querySelector(".upd-meta")).toHaveTextContent("Adopted; starts 29 Sep 2026");
    // the reports say in force; the record says decided, starting on the 29th: the record decides, and the card
    // leads with it and with its newest document
    // a start still ahead is a start, never "in force from"
    expect(a.querySelector(".upd-meta")!.firstElementChild).toHaveTextContent("Official: decided; starts 29 Sep 2026");
    expect(a).not.toHaveTextContent("in force from");
    expect(a.querySelector(".upd-official")).toHaveTextContent("Official document11 Sep 2026 · Federal Register · Excluding Certain Canadian Products From Importation");
    await userEvent.click(within(a).getByText("Details and reports"));
    expect(within(a).getByRole("group", { name: "Where it stands" })).toHaveTextContent("Where it stands · from the official record");
    const off = within(a).getByRole("heading", { name: "Official record" }).closest("section")!;
    expect(within(off).getByRole("button", { name: "How reports are linked to the record" })).toHaveAccessibleDescription(/^Linked by rules, on what the reports themselves name: the measure, its legal basis, goods, a rate or a date\. Check the documents before you act\.$/);
    expect(a.querySelector(".upd-detail")!.firstElementChild).toBe(off);          // before why, facts and reports
    expect(off).toHaveTextContent("Section 338 (discrimination)");
    expect(off).toHaveTextContent("Decided 8 Sep 2026; starts 29 Sep 2026");
    expect(off).toHaveTextContent("Next: duties start 29 Sep 2026");
    expect(within(off).getByRole("link", { name: "Excluding Certain Canadian Products From Importation" }))
      .toHaveAttribute("href", "https://www.federalregister.gov/d/2026-18100");
    expect(off).toHaveTextContent("These reports also point to 2 more official measures.");
    // a US measure with no official document is not in the list: it is under "Unconfirmed news", closed until asked for
    const unconfirmed = document.querySelector<HTMLDetailsElement>("details.unconfirmed")!;
    expect(unconfirmed.open).toBe(false);
    expect(unconfirmed.querySelector("details.upd")).toBeNull();
    expect(unconfirmed.querySelector(".section-head")).toHaveTextContent(/^Unconfirmed news1Reports of a US measure with no official document yet\.$/);
    expect(unconfirmed.querySelector("summary .unc-past-said")).toHaveTextContent(/^10 of 117 reports like these got an official document within 90 days\./);
    await userEvent.click(within(unconfirmed).getByRole("heading", { name: "Unconfirmed news" }));
    expect(unconfirmed.open).toBe(true);
    const b = unconfirmed.querySelector<HTMLElement>("details.upd")!;
    // no official document: the group's name says so, once; the row leads with the reports' stage, said to be theirs
    expect(b.querySelector(".upd-meta")!.firstElementChild).toHaveTextContent("Reports say: proposed");
    expect(b.querySelector(".upd-meta")).not.toHaveTextContent("No official document yet");
    expect(b.querySelector(".upd-official")).toBeNull();
    // how often reports like it got an official document is the group's line and the detail's: not on every row
    expect(b.querySelector("dl.facts")).not.toHaveTextContent("Official document within");
    expect(b.querySelector("dl.facts")).not.toHaveTextContent("%");
    await userEvent.click(within(b).getByText("Details and reports"));
    const none = within(b).getByRole("heading", { name: "Official record" }).closest("section")!;
    expect(b.querySelector(".upd-detail")!.firstElementChild).toBe(none);
    expect(none.querySelector(".tile > p")).toHaveTextContent(/^No official document yet: the reports say it is proposed\.$/);
    expect(within(none).getByRole("button", { name: "Where we looked" })).toHaveAccessibleDescription(
      "Nothing from the Federal Register, the White House, USTR, CBP or the USITC is linked to these reports.");
    // in place of a forecast: counts, no percentage; what they are counted on is behind the mark
    expect(none.querySelector(".history .semibold")).toHaveTextContent(/^10 of 117 reports like this got an official document within 90 days\.$/);
    expect(within(none).getByRole("button", { name: "How this is counted" })).toHaveAccessibleDescription(
      "Counted on past groups of reports about US measures of any kind that had no official document.");
    expect(none).not.toHaveTextContent("%");
    expect(none.querySelectorAll(".tally i")).toHaveLength(117);
    expect(none.querySelectorAll(".tally i.happened")).toHaveLength(10);
    expect(within(b).queryByRole("group", { name: "What may happen next" })).toBeNull();
  });

  it("offers to check the report a card stands for on /verify, on threads about a US measure only", async () => {
    const measure = {
      measure_id: "s338-x", title: "Excluding Certain Canadian Products From Importation Into the United States", instrument: "s338",
      instrument_label: "Section 338 (discrimination)", countries: ["CA"], all_partners: false, stage: "passed", status: "active",
      in_force_evidence: null, passed_at: "2026-09-08T21:00:00+00:00", effective_at: "2026-09-29T04:01:00+00:00", ended_at: null,
      next_date: null, next_date_kind: null, n_documents: 0, as_of: "2026-09-27T23:45:00+00:00", score: 9.5, support: 4, reasons: [], documents: [],
    };
    const rec = { links: [measure], more: 0, record_built_at: "2026-12-02T02:49:34+00:00" };
    const lead = (id: string, over: Record<string, unknown> = {}) => ({ ...(story(id).storyline.lead as Record<string, unknown>), ...over });
    // the card stands for its lead report: that is the one checked
    const a = story("k1", {}, { official: rec, topic: "tariffs by {US} on {CA}: whey", lead: lead("k1-lead") });
    // a lead our pipeline read as another government's: the report matched to the reader is checked instead
    const b = story("k2", {}, { official: rec, topic: "tariffs by {US} on {CA}: lumber", lead: lead("k2-lead", { implementers: ["CA"] }) });
    // a thread the official record does not cover: nothing to check there
    const c = story("k3", {}, { topic: "tariffs by {US} on {CA}: maple syrup" });
    stubApi(api([a, b, c]));
    renderAt("/", TRADER);
    await waitFor(() => expect(rows()).toHaveLength(3));
    const card = (topic: string) => rows().find((r) => r.querySelector(".upd-title")?.textContent?.endsWith(topic))!;
    for (const [topic, id] of [["whey", "k1-lead"], ["lumber", "k2"]]) {
      await userEvent.click(within(card(topic)).getByText("Details and reports"));
      const foot = card(topic).querySelector<HTMLElement>(".upd-foot")!;
      expect(within(foot).getByRole("link", { name: "Check this report" })).toHaveAttribute("href", `/verify?report=${id}`);
    }
    await userEvent.click(within(card("maple syrup")).getByText("Details and reports"));
    expect(within(card("maple syrup")).queryByRole("link", { name: "Check this report" })).toBeNull();
  });

  it("keeps a single report apart, marked unconfirmed, with one thing to do: find a second source", async () => {
    const one = story("s3", { consider: ["This rests on a single report. Look for a second source, or ask your broker or forwarder, before you act."] },
      { reports: 1, sources_n: 1, upcoming: null });
    stubApi(api([one]));
    renderAt("/", TRADER);
    const group = await screen.findByRole("region", { name: "Reported once, not confirmed" });
    expect(group).toHaveTextContent("Reported once, not confirmed1Wait for a second source before acting");
    expect(group).toHaveTextContent("One report says: in force");                      // what one report claims, said quietly
    // the group's name says it is unconfirmed: the row adds who printed it, not a second chip
    expect(within(group).queryByText("Single report, unconfirmed")).toBeNull();
    expect(group.querySelector("dl.facts")).toHaveTextContent("Reports1, from reuters.com");
    expect(group.querySelector("details.folded")).toBeNull();                          // a short group is open as ever
    expect(within(group).queryByRole("group", { name: "Where it stands" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "In effect or under way" })).not.toBeInTheDocument();
  });

  it("calls talks talks, gives them no date and no estimate", async () => {
    const talks = story("s4", {}, { stage: "proposal", upcoming: null, topic: "USMCA review ({MX} and {US})",
      lead: { ...story("x").storyline.lead, instrument: "trade_agreement", stage: "proposal", summary: "The US and Mexico hold the fourth round of USMCA review talks." } });
    stubApi(api([talks]));
    renderAt("/", TRADER);
    const group = await screen.findByRole("region", { name: "Proposed or in talks" });
    expect(group).toHaveTextContent("In talks");
    expect(within(group).getByRole("heading", { level: 3 })).toHaveTextContent("USMCA review (Mexico and the US)");
    expect(group).not.toHaveTextContent("Effective");
    expect(group).not.toHaveTextContent("Next step");
  });

  it("says an agreement with no official document is in talks, as its status does, never proposed", async () => {
    const talks = story("s6", {}, { stage: "proposal", stage_source: "reports", reported_stage: "proposal", upcoming: null,
      topic: "USMCA review ({MX} and {US})", official: { links: [], more: 0, record_built_at: "2026-12-02T02:49:34+00:00" },
      lead: { ...story("x").storyline.lead, instrument: "trade_agreement", stage: "proposal", summary: "The US and Mexico hold the fourth round of USMCA review talks." } });
    stubApi(api([talks]));
    renderAt("/", TRADER);
    await waitFor(() => expect(document.querySelector("details.unconfirmed")).not.toBeNull());
    const unconfirmed = document.querySelector<HTMLDetailsElement>("details.unconfirmed")!;
    await userEvent.click(within(unconfirmed).getByRole("heading", { name: "Unconfirmed news" }));
    const row = unconfirmed.querySelector<HTMLElement>("details.upd")!;
    expect(row.querySelector(".upd-meta")!.firstElementChild).toHaveTextContent("Reports say: in talks");
    await userEvent.click(within(row).getByText("Details and reports"));
    expect(row.querySelector(".official.none .tile > p")).toHaveTextContent(/^No official document yet: the reports say it is in talks\.$/);
  });

  it("forecasts one thing, duties collected by a date, said as a count of past measures, and no other question's percentage", async () => {
    // the Canada Section 338 card as the API sent it: three measures, each rated at 8 weeks and too few at 12
    const s338 = CARDS["20260927171500-92"];
    const other = (question: string, window_days: number, p: number, text: string) => ({
      question, window_days, p, text, by: "2026-12-26T23:45:00+00:00", k: 3, n: 9, m: 9, word: "Unlikely", few: true,
      issued_at: "2026-09-27T23:45:00+00:00", due: "2026-12-26T23:45:00+00:00", cell: "c", measure_id: null, measure_title: null,
      baselines: {}, similar: "s", step: null, said: null, enough: true, priced_by: "base_rate",
    });
    const early = story("s5", {}, { ...s338, upcoming: null, questions: [...s338.questions,
      other("q3_rate", 0, 0.33, "A rate lower than the announced 50%"), other("q3_date", 0, 0.4, "Takes effect later than the announced 1 Dec 2026")] });
    // only reported: the API still sends Q1's windows, and none is shown
    const talk = story("s6", { title: "Report s6" }, { stage: "proposal", upcoming: null, topic: "tariffs by {US} on {CA}: lumber", questions: [
      other("q1", 30, 0.05, "An official document within 30 days"), other("q1", 90, 0.09, "An official document within 90 days")] });
    stubApi(api([early, talk]));
    renderAt("/", TRADER);
    const card = (await screen.findAllByText("Report s5"))[0].closest<HTMLElement>("details.upd")!;
    // the closed row: the nearest window with a rate, its word and percentage, no count beside it
    expect(card.querySelector("dl.facts")).toHaveTextContent("Duties collected by 22 Nov 2026Very likely, 99%");
    expect(card).not.toHaveTextContent("similar came true");
    await userEvent.click(within(card).getByText("Details and reports"));
    const next = within(card).getByRole("group", { name: "What may happen next" });
    const [w8, w12] = within(next).getAllByRole("listitem");
    // each window on its own step (a start within 8 weeks is not one within 12), then the sentence about past measures
    expect(w8).toHaveTextContent("Duties collected by 22 Nov 2026: very likely, 99%"
      + "This stepOther presidential action decided, not yet in force, its start set within the 8 weeks"
      + "12 measures have stood at this step since 2025; in 38 of their 38 weeks there, the measure was in force within 8 weeks.");
    expect(w8.querySelector(".meter")).not.toBeNull();
    // no rate at 12 weeks: the sentence alone, and neither a percentage nor its counts
    expect(w12).toHaveTextContent("No rateDuties collected by 20 Dec 2026This stepOther presidential action decided, not yet in force, its start "
      + "set within the 12 weeks9 measures have stood at this step since 2025: too few to give a rate (at least 10 are needed).");
    expect(w12).not.toHaveTextContent(/%|29 of 29/);
    expect(w12.querySelector(".meter")).toBeNull();
    // the three measures read the same: said once
    expect(next).toHaveTextContent("The same for each of the 3 linked measures not yet in force.");
    expect(within(next).getAllByRole("list")).toHaveLength(1);
    expect(within(next).getByRole("button", { name: "How this is counted" })).toHaveAccessibleDescription(
      /A past rate, not a model of this measure; none is given where fewer than 10 measures stood at the step\.$/);
    expect(within(next).queryByRole("link")).toBeNull();                      // no track record to point to
    expect(card).not.toHaveTextContent("lower than the announced");           // Q3: off the card
    expect(card).not.toHaveTextContent("later than the announced");
    const quiet = (await screen.findAllByText("Report s6"))[0].closest<HTMLElement>("details.upd")!;
    await userEvent.click(within(quiet).getByText("Details and reports"));
    expect(quiet).not.toHaveTextContent("An official document within");       // Q1: off the card
    expect(quiet).not.toHaveTextContent(/Unlikely|similar came true/);
    expect(within(quiet).queryByRole("group", { name: "What may happen next" })).toBeNull();
  });

  it("shows a measure without a rate in either window by its sentence alone, said once for both windows", async () => {
    const chile = CARDS["20260926064500-307"];        // a Section 201 safeguard proposed: 2 past measures at its step
    stubApi(api([story("s7", {}, { ...chile, upcoming: null })]));
    renderAt("/", TRADER);
    const card = (await screen.findAllByText("Report s7"))[0].closest<HTMLElement>("details.upd")!;
    expect(card.querySelector("dl.facts")).not.toHaveTextContent(/%/);
    await userEvent.click(within(card).getByText("Details and reports"));
    const next = within(card).getByRole("group", { name: "What may happen next" });
    expect(next.querySelector(".q2-step")).toHaveTextContent("This stepSection 201 safeguard proposed, no start set");
    const items = within(next).getAllByRole("listitem");
    expect(items).toHaveLength(1);
    expect(items[0]).toHaveTextContent("Duties collected by 22 Nov 2026 or 20 Dec 2026"
      + "2 measures have stood at this step since 2025: too few to give a rate (at least 10 are needed).");
    expect(next).not.toHaveTextContent(/No rate|\d+%|6 of 50|10 of 46/);
    expect(next.querySelector(".meter")).toBeNull();
  });

  it("gives a measure rated in both windows one step, and the card says when its official dates passed", async () => {
    const coal = CARDS["20260927193000-492"];         // linked to the Section 232 investigation of anthracite coal
    stubApi(api([story("s8", {}, { ...coal, upcoming: null })]));
    renderAt("/", TRADER);
    const card = (await screen.findAllByText("Report s8"))[0].closest<HTMLElement>("details.upd")!;
    expect(card.querySelector("dl.facts")).toHaveTextContent("In force by 22 Nov 2026Very unlikely, 6%");
    await userEvent.click(within(card).getByText("Details and reports"));
    expect(card.querySelector(".official-measure")).toHaveTextContent("Date passed: 21 Jul 2026, comments closed: no document since.");
    const next = within(card).getByRole("group", { name: "What may happen next" });
    expect(next.querySelectorAll(".q2-step")).toHaveLength(1);
    expect(next.querySelector(".q2-step")).toHaveTextContent("This stepSection 232 measure proposed, no start set");
    const [w8, w12] = within(next).getAllByRole("listitem");
    expect(w8).toHaveTextContent("In force by 22 Nov 2026: very unlikely, 6%"
      + "13 measures have stood at this step since 2025; in 33 of their 559 weeks there, the measure was in force within 8 weeks.");
    expect(w12).toHaveTextContent("In force by 20 Dec 2026: very unlikely, 10%"
      + "13 measures have stood at this step since 2025; in 53 of their 543 weeks there, the measure was in force within 12 weeks.");
    expect(next).not.toHaveTextContent("The same for each");
  });

  it("treats a disruption on the route as touching whatever moves through it, and gives it no likelihood", async () => {
    const strait = story("s6", { match: { relevance: "direct", channel: "route", sign: "delay_and_freight", goods: "sector", reason: "",
      lane: { good: "motor oil", use: "", origin: "SA", dest: "US", side: "buy" } } }, { stage: "ongoing", upcoming: null, reports: 338, sources_n: 181,
      topic: "Strait of Hormuz: attacks on shipping", lead: { ...story("x").storyline.lead, category: "disruption", stage: "ongoing", instrument: null, place: "Strait of Hormuz", disruption_type: "shipping_attack", summary: "Attacks continue in the strait." } });
    stubApi(api([strait]));
    renderAt("/", TRADER);
    const group = await screen.findByRole("region", { name: "In effect or under way" });
    expect(group).toHaveTextContent("Ongoing");
    expect(group).toHaveTextContent("AffectsMotor oil from Saudi Arabia: transit could be slower and freight could cost more");
    expect(group).not.toHaveTextContent("Your goods are not named");
    expect(group).toHaveTextContent("Reports338 from 181 sources");
    expect(group).not.toHaveTextContent("Next step");
  });

  it("on a route: says no duty or control was found, ties it to the next shipment, cites the trade press, and does not call one report resolved", async () => {
    const route = { relevance: "direct", channel: "route", sign: "delay_and_freight", goods: "sector", reason: "", lane: { good: "motor oil", use: "", origin: "SA", dest: "US", side: "buy" } };
    const ship = { ...story("x").storyline.lead, category: "disruption", instrument: null, disruption_type: "shipping_attack" };
    const strait = story("s8", { title: "Food insecurity grows", source: "blog.example", match: route,
      similar: [{ id: "a", title: "A reprint", source: "blog.example", url: "https://example.com/a", crawl_time: "2026-09-27 17:00:00+00:00" },
        { id: "b", title: "Attacks on the port", source: "marinelink.com", url: "https://example.com/b", crawl_time: "2026-09-27 09:00:00+00:00" }] },
    { stage: "ongoing", upcoming: null, topic: "Red Sea and Bab el-Mandeb: attacks on shipping", lead: { ...ship, id: "lead8", stage: "ongoing", source: "blog.example" } });
    const sunk = story("s9", { match: route }, { stage: "resolved", upcoming: null, reports: 1, distinct: 1, sources_n: 1, topic: "Off Egypt's coast (near the Suez Canal route): attacks on shipping", lead: { ...ship, stage: "resolved" } });
    stubApi(api([strait, sunk]));
    let copied = "";
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: (t: string) => { copied = t; return Promise.resolve(); } } });
    renderAt("/", TRADER);
    const news = await screen.findByRole("region", { name: "From the news" });
    await waitFor(() => expect(news).toHaveTextContent("No report of a duty, quota, ban or control that reaches your goods."));
    expect(news).not.toHaveTextContent("Matched on");
    const once = screen.getByRole("region", { name: "Reported once, not confirmed" });
    expect(once).toHaveTextContent("One report");
    expect(once).not.toHaveTextContent("One report says");
    expect(once).toHaveTextContent("ConcernsMotor oil from Saudi Arabia");
    expect(once).not.toHaveTextContent("Resolved");
    expect(once).not.toHaveTextContent("transit could be slower");
    await userEvent.click(screen.getByRole("button", { name: "Copy all as text" }));
    expect(copied).toContain("Your next shipment (29 Dec 2026) is 13 weeks away, and this can change by then: ask again before you book.");
    expect(copied.indexOf("marinelink.com · Attacks on the port")).toBeLessThan(copied.indexOf("blog.example · A reprint"));
    expect(copied).toContain("One report places it on the sea route of your motor oil from Saudi Arabia. It is not confirmed");
  });

  it("folds an update marked not relevant to one line with an undo, and remembers it", async () => {
    const calls = stubApi((m, p) => (p === "/v2/stories/feedback" ? {} : api([story("s1"), story("s7", {}, { topic: "sanctions by {US} on {IR}" })])(m, p)));
    const first = renderAt("/", TRADER);
    await screen.findByRole("heading", { name: "Two updates affect your trade." });
    await userEvent.click(within(rows()[0]).getByText("Details and reports"));
    await userEvent.click(within(rows()[0]).getByRole("button", { name: "Not relevant" }));
    expect(calls.find((c) => c.path === "/v2/stories/feedback")?.body).toMatchObject({ story_id: "s1", verdict: "not_relevant", matching: { home: "US" } });
    expect(screen.getByRole("heading", { name: "One update affects your trade." })).toBeInTheDocument();
    expect(screen.getByText(/^Hidden as not relevant: Tariffs and import limits by the US on Canada/)).toBeInTheDocument();
    first.unmount();
    renderAt("/", TRADER);                                                           // still folded after a reload
    expect(await screen.findByText(/^Hidden as not relevant/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(screen.getByRole("heading", { name: "Two updates affect your trade." })).toBeInTheDocument();
  });

  it("names the lanes it checked and found nothing for, and copies the page as text a broker could be sent", async () => {
    let copied = "";
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: async (t: string) => { copied = t; } } });
    stubApi(api([story("s1")]));
    renderAt("/", TRADER);
    const lanes = await screen.findByRole("region", { name: "Your lanes" });
    // the index of the lanes is closed until asked for: its line says how many, and how many of them carry anything
    expect(within(lanes).queryByRole("table")).toBeNull();
    expect(lanes.querySelector("summary")).toHaveTextContent(/^Your lanes3\s*1 with updates, 2 with nothing found/);
    expect(within(lanes).getByRole("button", { name: "How the lanes were checked" })).toHaveAccessibleDescription(
      /^24 groups of reports touch your lanes; we read all 24\. Of those, 1 is on this page\.\s*Sea lanes, ports and delivery terms you name are not used yet/);
    await userEvent.click(within(lanes).getByRole("heading", { name: "Your lanes" }));
    // every lane: what touches it, or nothing
    expect(within(lanes).getAllByRole("row").map((r) => r.textContent)).toEqual([
      "Auto parts from MexicoChecked, nothing found in these reports",
      "Auto parts from CanadaIn force; more from 29 Sep 2026 Tariffs and import limits by the US on Canada: alcohol, dairy and motorcycles",
      "Used machinery to MexicoChecked, nothing found in these reports"]);
    await userEvent.click(within(lanes).getByText("Hide"));
    expect(within(lanes).queryByRole("table")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Copy all as text" }));
    await waitFor(() => expect(copied).toContain("== In effect or under way (In force, or a disruption that is happening) =="));
    expect(copied).toContain("Trade Risk: trade news that affects a business that buys auto parts from Mexico and Canada; sells used machinery to Mexico");
    expect(copied).toContain("974 trade reports from 26 to 27 Sep 2026; data as of 27 Sep 2026, 23:45 UTC (a saved sample, not live)");
    expect(copied).toContain("[In force; more from 29 Sep 2026] Tariffs and import limits by the US on Canada");
    expect(copied).toContain("Effective: From 29 Sep 2026, before your next order (29 Dec 2026)");
    expect(copied).toContain("Reports, trade and business press first (14 more not listed here):");
    expect(copied).toContain("Your lanes:\n- Auto parts from Mexico: checked, nothing found in these reports\n- Auto parts from Canada: [In force; more from 29 Sep 2026] Tariffs and import limits by the US on Canada");
    expect(copied).not.toContain(READ.raw_text);                                     // the tidy trade line, not the reader's raw words
    await userEvent.click(screen.getByRole("button", { name: "Copy short list" }));  // one line per update, for a client email
    await waitFor(() => expect(copied).toContain("- [In force; more from 29 Sep 2026] Tariffs and import limits by the US on Canada: alcohol, dairy and motorcycles. Affects: Auto parts from Canada: could cost more to import, or be restricted. From 29 Sep 2026, before your next order (29 Dec 2026). (16 reports from 12 sources, latest 27 Sep 2026)"));
  });

  it("keeps a long group of thin evidence closed until asked for, and opens it from its count", async () => {
    const once = (i: number) => story(`f${i}`, {}, { reports: 1, sources_n: 1, upcoming: null, topic: `tariffs by {US} on {CA}: item ${i}` });
    stubApi(api([story("s1"), once(1), once(2), once(3), once(4)]));
    renderAt("/", TRADER);
    const group = await screen.findByRole("region", { name: "Reported once, not confirmed" });
    const fold = group.querySelector<HTMLDetailsElement>("details.folded")!;
    expect(fold.open).toBe(false);
    expect(group.querySelectorAll("details.upd")).toHaveLength(0);
    expect(fold.querySelector("summary")).toHaveTextContent(/^Reported once, not confirmed4Wait for a second source before actingShow$/);
    // what is in effect stays open above it
    expect(screen.getByRole("region", { name: "In effect or under way" }).querySelectorAll("details.upd")).toHaveLength(1);
    await userEvent.click(within(screen.getByRole("navigation", { name: "Updates by standing" })).getByRole("link", { name: "4 Reported once" }));
    expect(fold.open).toBe(true);
    expect(group.querySelectorAll("details.upd")).toHaveLength(4);
    await userEvent.click(within(fold).getByText("Hide"));
    expect(fold.open).toBe(false);
    expect(group.querySelectorAll("details.upd")).toHaveLength(0);
  });

  it("says what was checked when nothing matches, and does not read as a clearance for duty cases", async () => {
    stubApi(api([]));
    renderAt("/", TRADER);
    expect(await screen.findByRole("heading", { name: "No update affects your trade in these reports." })).toBeInTheDocument();
    const empty = screen.getByRole("group", { name: "Nothing matched" });
    expect(empty).toHaveTextContent("None of the 974 trade reports from 26 to 27 Sep 2026 names your goods");
    expect(within(empty).getByRole("link", { name: "change your trade" })).toBeInTheDocument();
    const fold = (await screen.findByText(/^US duty cases: none of the \d+ we hold \(to 30 Dec 2024\) matches your goods\. Not a clearance\./)).closest("details")!;
    expect(fold).not.toHaveAttribute("open");
    // the line gives the date the data ends on; what opens under it does not say it again
    expect(fold.querySelector("p")).toHaveTextContent(
      /^A separate, older dataset: US antidumping and countervailing duty cases from official notices\. No match here does not mean your goods are outside a duty order\. Confirm AD\/CVD scope with your broker\.$/);
  });
});

describe("when the model was too busy to read some reports", () => {
  it("says the page is incomplete, never that nothing was found, and offers to read them again", async () => {
    let asked = 0;
    stubApi((_m: string, p: string) => {
      if (p === "/v2/brief") return none;
      if (p !== "/v2/stories") return undefined;
      asked += 1;
      return { ...page([]), checked: 37, failed: asked === 1 ? 27 : 0 };
    });
    renderAt("/", TRADER);
    const note = await screen.findByRole("alert");
    expect(note).toHaveTextContent("27 of the 37 groups of reports on your lanes could not be read just now");
    expect(note).toHaveTextContent("nothing has been ruled out");
    const news = screen.getByRole("region", { name: "From the news" });
    expect(news).toHaveTextContent("We could not read all the reports on your lanes.");
    expect(news).not.toHaveTextContent("No update affects your trade");
    expect(screen.queryByRole("group", { name: "Nothing matched" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Read them again" }));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(screen.getByRole("group", { name: "Nothing matched" })).toBeInTheDocument();
  });
});

describe("the map and the news", () => {
  /** fetch, with the news held back until `send` is called (or answered with an error while `fail` is set). */
  function held() {
    const state = { asked: 0, fail: false, send: (_: unknown) => {} };
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      const path = url.replace(/^\/api/, "");
      const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
      if (path === "/v2/brief") return json(none);
      // the official record answers, with no measure on these goods: the page stands on it when the news fails
      if (path === "/v2/official") return json({ source: "official", built_at: "2026-09-27T23:00:00+00:00", as_of: "2026-09-27T23:45:00+00:00",
        news: { source: "seed", as_of: "2026-09-27T23:45:00+00:00", storylines: 0 }, in_process: { total: 0, items: [] }, in_force: { total: 0, items: [] }, unconfirmed: { total: 0, items: [] } });
      if (path !== "/v2/stories") return json({ detail: `no stub for ${path}` }, 404);
      state.asked += 1;
      if (state.fail) return json({ detail: "The model that reads the reports did not answer." }, 504);
      return json(await new Promise((ok) => { state.send = ok; }));
    }));
    return state;
  }

  it("draws the reader's lanes before the news has been read, and keeps the same map when it has", async () => {
    const news = held();
    renderAt("/", TRADER);
    // the lanes come from the trade the reader gave: the map is there while the reports are still being read
    const map = await screen.findByRole("img", { name: /^Map of 3 lanes\./ });
    expect(map).toHaveAccessibleName(/Auto parts from Canada to the US, over the land border: the latest reports are still being read\./);
    const page_ = screen.getByRole("region", { name: "From the news" });
    expect(page_).toHaveTextContent("Reading the latest reports for you…");
    expect(page_).not.toHaveTextContent(/nothing found|No update affects/i);       // not read is not "nothing found"
    await waitFor(() => expect(news.asked).toBe(1));
    news.send(page([story("a")]));
    await waitFor(() => expect(map).toHaveAccessibleName(/Auto parts from Canada to the US, over the land border: 1 in effect or under way\./));
    expect(screen.getByRole("img", { name: /^Map of 3 lanes\./ })).toBe(map);      // coloured, not drawn again
    expect(page_).not.toHaveTextContent("Reading the latest reports for you…");
  });

  it("stays when the news could not be read, says so, and asks again when told to", async () => {
    const news = held();
    news.fail = true;
    renderAt("/", TRADER);
    const note = await screen.findByRole("alert");
    expect(note).toHaveTextContent("The latest reports could not be read just now, so the news is missing from this page.");
    expect(note).toHaveTextContent("nothing has been ruled out");
    const map = screen.getByRole("img", { name: /^Map of 3 lanes\./ });
    expect(map).toHaveAccessibleName(/over the land border: the latest reports could not be read\./);
    expect(screen.queryByRole("group", { name: "Nothing matched" })).not.toBeInTheDocument();
    news.fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Read them again" }));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    await waitFor(() => expect(news.asked).toBe(2));
    expect(map).toHaveAccessibleName(/the latest reports are still being read\./);
    news.send(page([story("a")]));
    await waitFor(() => expect(map).toHaveAccessibleName(/1 in effect or under way\./));
  });
});

describe("on a wide screen", () => {
  it("keeps the list in place and opens the picked update beside it; j and k move through the list", async () => {
    const mm = window.matchMedia;
    window.matchMedia = ((q: string) => ({ matches: true, media: q, addEventListener: () => {}, removeEventListener: () => {} })) as unknown as typeof window.matchMedia;
    try {
      stubApi(api([story("w1"), story("w2", {}, { topic: "sanctions by {US} on {IR}" })]));
      renderAt("/", TRADER);
      const side = await screen.findByRole("complementary", { name: "The selected update" });
      await waitFor(() => expect(side).toHaveTextContent("Tariffs and import limits by the US on Canada"));
      expect(within(side).getByRole("heading", { name: "Key facts, as reported" })).toBeInTheDocument();
      // the rows do not open in place: the detail is in the panel only
      expect(rows().every((r) => !r.querySelector(".upd-detail"))).toBe(true);
      await userEvent.click(rows()[1].querySelector("summary")!);
      expect(side).toHaveTextContent("Sanctions by the US on Iran");
      expect(rows()[1]).toHaveClass("sel");
      await userEvent.keyboard("k");
      expect(rows()[0]).toHaveClass("sel");
      await userEvent.keyboard("j");
      expect(rows()[1]).toHaveClass("sel");
    } finally {
      window.matchMedia = mm;
    }
  });
});

describe("the route map", () => {
  const matching = { method: "gemini", role: "importer" as const, home: "JP", buys: [{ label: "crude oil", hs: ["2709"], from: ["QA"], use: "resale" as const, from_text: null }],
    sells: [], horizon: {}, horizon_from: null, country_spans: {}, notes: [], raw_text: "" };

  it("draws a lane, names the strait with an update on it, and says it in words", async () => {
    const { RouteMap } = await import("../src/components/RouteMap");
    render(<RouteMap matching={matching} name={(g) => g} updates={[{ id: "sl-1", title: "Strait of Hormuz: route closed", word: "Ongoing", weight: "act",
      chokepoint: "hormuz", lanes: [{ good: "crude oil", origin: "QA", dest: "JP", route: true }] }]} />);
    const map = screen.getByRole("img");
    // in words: how many updates stand where on the lane, not each of them
    expect(map).toHaveAccessibleName("Map of 1 lane. Crude oil from Qatar to Japan, by way of the Strait of Hormuz and the Strait of Malacca: 1 in effect or under way.");
    expect(screen.getByRole("button", { name: "Strait of Hormuz. Ongoing: route closed." })).toHaveTextContent("Strait of Hormuz");
    expect(screen.getByRole("button", { name: /Strait of Malacca: on your route; no disruption found/ })).toBeInTheDocument();
    // the key to the lines and dots is behind the map's mark, and no paragraph stands under the map
    expect(screen.getByRole("button", { name: "How to read the map" })).toHaveAccessibleDescription(/not a ship's track\..*in effect or under way.*disruption reported there/);
    expect(document.querySelector(".routemap-tip")).toBeNull();
  });

  it("says what is on a lane beside the pointer: a line per standing, never the list of updates", async () => {
    const { RouteMap } = await import("../src/components/RouteMap");
    const lane = { good: "crude oil", origin: "QA", dest: "JP", route: false };
    const up = (id: string, title: string, word: string, weight: "act" | "watch" | "none") => ({ id, title, word, weight, chokepoint: null, lanes: [lane] });
    let listed = 0;
    const { container } = render(<RouteMap matching={matching} name={(g) => g} onLane={() => { listed += 1; }} updates={[
      up("a", "Tariffs by Japan on Qatar: crude oil", "In force", "act"), up("b", "Quota talks", "Proposed", "watch"),
      up("c", "A rumour", "One report", "none"), up("d", "Another rumour", "One report", "none")]} />);
    expect(screen.queryByRole("tooltip")).toBeNull();
    const line = container.querySelector("svg .routemap-cam > g")!;      // the lane's own group, inside the group that moves the map
    await userEvent.hover(line);
    const tip = screen.getByRole("tooltip");
    expect(tip.querySelector("b")).toHaveTextContent("Crude oil · Qatar → Japan");
    expect(tip).toHaveTextContent("by way of the Strait of Hormuz and the Strait of Malacca");
    expect([...tip.querySelectorAll(".r")].map((r) => r.textContent)).toEqual([
      "1 in effect or under way", "1 decided, proposed or in talks", "2 not confirmed, or not naming your goods"]);
    expect(tip).not.toHaveTextContent(/Tariffs by Japan|rumour/);            // the updates are the rows under the map
    expect(tip).toHaveTextContent("Press the line to open Your lanes.");
    await userEvent.click(line);
    expect(listed).toBe(1);
    await userEvent.unhover(line);
    expect(screen.queryByRole("tooltip")).toBeNull();
  });

  it("says what is at a strait when its dot is pointed at or focused, and opens its firmest update when pressed", async () => {
    const { RouteMap } = await import("../src/components/RouteMap");
    const lane = { good: "crude oil", origin: "QA", dest: "JP", route: true };
    const opened: string[] = [];
    render(<RouteMap matching={matching} name={(g) => g} onOpen={(id) => opened.push(id)} updates={[
      { id: "sl-2", title: "Tanker seized", word: "One report", weight: "none", chokepoint: "hormuz", lanes: [lane] },
      { id: "sl-1", title: "Strait of Hormuz: route closed", word: "Ongoing", weight: "act", chokepoint: "hormuz", lanes: [lane] }]} />);
    const dot = screen.getByRole("button", { name: "Strait of Hormuz. Ongoing: route closed, and 1 more update." });
    await userEvent.hover(dot);
    const tip = screen.getByRole("tooltip");
    expect(tip).toHaveTextContent(/^Strait of HormuzOngoing: route closedPress the dot to open this update\. 1 more here\.$/);
    await userEvent.click(dot);
    expect(opened).toEqual(["sl-1"]);                                        // the firmest, not the first
    await userEvent.hover(screen.getByRole("button", { name: /Strait of Malacca/ }));
    expect(screen.getByRole("tooltip")).toHaveTextContent(/^Strait of MalaccaOn your route\. No disruption found in these reports\.$/);
  });

  it("says that the reports are still being read, or could not be, where it would say nothing was found", async () => {
    const { RouteMap } = await import("../src/components/RouteMap");
    const first = render(<RouteMap matching={matching} name={(g) => g} updates={[]} news="reading" />);
    expect(screen.getByRole("img")).toHaveAccessibleName("Map of 1 lane. Crude oil from Qatar to Japan, by way of the Strait of Hormuz and the Strait of Malacca: the latest reports are still being read.");
    expect(screen.getByRole("button", { name: "Strait of Hormuz: on your route; the latest reports are still being read." })).toBeInTheDocument();
    await userEvent.hover(first.container.querySelector("svg .routemap-cam > g")!);
    expect(screen.getByRole("tooltip")).toHaveTextContent("The latest reports are still being read.");
    expect(screen.getByRole("tooltip")).not.toHaveTextContent("Nothing found");
    expect(screen.getByRole("button", { name: "How to read the map" })).toHaveAccessibleDescription(/the latest reports are still being read/);
    first.unmount();
    render(<RouteMap matching={matching} name={(g) => g} updates={[]} news="failed" />);
    expect(screen.getByRole("img")).toHaveAccessibleName(/: the latest reports could not be read\.$/);
    await userEvent.hover(screen.getByRole("button", { name: /Strait of Malacca: on your route; the latest reports could not be read\./ }));
    expect(screen.getByRole("tooltip")).toHaveTextContent(/^Strait of MalaccaOn your route\. The latest reports could not be read\.$/);
  });

  it("is not drawn for a trade with no lane across a border", async () => {
    const { RouteMap } = await import("../src/components/RouteMap");
    const { container } = render(<RouteMap matching={{ ...matching, buys: [] }} name={(g) => g} updates={[]} />);
    expect(container).toBeEmptyDOMElement();
  });
});
