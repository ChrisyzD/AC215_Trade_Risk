import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { NewsTrackRecord, rangeText } from "../src/components/NewsTrackRecord";
import type { Backtest, BacktestMeasure, BacktestWindow, NewsTrack, NewsTrackItem, NewsTrackQuestion, NewsTrackScores } from "../src/types";
import { renderAt, stubApi } from "./helpers";

const RANGES: [string, number, number][] = [["Very unlikely", 0, 0.1], ["Unlikely", 0.1, 0.33], ["About even", 0.33, 0.66],
  ["Likely", 0.66, 0.9], ["Very likely", 0.9, 1]];

function scores(at: Record<string, [number, number, number, number]> = {}, brier: number | null = null): NewsTrackScores {
  const bins = RANGES.map(([label, lo, hi]) => {
    const [given, pending, scored, came_true] = at[label] ?? [0, 0, 0, 0];
    return { label, lo, hi, given, pending, scored, came_true, said: scored ? (lo + hi) / 2 : null };
  });
  return { bins, given: bins.reduce((a, b) => a + b.given, 0), scored: bins.reduce((a, b) => a + b.scored, 0),
    came_true: bins.reduce((a, b) => a + b.came_true, 0), brier };
}

const NONE = { issued: 0, threads: 0, measures: 0, storylines: 0, settled: 0, happened: 0, did_not_happen: 0, void: 0, due: 0, not_due: 0, next_due: null };

function question(q: NewsTrackQuestion["question"], name: string, over: Partial<NewsTrackQuestion> = {}): NewsTrackQuestion {
  return { question: q, name, asks: `${name}?`, ...NONE, forecast: scores(), baselines: [], ...over };
}

const Q1 = question("q1", "News to official", {
  issued: 2, threads: 2, storylines: 1, settled: 1, happened: 1, not_due: 1, next_due: "2027-01-01T23:59:00+00:00",
  forecast: scores({ "Very unlikely": [2, 1, 1, 1] }, 0.9025),
  baselines: [{ name: "instrument_rate", label: "The historical rate", about: "How often news-only storylines did.", ...scores({ "Very unlikely": [2, 1, 1, 1] }, 0.9025) }],
});
const Q2 = question("q2", "Official to collected", {
  issued: 1, threads: 2, measures: 1, storylines: 2, settled: 1, did_not_happen: 1, forecast: scores({ "Very likely": [1, 0, 1, 0] }, 0.9025),
  baselines: [
    { name: "instrument_stage_rate", label: "The historical rate", about: "How often measures did.", ...scores({ "Very likely": [1, 0, 1, 0] }, 0.9025) },
    { name: "official_date", label: "Trusting the official date", about: "100% when a signed start falls before the date, else 0%.", ...scores({ "Very likely": [1, 0, 1, 0] }, 1) },
  ],
});

function item(over: Partial<NewsTrackItem>): NewsTrackItem {
  return {
    forecast_id: "20260901:b1:q1:30:-", question: "q1", name: "News to official", text: "An official document within 30 days",
    window_days: 30, issued_at: "2026-09-01T23:59:00+00:00", due: "2026-10-01T23:59:00+00:00", p: 0.05, word: "Very unlikely",
    baselines: { instrument_rate: 0.05 }, model: "base_rates:t", measure_id: null, title: "Graham sanctions bill", threads: 1,
    outcome: "happened", y: 1, settled_at: "2026-12-02T04:30:00+00:00", result: "First official document on 17 Oct 2026",
    documents: [{ date: "2026-10-17", title: "Implementing the Lindsey O. Graham Sanctioning Russia and Iran Act of 2026",
      url: "https://www.federalregister.gov/d/2026-10-17", source: "Federal Register", stage: "passed" }],
    ...over,
  };
}

const POLY = item({
  forecast_id: "20260901:a1:q2:56:s232-poly", question: "q2", name: "Official to collected", text: "Duties collected by 27 Oct 2026",
  window_days: 56, p: 0.95, word: "Very likely", measure_id: "s232-poly", title: "Polysilicon (Section 232)", threads: 2,
  outcome: "did_not_happen", y: 0, result: "Not in force by 27 Oct 2026: its start is 4 Dec 2026",
  documents: [{ date: "2026-10-15", title: "Adjusting Imports of Polysilicon", url: "https://www.federalregister.gov/d/2026-10-15", source: "Federal Register", stage: "passed" }],
});

function track(over: Partial<NewsTrack> = {}): NewsTrack {
  return {
    source: "log", as_of: "2026-12-02T12:00:00+00:00", issued: 3, threads: 4, measures: 1, storylines: 3, settled: 2, happened: 1,
    did_not_happen: 1, void: 0, due: 0, not_due: 1, next_due: "2027-01-01T23:59:00+00:00", days: 1,
    first_issued: "2026-09-01T23:59:00+00:00", last_issued: "2026-09-01T23:59:00+00:00", last_settled: "2026-12-02T04:30:00+00:00",
    models: { "base_rates:t": 3 }, record_built_at: "2026-12-02T05:00:00+00:00", total: 2, limit: 30, offset: 0,
    questions: [Q1, Q2, question("q3_date", "Later than announced"), question("q3_rate", "Lower than announced")],
    items: [POLY, item({})],
    ...over,
  };
}

const DUTY = {
  as_of: "2024-12-30", scored_from: "2020-01-06", cases: 1, horizon_weeks: 8, by_type: {}, settled: [], models: {},
  main: { bins: [], rows: 0, events: 0, log_loss: null, brier: null },
  second: { bins: [], rows: 0, events: 0, log_loss: null, brier: null },
  baseline: { bins: [], rows: 0, events: 0, log_loss: null, brier: null },
};

function measureRow(i: number, over: Partial<BacktestMeasure> = {}): BacktestMeasure {
  return { measure_id: `adcvd-a-570-${900 + i}`, title: `Widgets ${i} from China (antidumping duty)`, group: "adcvd",
    label: "Antidumping or countervailing case", first: "2026-01-05T12:00:00+00:00", last: "2026-03-02T12:00:00+00:00", forecasts: 9,
    in_force_at: `2026-03-${10 + i}T12:00:00+00:00`, came_true: true, said_at: "2026-01-19T12:00:00+00:00", said: 0.72,
    said_last: 0.72, likely_at: "2026-01-19T12:00:00+00:00", ...over };
}

function window(days: number, at: Record<string, [number, number, number, number]>, brier: number): BacktestWindow {
  const s = { ...scores(at, brier), log_loss: 0.2, auc: 0.85, per_measure: { brier, log_loss: 0.2 } };
  const base = (name: string, label: string, b: number) => ({ name, label, about: `${label}, explained.`, ...s, brier: b });
  const vs = (name: string) => ({ name, skill: 0.36, forecasts: { diff: -0.03, low: -0.04, high: -0.02, better_share: 1 },
    per_measure: { diff: -0.04, low: -0.05, high: -0.03, better_share: 1 } });
  return { window_days: days, weeks: days / 7, forecasts: 1300, measures: 60, came_true: 150,
    shown: { forecasts: s.scored, measures: 50, came_true: s.came_true, forecast: s,
      baselines: [base("overall", "One rate for every measure", 0.091), base("official_date", "Trust the official date", 0.102), base("never", "Never", 0.102)],
      against: [vs("overall"), vs("official_date"), vs("never")] },
    not_shown: { forecasts: 200, measures: 20, came_true: 40 } };
}

function replay(over: Partial<Backtest> = {}): Backtest {
  return {
    source: "seed", version: "20261213-test", record_built_at: "2026-12-13T01:48:35+00:00", first: "2025-01-06T12:00:00+00:00",
    last: "2026-10-05T12:00:00+00:00", mondays: 92, enough: 10, resamples: 2000,
    windows: [window(56, { "Very unlikely": [900, 0, 900, 20], Likely: [200, 0, 200, 110] }, 0.058),
      window(84, { "Very unlikely": [800, 0, 800, 60], "Very likely": [100, 0, 100, 95] }, 0.094)],
    early: { window_days: 56, measures: 60, came_into_force: 40, with_rate: 30, likely_before_start: 25,
      lead_days: { n: 25, median: 51, p25: 42, p75: 109 }, likely: { measures: 28, in_window: 18, later: 7, not_in_force: 3 } },
    notice: [{ group: "adcvd", label: "Antidumping or countervailing case", started: 38, no_notice: 1, n: 37, median: 326, ahead: { "7": 37, "30": 37, "60": 36 } }],
    measures: [measureRow(1), measureRow(2, { said: null }), measureRow(3, { in_force_at: null, came_true: false, said_at: null, said: null, said_last: 0.02 }),
      measureRow(4, { in_force_at: "2026-12-04T12:00:00+00:00", came_true: false, said_at: null, said: null, said_last: 0.03, last: "2026-10-05T12:00:00+00:00" })],
    total: 30, limit: 8, offset: 0,
    ...over,
  };
}

function serve(news: NewsTrack | ((path: string) => NewsTrack), back: Backtest = replay()) {
  return stubApi((_m, p) => {
    if (p.startsWith("/v2/track-record/news")) return typeof news === "function" ? news(p) : news;
    if (p.startsWith("/v2/track-record/backtest")) return back;
    if (p.startsWith("/v2/track-record")) return DUTY;
    return undefined;
  });
}

describe("the Track Record page", () => {
  it("shows the rates' replay, then the duty cases' backtest: the forecasts on the news are off the page", async () => {
    const calls = serve(track());
    renderAt("/track-record", null);
    expect(await screen.findByRole("heading", { level: 1, name: "How the rates on your measures turned out." })).toBeTruthy();
    expect(await screen.findByRole("heading", { level: 2, name: /US anti-dumping and countervailing duty cases, 2020 to 2024/ })).toBeTruthy();
    expect(document.getElementById("duty-cases")).toBeTruthy();
    expect(await screen.findByText("How often numbers like this are right")).toBeTruthy();
    expect(screen.queryByText(/Every forecast we make on the news/)).toBeNull();
    expect(screen.queryByRole("region", { name: "Each forecast" })).toBeNull();
    expect(calls.some((c) => c.path.startsWith("/v2/track-record/news"))).toBe(false);      // not asked for either
  });
});

describe("the rates on the measures page, replayed", () => {
  it("says by probability range how many came true, beside the simple answers, and where it is weak", async () => {
    serve(track());
    renderAt("/track-record", null);
    const region = await screen.findByRole("region", { name: "The rates, replayed" });
    expect(await within(region).findByText(/1,100 weekly forecasts on 50 measures; 130 came true/)).toBeTruthy();
    const table = within(region).getByRole("table", { name: /how many came true within 8 weeks/ });
    const likely = within(table).getByText("Likely").closest("tr")!;
    expect(likely.textContent).toContain("110");
    expect(likely.textContent).toContain("(55%)");
    expect(within(table).queryByText("About even")).toBeNull();                      // a range no forecast was given in
    expect(within(region).getByText("0.058")).toBeTruthy();
    expect(within(region).getByText("One rate for every measure")).toBeTruthy();
    expect(within(region).getByText(/in every one of 2,000 resamples of the measures/)).toBeTruthy();
    // weak: the range that did not hold, and the forecasts that got no rate
    expect(within(region).getByText(/When the replay said likely \(66–90%\), it happened 55% of the time \(200 forecasts\)/)).toBeTruthy();
    expect(within(region).getByText(/200 more forecasts got no rate: fewer than 10 past measures/)).toBeTruthy();
    expect(within(region).getByText(/the replay had called/).textContent).toMatch(/25 likely\s+beforehand, a median of 51 days ahead/);
  });

  it("switches to the 12-week question, and lists each measure with what the page said", async () => {
    const calls = serve(track());
    renderAt("/track-record", null);
    const region = await screen.findByRole("region", { name: "The rates, replayed" });
    await userEvent.click(await within(region).findByRole("button", { name: "In force within 12 weeks" }));
    expect(within(region).getByRole("table", { name: /how many came true within 12 weeks/ })).toBeTruthy();
    expect(within(region).getByText("0.094")).toBeTruthy();
    const list = within(region).getByRole("region", { name: "Measure by measure" });
    expect(await within(list).findByText(/On 19 Jan 2026 the replay said 72% within 8 weeks/)).toBeTruthy();
    expect(within(list).getByText(/the replay gave no rate: too few past measures at its step/)).toBeTruthy();
    expect(within(list).getByText(/Last said 2% within 8 weeks/)).toBeTruthy();
    // a start the replay's last windows do not reach is said as that, not as a miss
    expect(within(list).getByText(/Starts more than 8 weeks after the replay's last Monday, when it said 3%/)).toBeTruthy();
    expect(within(list).getByText("Not in force")).toBeTruthy();
    await userEvent.click(within(list).getByRole("button", { name: "Show more" }));
    await waitFor(() => expect(calls.some((c) => c.path.includes("limit=32"))).toBe(true));
  });

  it("says so where no replay is served, and still shows the duty cases", async () => {
    serve(track(), { source: "none", windows: [], measures: [], total: 0, limit: 1, offset: 0 });
    renderAt("/track-record", null);
    expect(await screen.findByText(/No replay is served here yet/)).toBeTruthy();
    expect(await screen.findByText("How often numbers like this are right")).toBeTruthy();
  });
});

// Not on any page since PLAN_V2's step 1; the section is kept (components/NewsTrackRecord.tsx) and so are its tests.
describe("the track record of the forecasts on the news (kept, not mounted)", () => {
  it("counts each question beside its baselines, and lists every forecast with its outcome and documents", async () => {
    const calls = serve((p) => (p.includes("question=q2") ? track({ total: 1, items: [POLY] }) : track()));
    render(<NewsTrackRecord />);
    expect(await screen.findByRole("heading", { name: "Every forecast we make on the news, and how it came out." })).toBeTruthy();
    expect(screen.getByText(/issued on 1 day, on 1 measure and 3 news storylines\. 2 settled: 1 came true, 1 did not\./)).toBeTruthy();
    expect(screen.getByText(/\(4 shown in all\)/)).toBeTruthy();

    const q2 = screen.getByRole("region", { name: "Official to collected" });
    const head = within(q2).getAllByRole("columnheader").map((h) => h.textContent);
    expect(head).toEqual(["Probability given", "Our forecasts", "The historical rate", "Trusting the official date"]);
    const top = within(q2).getByText("Very likely").closest("tr")!;
    expect(within(top).getAllByText("0 of 1")).toHaveLength(3);
    expect(within(q2).getByText(/these historical rates, so the two columns nearly agree/)).toBeTruthy();
    const q1 = screen.getByRole("region", { name: "News to official" });
    expect(within(q1).getByText("1 not settled yet")).toBeTruthy();
    expect(within(q1).queryByText("About even")).toBeNull();          // no forecast in that range: no row of dashes
    expect(within(screen.getByRole("region", { name: "Later than announced" })).getByText(/None issued yet/)).toBeTruthy();

    const rows = within(screen.getByRole("region", { name: "Each forecast" })).getAllByRole("listitem").filter((li) => li.querySelector(".row-title"));
    expect(rows[0]).toHaveTextContent("Did not happen");
    expect(rows[0]).toHaveTextContent("on 2 threads");
    expect(rows[0]).toHaveTextContent("On 1 Sep 2026 we said 95% (very likely): duties collected by 27 Oct 2026");
    expect(rows[0]).toHaveTextContent("Not in force by 27 Oct 2026: its start is 4 Dec 2026");
    expect(within(rows[1]).getByRole("link", { name: /Implementing the Lindsey O\. Graham/ }).getAttribute("href"))
      .toBe("https://www.federalregister.gov/d/2026-10-17");
    expect(rows[1]).toHaveTextContent("Came true");

    await userEvent.click(within(screen.getByRole("group", { name: "Question" })).getByRole("button", { name: "Official to collected" }));
    await waitFor(() => expect(calls.some((c) => c.path.includes("question=q2"))).toBe(true));
    await waitFor(() => expect(screen.queryByText("Graham sanctions bill")).toBeNull());
  });

  it("says when nothing has come due yet, and pages through a long log", async () => {
    const calls = serve((p) => track({ settled: 0, happened: 0, did_not_happen: 0, not_due: 70, total: 70,
      offset: Number(new URLSearchParams(p.split("?")[1]).get("offset") ?? 0),
      items: [item({ outcome: "not_due", y: null, settled_at: null, result: "Due 1 Jan 2027", documents: [] })] }));
    render(<NewsTrackRecord />);
    expect(await screen.findByText(/None has come due yet: the first does on 1 Jan 2027\. For the first months/)).toBeTruthy();
    const pages = screen.getByRole("navigation", { name: "Pages of forecasts" });
    expect(within(pages).getByRole("button", { name: "Previous" })).toBeDisabled();
    await userEvent.click(within(pages).getByRole("button", { name: "Next" }));
    await waitFor(() => expect(calls.some((c) => c.path.includes("offset=30"))).toBe(true));
    expect(await within(pages).findByText("31–31 of 70")).toBeTruthy();
  });

  it("says so where no forecast log is served", async () => {
    serve(track({ source: "none", ...NONE, days: 0, first_issued: null, items: [], total: 0 }));
    render(<NewsTrackRecord />);
    expect(await screen.findByText(/No forecast log is served here yet/)).toBeTruthy();
  });

  it("names each probability range by its bounds", () => {
    expect(RANGES.map(([, lo, hi]) => rangeText({ lo, hi }))).toEqual(["under 10%", "10–33%", "33–66%", "66–90%", "90% or more"]);
  });
});
