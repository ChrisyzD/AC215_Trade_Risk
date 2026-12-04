import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ago, span, utcTime } from "../src/format";
import brief from "./fixtures/brief-2023-09-04.json";
import { renderAt, stubApi } from "./helpers";

const NOW = Date.parse("2026-11-28T14:52:00Z");

function story(id: string, title: string, lastSeen: string) {
  return {
    id, title, source: "example.com", url: `https://example.com/${id}`, crawl_time: lastSeen, category: "policy",
    summary: "What happened, in one sentence.", countries: ["US", "VN"], stage: "proposal", chokepoint: null, relevance: "direct", urgency: "medium",
    touches: "your pressure washers", why: "It would raise your landed cost.",
    match: { relevance: "direct", channel: "landed_cost", sign: "cost_up", goods: "exact", reason: "",
      lane: { good: "pressure washers", use: "resale", origin: "VN", dest: "US", side: "buy" } },
    storyline: { id: "sl-1", topic: title, reports: 3, first_seen: "2026-11-28 09:00:00+00:00", last_seen: lastSeen, sources: ["example.com"], events: [], questions: [] },
    similar: [],
  };
}

function line(title: string, forYou: boolean, over: object = {}) {
  return {
    storyline: `sl-${title}`, started: true, reports: 1, reports_before: 0, stage_before: null, stage: "proposal",
    for_you: forYou ? { relevance: "direct", channel: "landed_cost", sign: "cost_up", goods: "exact", reason: "",
      lane: { good: "pressure washers", use: "resale", origin: "VN", dest: "US", side: "buy" } } : null,
    new: [{ id: title, title, source: "example.com", url: "https://example.com/x", category: "policy", stage: "proposal" }],
    ...over,
  };
}

function batch(time: string, storylines: object[], over: object = {}) {
  return {
    batch: `2026-11-28T${time}:00+00:00`, finished_at: `2026-11-28T${time}:00+00:00`,
    in_batch: { collected: 1912, layer1: 140, layer2: 11, stories: storylines.length }, new_stories: storylines.length,
    updated_stories: 0, for_you: storylines.filter((x: any) => x.for_you).length, stage_changes: 0, storylines, ...over,
  };
}

function live(batches: any[]) {
  const b = batches[0];
  return {
    source: "live", stories: 420, days: ["20261127", "20261128"], storylines: 230, check_every_s: 20,
    latest: { batch: b.batch, finished_at: b.finished_at, age_seconds: 420, delay_seconds: 240, run_seconds: 8.5,
      in_batch: b.in_batch, day_so_far: { layer1: 5200, layer2: 610, stories: 300, unjudged: 0 } },
    batches,
  };
}

afterEach(() => vi.useRealTimers());

describe("the live feed on the brief", () => {
  it("lists what the official record gained in a batch, with the stage it moved and the news about it", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: NOW });
    const order = {
      kind: "document", at: "2026-11-28T14:40:00+00:00", title: "Pressure Washers From Vietnam: Antidumping Duty Order",
      url: "https://www.federalregister.gov/d/2026-20001", source_label: "Federal Register", doc_stage: "in_force",
      measure_id: "adcvd-a-552-900", measure_title: "Pressure Washers From Vietnam (antidumping duty)",
      instrument_label: "Antidumping / countervailing duty", stage_before: "passed", stage: "in_force", ended: false,
      storylines: [{ storyline: "sl-1", title: "US weighs duty on Vietnamese pressure washers", url: "https://example.com/x",
        source: "example.com", reports: 3, for_you: { relevance: "direct", channel: "landed_cost", sign: "cost_up", goods: "exact",
          reason: "", lane: { good: "pressure washers", use: "resale", origin: "VN", dest: "US", side: "buy" } } }],
      for_you: 1,
    };
    const feed = live([batch("14:45", [line("A port strike in Santos", false)], { official: [order] })]);
    stubApi((_m, p) => (p === "/v2/brief" ? brief : p === "/v2/live" ? feed
      : p === "/v2/stories" ? { days: [], stories: 420, checked: 5, method: "tuned", model: "m", items: [] } : undefined));
    renderAt("/?as_of=2023-09-04");
    const strip = await screen.findByRole("status", { name: "News feed" });
    await userEvent.click(within(strip).getByText(/^What changed in the last 1 batches/));
    expect(strip).toHaveTextContent("14:45 UTC · 1,912 articles read, 1 kept, 1 new in the official record");
    const rows = within(strip).getAllByRole("listitem").filter((li) => li.className === "live-line");
    expect(rows[0]).toHaveTextContent("On your lane: pressure washers, VN → US");     // before the news that is not
    expect(rows[0]).toHaveTextContent("Official record");
    expect(rows[0]).toHaveTextContent("decided → in force");
    expect(within(rows[0]).getByRole("link", { name: "Pressure Washers From Vietnam: Antidumping Duty Order" }))
      .toHaveAttribute("href", "https://www.federalregister.gov/d/2026-20001");
    expect(rows[0]).toHaveTextContent("1 storyline in the news about it");
    expect(rows[1]).toHaveTextContent("A port strike in Santos");
  });

  it("says how fresh the news is and what the last batches changed, the user's lanes first", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: NOW });
    const feed = live([
      batch("14:45", [line("A port strike in Santos", false), line("US weighs duty on Vietnamese pressure washers", true)]),
      batch("14:30", [line("EU adopts steel safeguard", false, { started: false, reports: 6, reports_before: 4, stage_before: "proposal", stage: "passed" })], { stage_changes: 1 }),
    ]);
    const calls = stubApi((_m, p) => (p === "/v2/brief" ? brief : p === "/v2/live" ? feed
      : p === "/v2/stories" ? { days: [], stories: 420, checked: 5, method: "tuned", model: "m", items: [story("s1", "US weighs duty on Vietnamese pressure washers", "2026-11-28 14:45:00+00:00"), story("s2", "An older story", "2026-11-28 09:00:00+00:00")] } : undefined));
    renderAt("/?as_of=2023-09-04");
    const strip = await screen.findByRole("status", { name: "News feed" });
    expect(within(strip).getByText("Live")).toBeInTheDocument();
    expect(strip).toHaveTextContent("newest batch 14:45 UTC, 7 min ago");
    expect(strip).toHaveTextContent("1,912 articles read, 2 kept · on the page 4 min after the batch");
    expect(calls.find((c) => c.path === "/v2/live")?.body).toMatchObject({ batches: 8, profile: { home: "US" } });

    await userEvent.click(within(strip).getByText("What changed in the last 2 batches: 1 storyline on your lanes"));
    const rows = within(strip).getAllByRole("listitem").filter((li) => li.className === "live-line");
    expect(rows[0]).toHaveTextContent("On your lane: pressure washers, VN → US");       // before the port strike
    expect(rows[0]).toHaveTextContent("New storyline");
    expect(rows[2]).toHaveTextContent("proposal → passed");
    expect(rows[2]).toHaveTextContent("+1 report, now 6");
    expect(strip).toHaveTextContent("14:30 UTC · 1,912 articles read, 1 kept, 1 changed stage");

    const items = [...screen.getByRole("region", { name: "From the news" }).querySelectorAll<HTMLElement>("details.upd")];
    expect(within(items[0]).getByText("New report 14:45 UTC")).toBeInTheDocument();       // it got a report in the newest batch
    expect(within(items[1]).queryByText(/New report/)).toBeNull();
  });

  it("shows a few storylines per batch and counts the rest", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: NOW });
    const lines = [...Array(8)].map((_, i) => line(`Mine ${i}`, true)).concat([...Array(6)].map((_, i) => line(`Other ${i}`, false)));
    const feed = live([batch("14:45", lines)]);
    stubApi((_m, p) => (p === "/v2/brief" ? brief : p === "/v2/live" ? feed
      : p === "/v2/stories" ? { days: [], stories: 0, checked: 0, method: "rules", model: null, items: [] } : undefined));
    renderAt("/?as_of=2023-09-04");
    const strip = await screen.findByRole("status", { name: "News feed" });
    const rows = within(strip).getAllByRole("listitem").filter((li) => li.className === "live-line");
    expect(rows.map((r) => within(r).getByRole("link").textContent)).toEqual(
      ["Mine 0", "Mine 1", "Mine 2", "Mine 3", "Mine 4", "Other 0", "Other 1", "Other 2"]);
    expect(strip).toHaveTextContent("and 6 more storylines");
  });

  it("asks for the stories again when a new batch arrives, without a reload", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: NOW });
    let feed = live([batch("14:45", [])]);
    let items = [story("s1", "First story", "2026-11-28 14:45:00+00:00")];
    const calls = stubApi((_m, p) => (p === "/v2/brief" ? brief : p === "/v2/live" ? feed
      : p === "/v2/stories" ? { days: [], stories: 1, checked: 1, method: "tuned", model: "m", items } : undefined));
    renderAt("/?as_of=2023-09-04");
    expect(await screen.findByRole("heading", { name: "First story" })).toBeInTheDocument();
    const before = calls.filter((c) => c.path === "/v2/stories").length;
    expect(before).toBe(1);                                   // once on load, after the feed's state is known

    await act(() => vi.advanceTimersByTimeAsync(60_000));     // same batch: the stories are not asked for again
    expect(calls.filter((c) => c.path === "/v2/stories").length).toBe(before);

    feed = live([batch("15:00", [line("Second story", true)]), batch("14:45", [])]);
    items = [story("s2", "Second story", "2026-11-28 15:00:00+00:00"), ...items];
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    await waitFor(() => expect([...screen.getByRole("region", { name: "From the news" }).querySelectorAll(".upd-title")].map((a) => a.textContent)).toEqual(["Second story", "First story"]));
    await waitFor(() => expect(screen.getByRole("status", { name: "News feed" })).toHaveTextContent("newest batch 15:00 UTC"));
  });

  it("says so when the feed is behind, and when the stories are a saved export", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: NOW });
    let feed: any = live([batch("13:30", [])]);
    stubApi((_m, p) => (p === "/v2/brief" ? brief : p === "/v2/live" ? feed
      : p === "/v2/stories" ? { days: [], stories: 0, checked: 0, method: "rules", model: null, items: [] } : undefined));
    const first = renderAt("/?as_of=2023-09-04");
    const strip = await screen.findByRole("status", { name: "News feed" });
    expect(within(strip).getByText("Behind")).toBeInTheDocument();
    expect(strip).toHaveTextContent("newest batch 13:30 UTC, 1 h ago");
    first.unmount();

    feed = { source: "seed", stories: 974, days: ["20260926", "20260927"], storylines: 500, check_every_s: 20, latest: null, batches: [] };
    renderAt("/?as_of=2023-09-04");
    expect(await screen.findByRole("status", { name: "News feed" })).toHaveTextContent("Not live: a saved sample of reports from 26 Sep 2026 to 27 Sep 2026.");
  });

  it("leaves the brief as it is when the feed does not answer", async () => {
    stubApi((_m, p) => (p === "/v2/brief" ? brief
      : p === "/v2/stories" ? { days: [], stories: 1, checked: 1, method: "tuned", model: "m", items: [story("s1", "First story", "2026-11-28 14:45:00+00:00")] } : undefined));
    renderAt("/?as_of=2023-09-04");
    expect(await screen.findByRole("heading", { name: "First story" })).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: "News feed" })).toBeNull();
  });
});

describe("times", () => {
  it("reads as a person would say them", () => {
    expect([0, 59, 60, 3599, 3600, 86399, 86400, 3 * 86400].map(ago)).toEqual(
      ["just now", "just now", "1 min ago", "59 min ago", "1 h ago", "23 h ago", "1 day ago", "3 days ago"]);
    expect(utcTime("2026-11-28T14:45:00+00:00")).toBe("14:45 UTC");
    expect([20, 240, 5400, 86400, 3 * 86400].map(span)).toEqual(["under a minute", "4 min", "2 h", "1 day", "3 days"]);
  });
});
