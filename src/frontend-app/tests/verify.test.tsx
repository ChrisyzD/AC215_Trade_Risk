import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { days, onWhom, standing } from "../src/components/Verify";
import { POLL_MS } from "../src/pages/VerifyPage";
import type { VerifyMeasure, VerifyResult, VerifyRun, VerifyStatus, VerifyStep } from "../src/types";
import runs from "./fixtures/verify-runs-2026-12-01.json";
import { renderAt } from "./helpers";

/** Check a report (docs/official-verification/PLAN_VERIFY.md, step 6): the reader gives a link or a text, sees the
 *  steps of the check as they happen, and gets the answer as one sheet: the verdict, the official measure with the
 *  record's facts, and the report's rate, date and stage beside them. */

const STATUS: VerifyStatus = {
  available: true, open: true, model: "gemini-3.8-flash", active: 0, reuse_hours: 6, text_min: 80, text_max: 20000,
  today: { day: "2026-12-06", runs: 3, usd: 0.07, limit_usd: 3, limit_runs: 200 },
};

const step = (label: string, detail: string, over: Partial<VerifyStep> = {}): VerifyStep => ({ turn: 1, tool: "search_measures", label, detail, ok: true, ms: 900, ...over });
const FETCHED = step("Fetched the page", "example.com: US doubles steel tariffs to 50%", { tool: "fetch", turn: 0 });
const READ = step("Read the report", "The US doubles its steel tariff to 50% from 4 June. Rules drew 4 candidate measures.", { tool: "find_candidates" });
const OPENED = step("Opened a measure", "Adjusting Imports of Steel Into the United States", { tool: "get_measure", turn: 2 });
const GAVE = step("Gave the answer", "", { tool: "finish", turn: 3 });

const STEEL: VerifyMeasure = {
  measure_id: "s232-steel", title: "Adjusting Imports of Steel Into the United States", instrument: "s232",
  instrument_label: "Section 232 (national security)", countries: [], all_partners: true, stage: "in_force", status: "active",
  passed_at: "2026-06-03T00:00:00+00:00", effective_at: "2026-06-04T04:01:00+00:00", ended_at: null,
  next_date: "2027-01-12", next_date_kind: "comments_close", next_date_label: "comments close",
  documents: [
    { date: "2026-06-09", source_label: "Federal Register", title: "Adjusting Imports of Aluminum and Steel Into the United States", url: "https://www.federalregister.gov/d/2026-10524", stage: "in_force" },
    { date: "2026-06-03", source_label: "White House", title: "Adjusting Imports of Aluminum and Steel into the United States", url: "https://www.whitehouse.gov/x", stage: "passed" },
  ],
  n_documents: 9, product: null, evidence: "doubling tariffs on steel imports to 50%", by: "model",
  checks: [
    { what: "rate", report: "50%", quote: "raise the steel tariff to 50%", record: "Its documents set 25%, 50%.", result: "agrees" },
    { what: "start", report: "2026-06-06", quote: "takes effect on June 6", record: "Its start is 2026-06-04.", result: "differs" },
    { what: "stage", report: "in force", quote: "the higher duty is now being collected", record: "In force since 2026-06-04.", result: "agrees" },
  ],
};

function result(over: Partial<VerifyResult> = {}): VerifyResult {
  return {
    verdict: "official", verdict_by: "model", headline: "An official document stands behind this report.", explain: "",
    report: { id: null, title: "US doubles steel tariffs to 50%", url: "https://example.com/news/steel", source: "example.com", origin: "link",
      seen: "2026-06-05T10:00:00+00:00", claim: { what: "The US doubles its steel tariff to 50%.", quote: "doubling tariffs on steel imports to 50%" } },
    measures: [STEEL],
    notes: [{ measure_id: "s232-steel", doc_id: "fr:2026-10524", quote: "the rate of duty shall be 50 percent ad valorem", says: "The proclamation sets the 50% rate the report gives.",
      doc_title: "Adjusting Imports of Aluminum and Steel Into the United States", doc_url: "https://www.federalregister.gov/d/2026-10524", doc_date: "2026-06-09" }],
    history: null, first_document: null, outside: null, reason: "The report names the Section 232 steel tariff and its 50% rate.", dropped: [],
    record: { as_of: "2026-12-05T22:33:32+00:00", built_at: "2026-12-05T22:33:32+00:00", measures: 357 },
    trail: [FETCHED, READ, OPENED, GAVE], run: { stop: "finished", turns: 3, seconds: 11.4, model: "gemini-3.8-flash", error: null },
    ...over,
  };
}

const ID = "0123456789ab";
function run(over: Partial<VerifyRun> = {}): VerifyRun {
  return {
    id: ID, status: "done", input: { kind: "link", url: "https://example.com/news/steel" }, created_at: "2026-12-06T09:00:00+00:00",
    started_at: "2026-12-06T09:00:01+00:00", finished_at: "2026-12-06T09:00:12+00:00", steps: [], result: result(), error: null, ...over,
  };
}

type Out = unknown | { status: number; detail: unknown };
/** Stub fetch for the verify routes: (method, path, body) -> JSON, or {status, detail} for a refusal. */
function stub(route: (method: string, path: string, body: any) => Out) {
  const calls: { method: string; path: string; body: any }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(String(init.body)) : null;
    calls.push({ method, path, body });
    const out = (method === "GET" && path === "/v2/verify" ? route(method, path, body) ?? STATUS : route(method, path, body)) as any;
    if (out === undefined) return new Response(JSON.stringify({ detail: `no stub for ${method} ${path}` }), { status: 404 });
    if (out && typeof out === "object" && "detail" in out) return new Response(JSON.stringify({ detail: out.detail }), { status: out.status });
    return new Response(JSON.stringify(out), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  return calls;
}

afterEach(() => vi.useRealTimers());

describe("Check a report", () => {
  it("starts a check for a link, shows its steps as they happen, then the answer", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const reads = [run({ status: "running", steps: [FETCHED], result: null, finished_at: null }), run({ status: "running", steps: [FETCHED, READ], result: null, finished_at: null }), run()];
    const calls = stub((m, p) => (m === "POST" && p === "/v2/verify" ? { run: run({ status: "queued", result: null, started_at: null, finished_at: null }), reused: false }
      : p === `/v2/verify/${ID}` ? reads.shift() ?? run() : undefined));
    renderAt("/verify", null);
    expect(await screen.findByRole("heading", { level: 1, name: "Is there an official document behind this report?" })).toBeInTheDocument();
    expect(document.title).toBe("Check a report · Trade Risk");
    const go = screen.getByRole("button", { name: "Check the report" });
    expect(go).toBeDisabled();
    // how long it takes, and how many checks the day still holds
    expect(await screen.findByText("Takes 5 to 30 seconds. 197 checks left today.")).toBeInTheDocument();
    // how a check works, and how a page is fetched, wait behind their marks
    expect(screen.getByRole("button", { name: "How a check works" })).toHaveAccessibleDescription(/the model only finds the measure and quotes the report/);
    expect(screen.getByRole("button", { name: "How the page is fetched" })).toHaveAccessibleDescription("Once, by a client that names itself and keeps to the site's robots.txt.");
    await userEvent.type(screen.getByLabelText("Link to the report"), "https://example.com/news/steel");
    await userEvent.click(go);
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ url: "https://example.com/news/steel" });

    const working = await screen.findByRole("region", { name: "Checking the report" });
    expect(await within(working).findByText("Fetched the page")).toBeInTheDocument();
    expect(within(working).queryByText("Read the report")).not.toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(POLL_MS));
    expect(await within(working).findByText("Read the report")).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(POLL_MS));

    const sheet = await screen.findByRole("article", { name: "Answer: Official" });
    expect(within(sheet).getByRole("heading", { level: 2, name: "An official document stands behind this report." })).toBeInTheDocument();
    expect(sheet).toHaveTextContent("Read by a model. Check the document before acting.");
    expect(sheet).toHaveTextContent("record as of 5 Dec 2026");
    expect(within(sheet).getByRole("link", { name: "US doubles steel tariffs to 50%" })).toHaveAttribute("href", "https://example.com/news/steel");

    const m = within(sheet).getByRole("region", { name: "Official measure: Adjusting Imports of Steel Into the United States" });
    expect(m).toHaveTextContent("In force since 4 Jun 2026");
    expect(m).toHaveTextContent("Section 232 (national security)");
    expect(m).toHaveTextContent("All trading partners");
    expect(m).toHaveTextContent("The report's wordsdoubling tariffs on steel imports to 50%");
    const rows = within(within(m).getByRole("table")).getAllByRole("row");
    expect(rows[1]).toHaveTextContent("Duty rate");
    expect(rows[1]).toHaveTextContent("50%");
    expect(rows[1]).toHaveTextContent("Its documents set 25%, 50%.");
    expect(rows[1]).toHaveTextContent("Agrees");
    expect(rows[2]).toHaveTextContent("6 Jun 2026");                       // the report's day, written the page's way
    expect(rows[2]).toHaveTextContent("Its start is 4 Jun 2026.");         // and the record's
    expect(rows[2]).toHaveTextContent("Differs");
    expect(within(m).getByRole("link", { name: "Adjusting Imports of Aluminum and Steel into the United States" })).toHaveAttribute("href", "https://www.whitehouse.gov/x");
    expect(m).toHaveTextContent("the rate of duty shall be 50 percent ad valorem");
    expect(m).toHaveTextContent("Model's noteThe proclamation sets the 50% rate the report gives.");
    expect(m).toHaveTextContent("Next official date: 12 Jan 2027, comments close.");
    expect(within(m).getByRole("link", { name: "Its whole timeline, with 7 older documents" })).toBeInTheDocument();

    await userEvent.click(within(sheet).getByText("Show the 4 steps"));
    expect(sheet).toHaveTextContent("Model's reasonThe report names the Section 232 steel tariff and its 50% rate.");
    expect(sheet).toHaveTextContent("357 US measures. 3 model calls, 11 s.");
    expect(screen.getByText(/^Checked 6 Dec 2026, 09:00 UTC\.$/)).toBeInTheDocument();
  });

  it("says that nothing official stands behind a report, what would come first, and the count of history", async () => {
    const r = result({
      verdict: "reported_only", headline: "No official document yet.", measures: [], notes: [],
      explain: "The report describes a specific US measure, and the official record holds no document for it.",
      first_document: "A Section 232 measure starts with a Commerce Department notice of investigation in the Federal Register and is decided by a presidential proclamation.",
      history: { k: 10, n: 117, window_days: 90, similar: "past groups of reports about US measures of any kind that had no official document" },
    });
    stub((_m, p) => (p === `/v2/verify/${ID}` ? run({ result: r }) : undefined));
    renderAt(`/verify?run=${ID}`, null);
    const sheet = await screen.findByRole("article", { name: "Answer: Reported only" });
    expect(within(sheet).getByRole("heading", { level: 2, name: "No official document yet." })).toBeInTheDocument();
    expect(within(sheet).queryByRole("table")).not.toBeInTheDocument();
    const next = within(sheet).getByRole("region", { name: "What would make it official" });
    expect(next).toHaveTextContent("A Section 232 measure starts with a Commerce Department notice of investigation");
    expect(next).toHaveTextContent("10 of 117 reports like this got an official document within 90 days.");
    expect(within(next).getByRole("button", { name: "How this is counted" })).toHaveAccessibleDescription(
      "A count of past groups of reports about US measures of any kind that had no official document, not a chance for this one.");
    expect(screen.queryByRole("form", { name: "Check a report" })).not.toBeInTheDocument();     // the answer has the page
    await userEvent.click(screen.getByRole("button", { name: "Check another report" }));
    expect(await screen.findByRole("form", { name: "Check a report" })).toBeInTheDocument();
  });

  it("lists the measures a reported-only check opened, in fixed words, with the record's facts", async () => {
    const { evidence: _e, by: _b, checks: _c, ...steel } = STEEL;
    const chips = { ...steel, measure_id: "s232-chips", title: "Adjusting Imports of Semiconductors Into the United States", stage: "passed" as const,
      passed_at: "2026-01-14T00:00:00+00:00", effective_at: null, next_date: null, all_partners: false, countries: ["CN", "TW"] };
    const reported = (looked_at?: typeof steel[]) => result({
      verdict: "reported_only", headline: "No official document yet.", measures: [], notes: [], looked_at,
      explain: "The report describes a specific US measure, and the official record holds no document for it.",
      trail: [READ, { ...OPENED, measure_id: "s232-steel" }, { ...OPENED, detail: chips.title, measure_id: "s232-chips" }, GAVE],
    });
    stub((_m, p) => (p === `/v2/verify/${ID}` ? run({ result: reported([steel, chips]) }) : undefined));
    const { unmount } = renderAt(`/verify?run=${ID}`, null);
    const sheet = await screen.findByRole("article", { name: "Answer: Reported only" });
    const looked = within(sheet).getByRole("region", { name: "Measures the check looked at" });
    expect(within(looked).getByText("The check opened these 2 measures of the official record and tied the report to none of them.")).toBeInTheDocument();
    // what to make of the list is behind its mark
    expect(within(looked).getByRole("button", { name: "What this list means" })).toHaveAccessibleDescription(
      "If the report is about a new step on one of them, such as a new rate, a later start or more goods, the measure is official and the step is not yet.");
    const [a, b] = within(looked).getAllByRole("listitem");
    expect(within(a).getByRole("link", { name: STEEL.title! })).toHaveAttribute("href", expect.stringMatching(/^\/explore\?q=Adjusting%20Imports%20Steel/));
    expect(a).toHaveTextContent("Section 232 (national security) · In force since 4 Jun 2026 · All trading partners · next official date: 12 Jan 2027, comments close");
    expect(b).toHaveTextContent("Decided 14 Jan 2026; no start date yet · China and Taiwan");
    expect(within(sheet).queryByRole("table")).not.toBeInTheDocument();        // no comparison: nothing ties them to the report
    // it comes after what would make it official, and before how the check was made
    const order = [...sheet.querySelectorAll(":scope > .vf-row")].map((x) => x.getAttribute("aria-label") ?? x.className);
    expect(order.indexOf("Measures the check looked at")).toBeGreaterThan(order.indexOf("What would make it official"));
    unmount();

    // one measure is said in the singular; an answer stored before the list existed has none
    stub((_m, p) => (p === `/v2/verify/${ID}` ? run({ result: reported([chips]) }) : undefined));
    const second = renderAt(`/verify?run=${ID}`, null);
    const one = await screen.findByRole("region", { name: "Measures the check looked at" });
    expect(within(one).getByText("The check opened this measure of the official record and did not tie the report to it.")).toBeInTheDocument();
    expect(within(one).getByRole("button", { name: "What this list means" })).toHaveAccessibleDescription(/^If the report is about a new step on it,/);
    second.unmount();
    stub((_m, p) => (p === `/v2/verify/${ID}` ? run({ result: reported(undefined) }) : undefined));
    renderAt(`/verify?run=${ID}`, null);
    await screen.findByRole("article", { name: "Answer: Reported only" });
    expect(screen.queryByRole("region", { name: "Measures the check looked at" })).not.toBeInTheDocument();
  });

  it("takes a pasted text only when it is long enough, and shows a refusal in the API's own words", async () => {
    const calls = stub((m, p) => (m === "POST" && p === "/v2/verify" ? { status: 429, detail: { code: "day_cap", message: "Today's checks are used up. Try again after midnight UTC." } } : undefined));
    renderAt("/verify", null);
    await userEvent.click(await screen.findByRole("button", { name: "The text" }));
    const box = screen.getByLabelText("The report's text");
    const go = screen.getByRole("button", { name: "Check the report" });
    await userEvent.type(box, "Too short.");
    expect(go).toBeDisabled();
    const text = "The United States will impose a 25% tariff on imported widgets from Freedonia starting next month, the president said on Tuesday.";
    await userEvent.clear(box);
    await userEvent.type(box, text);
    await userEvent.type(screen.getByLabelText(/^Headline/), "US to tax Freedonian widgets");
    await userEvent.click(go);
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ text, title: "US to tax Freedonian widgets" });
    expect(await screen.findByRole("alert")).toHaveTextContent(/^Today's checks are used up\. Try again after midnight UTC\.$/);
  });

  it("offers the paste box when the page could not be fetched", async () => {
    const failed = run({ status: "failed", result: null, steps: [{ ...FETCHED, ok: false, detail: "The site's robots.txt does not allow the page to be fetched." }],
      error: { code: "robots", message: "The site's robots.txt does not allow the page to be fetched. Paste the report's text instead." } });
    stub((_m, p) => (p === `/v2/verify/${ID}` ? failed : undefined));
    renderAt(`/verify?run=${ID}`, null);
    const card = await screen.findByRole("region", { name: "The check failed" });
    expect(card).toHaveTextContent("Paste the report's text instead.");
    await userEvent.click(within(card).getByRole("button", { name: "Paste the text instead" }));
    expect(await screen.findByLabelText("The report's text")).toBeInTheDocument();
  });

  it("says when the answer is a stored one, and checks again when asked", async () => {
    const calls = stub((m, p, b) => (m === "POST" && p === "/v2/verify" ? { run: run(), reused: !b.force } : p === `/v2/verify/${ID}` ? run() : undefined));
    renderAt("/verify", null);
    await userEvent.type(await screen.findByLabelText("Link to the report"), "https://example.com/news/steel");
    await userEvent.click(screen.getByRole("button", { name: "Check the report" }));
    const stored = await screen.findByText(/^A stored answer, from 6 Dec 2026, 09:00 UTC\.$/);
    expect(within(stored).getByRole("button", { name: "Why a stored answer" })).toHaveAccessibleDescription(/^The same report asked again within 6 hours is not checked twice\./);
    await userEvent.click(screen.getByRole("button", { name: "Check this one again" }));
    await waitFor(() => expect(calls.filter((c) => c.method === "POST")[1]?.body).toEqual({ url: "https://example.com/news/steel", force: true }));
    expect(await screen.findByText(/^Checked 6 Dec 2026/)).toBeInTheDocument();
  });

  it("is closed when the checker is not set up or the day's cap is reached", async () => {
    stub(() => ({ ...STATUS, open: false }));
    renderAt("/verify", null);
    expect(await screen.findByText("Today's checks are used up. Try again after midnight UTC.")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Link to the report"), "https://example.com/news/steel");
    expect(screen.getByRole("button", { name: "Check the report" })).toBeDisabled();
  });

  it("always says how many checks are left today", async () => {
    stub(() => ({ ...STATUS, today: { ...STATUS.today, runs: 188 } }));
    renderAt("/verify", null);
    expect(await screen.findByText("Takes 5 to 30 seconds. 12 checks left today.")).toBeInTheDocument();
    cleanup();
    stub(() => ({ ...STATUS, today: { ...STATUS.today, runs: 199 } }));
    renderAt("/verify", null);
    expect(await screen.findByText("Takes 5 to 30 seconds. 1 check left today.")).toBeInTheDocument();
  });

  it("starts the check of a report of our feed from its id, and says whose reading it was", async () => {
    const r = result({
      verdict: "not_us", verdict_by: "reading", headline: "Not a US measure.", measures: [], notes: [], trail: [], run: null,
      explain: "The official record holds measures of the US government only, so it can neither confirm nor deny a measure of another government.",
      reason: "Our pipeline read this report as about another government's measure.",
      report: { id: "r-77", title: "India raises duty on gold", url: "https://example.com/gold", source: "example.com", origin: "feed", seen: "2026-12-05T08:00:00+00:00", claim: null },
    });
    const calls = stub((m, p) => (m === "POST" && p === "/v2/verify" ? { run: run({ input: { kind: "report", report_id: "r-77" }, result: r }), reused: false }
      : p === `/v2/verify/${ID}` ? run({ input: { kind: "report", report_id: "r-77" }, result: r }) : undefined));
    renderAt("/verify?report=r-77", null);
    const sheet = await screen.findByRole("article", { name: "Answer: Not a US measure" });
    expect(calls.filter((c) => c.method === "POST").map((c) => c.body)).toEqual([{ report_id: "r-77" }]);
    expect(sheet).toHaveTextContent("Our pipeline read this report as about another government's measure. No model was asked again");
    expect(within(sheet).getByText(/^A report of our feed, checked from our summary of it, not its full text\.$/)).toBeInTheDocument();
    await userEvent.click(within(sheet).getByText("Show the 0 steps"));
    expect(sheet).toHaveTextContent("No step was taken");
  });

  it("says whose words are quoted when the report is one of our feed, and marks a link made by rules", async () => {
    const r = result({
      verdict_by: "rules", explain: "The model's check did not finish. The measures below are the ones our rules link to the report; no quote was checked for them.",
      report: { id: "r-9", title: "Steel tariff doubles", url: "https://example.com/steel", source: "example.com", origin: "feed", seen: "2026-06-05T10:00:00+00:00", claim: null },
      measures: [{ ...STEEL, evidence: null, by: "rules", checks: [] }], notes: [], reason: "",
      run: { stop: "turns", turns: 8, seconds: 61.2, model: "gemini-3.8-flash", error: null },
    });
    stub((_m, p) => (p === `/v2/verify/${ID}` ? run({ input: { kind: "report", report_id: "r-9" }, result: r }) : undefined));
    renderAt(`/verify?run=${ID}`, null);
    const sheet = await screen.findByRole("article", { name: "Answer: Official" });
    expect(sheet).toHaveTextContent("The model's check did not finish.");
    expect(sheet).toHaveTextContent("Linked by our rulesNo words of the report were checked for this measure.");
    // whose words are quoted: said by the label on each quote, and in full behind the report's mark
    expect(within(sheet).getByRole("button", { name: "What was read" })).toHaveAccessibleDescription(
      "The check read the report's title and the summary our pipeline wrote of it: the words quoted on this page are that summary's.");
    expect(within(sheet).queryByRole("table")).not.toBeInTheDocument();
    await userEvent.click(within(sheet).getByText("Show the 4 steps"));
    expect(sheet).toHaveTextContent("The check stopped early: it reached its limit of steps.");
  });

  it("is in the dock", async () => {
    stub(() => undefined);
    renderAt("/verify", null);
    const nav = await screen.findByRole("navigation", { name: "Main" });
    const a = within(nav).getByRole("link", { name: "Check a report" });
    expect(a).toHaveAttribute("href", "/verify");
    expect(a).toHaveAttribute("aria-current", "page");
  });
});

/* Answers as GET /v2/verify/{id} serves them, for states today's data lacks (tests/fixtures/verify-runs-2026-12-01.json):
 * the report, the model's answer and the trail are made up; every measure in them is the API's own, built on the real
 * record as of 1 December 2026, except the Brazil measure's line of how it landed (no such line exists locally). */
const RUNS = runs as unknown as Record<string, VerifyRun>;

describe("Check a report, with the record's dates, how a measure landed, and what a model read", () => {
  it("gives each measure its dates, a notice awaited included, never said as passed", async () => {
    stub((_m, p) => (p === "/v2/verify/f1a7c0de0001" ? RUNS.f1a7c0de0001 : undefined));
    renderAt("/verify?run=f1a7c0de0001", null);
    const sheet = await screen.findByRole("article", { name: "Answer: Official" });
    const cvd = within(sheet).getByRole("region", { name: "Official measure: Certain Wooden Fence Components from China (countervailing duty)" });
    expect(cvd.querySelector(".vf-key")).toHaveTextContent("Measure 1 of 2Proposednext date 7 Jan 2027");
    expect(cvd).toHaveTextContent("Next official date: 7 Jan 2027, Commerce's preliminary determination due. "
      + "Notice awaited: 30 Nov 2026, USITC determination due: no notice printed yet.");
    expect(cvd).not.toHaveTextContent(/passed/i);
    expect(within(sheet).getByRole("region", { name: "Official measure: Certain Wooden Fence Components from China (antidumping duty)" }))
      .toHaveTextContent("Next official date: 23 Mar 2027, Commerce's preliminary determination due. Notice awaited: 30 Nov 2026");
  });

  it("marks the values a model read, after the record's facts, a few of them with a count of the rest", async () => {
    stub((_m, p) => (p === "/v2/verify/f1a7c0de0001" ? RUNS.f1a7c0de0001 : undefined));
    renderAt("/verify?run=f1a7c0de0001", null);
    const sheet = await screen.findByRole("article", { name: "Answer: Official" });
    const cvd = within(sheet).getByRole("region", { name: /countervailing duty\)$/ });
    const read = within(cvd).getByRole("group", { name: "Read by a model from its documents" });
    expect(read.querySelector(".lbl")).toHaveTextContent("Read by a model");
    expect([...read.querySelectorAll("details.mv > summary")].map((s) => s.textContent)).toEqual([
      "3 Dec 2026, 5:00 p.m. ET: comments or briefs due · scope rebuttal comments deadline",
      "latest start 3 Nov 2026: Applicable date of initiation"]);
    expect(read).toHaveTextContent("And 8 more dates read from its documents.");
    const value = read.querySelector<HTMLDetailsElement>("details.mv")!;
    await userEvent.click(value.querySelector("summary")!);
    expect(value.querySelector("blockquote")).toHaveTextContent("must be filed by 5:00 p.m. ET on December 3, 2026");
    expect(within(value).getByRole("link", { name: "Federal Register, 6 Nov 2026" })).toBeInTheDocument();
    // the record's documents come before
    expect(cvd.querySelector(".vf-docs, ul")!.compareDocumentPosition(read) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("says how a decided measure landed against what the reports had announced, and holds back review marks", async () => {
    stub((_m, p) => (p === "/v2/verify/f1a7c0de0002" ? RUNS.f1a7c0de0002 : undefined));
    renderAt("/verify?run=f1a7c0de0002", null);
    const sheet = await screen.findByRole("article", { name: "Answer: Official" });
    const m = within(sheet).getByRole("region", { name: /^Official measure: Brazil's Acts/ });
    expect(m.querySelector(".landed")).toHaveTextContent("Announced, then decidedAnnounced 25% from 22 July 2026; decided 25% from 22 July 2026.");
    // nothing a model read is listed here (only dates past, and a mark for review, which stays off a check)
    expect(within(m).queryByRole("group", { name: "Read by a model from its documents" })).toBeNull();
    expect(m).not.toHaveTextContent("A model read other");
  });

  it("lists a measure the check opened with the date that passed with no document since", async () => {
    stub((_m, p) => (p === "/v2/verify/f1a7c0de0003" ? RUNS.f1a7c0de0003 : undefined));
    renderAt("/verify?run=f1a7c0de0003", null);
    const sheet = await screen.findByRole("article", { name: "Answer: Reported only" });
    const looked = within(sheet).getByRole("region", { name: "Measures the check looked at" });
    const [coal] = within(looked).getAllByRole("listitem");
    expect(coal).toHaveTextContent("Section 232 investigation of imports of Anthracite Coal");
    expect(coal).toHaveTextContent("Section 232 (national security) · Proposed or under investigation · All trading partners · date passed: 21 Jul 2026, comments closed: no document since");
  });
});

describe("the answer's words", () => {
  const m = (over: Partial<VerifyMeasure>) => ({ ...STEEL, ...over });
  it("says where a measure stands in the record's own steps", () => {
    expect(standing(m({}))).toBe("In force since 4 Jun 2026");
    expect(standing(m({ stage: "passed", effective_at: "2027-01-01T05:01:00+00:00" }))).toBe("Decided 3 Jun 2026; starts 1 Jan 2027");
    expect(standing(m({ stage: "passed", effective_at: null }))).toBe("Decided 3 Jun 2026; no start date yet");
    expect(standing(m({ stage: "proposal" }))).toBe("Proposed or under investigation");
    expect(standing(m({ status: "ended", ended_at: "2026-11-01" }))).toBe("Ended 1 Nov 2026");
  });
  it("names the countries, counting the rest of a long list", () => {
    expect(onWhom(m({}))).toBe("All trading partners");
    expect(onWhom(m({ all_partners: false, countries: ["CA", "MX"] }))).toBe("Canada and Mexico");
    expect(onWhom(m({ all_partners: false, countries: ["CA", "MX", "CN", "JP", "KR", "IN", "BR"] }))).toBe("Canada, Mexico, China, Japan, South Korea and 2 more");
    expect(onWhom(m({ all_partners: false, countries: [] }))).toBe("Countries not stated");
  });
  it("writes the days of the API's sentences the page's way", () => {
    expect(days("A document set 2026-06-06; the start the record holds now is 2026-06-04.")).toBe("A document set 6 Jun 2026; the start the record holds now is 4 Jun 2026.");
  });
});
