import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { Profile } from "../src/types";
import { PROFILE, renderAt, stubApi } from "./helpers";

/** Event cards (milestone 5): one card per event with what happened, its supporting articles five to a page, the
 *  storyline it belongs to with a summary and its events in time order, and other relevant news folded below. */

const TRADER: Profile = {
  ...PROFILE, raw_text: "We import auto parts from Canada.",
  products: [{ label: "auto parts", hs: ["8708"] }], origins: [{ code: "CA", name: "Canada" }],
};

const report = (id: string, primary = true, hour = 10) => ({
  id, title: `Report ${id}`, source: `${id}.com`, url: `https://example.com/${id}`, crawl_time: `2026-09-27 ${hour}:00:00+00:00`, primary,
});

function card(id: string, over: Record<string, unknown> = {}) {
  const lead = {
    id: `${id}-rep`, title: `Representative ${id}`, source: "reuters.com", url: `https://example.com/${id}-rep`,
    crawl_time: "2026-09-27 09:00:00+00:00", category: "policy", summary: "Article summary, not the event's.", stage: "passed",
    instrument: "import_barrier", implementers: ["US"], affected: ["CA"], products: "auto parts", hs_codes: ["8708"],
    effective_date: null, place: null, disruption_type: null,
  };
  const similar = [report("a"), report("b"), report("c", false), report("d"), report("e"), report("f")];
  return {
    ...lead, id: `${id}-match`, title: `Matched ${id}`, countries: ["CA", "US"], chokepoint: null, relevance: "direct", urgency: "high",
    touches: "", why: "", also: [],
    match: { relevance: "direct", channel: "landed_cost", sign: "cost_up", goods: "hs4", reason: "",
      lane: { good: "auto parts", use: "resale", origin: "CA", dest: "US", side: "buy" } },
    storyline: {
      id, storyline_id: "sl-0123456789ab", reports: 7, sources: ["reuters.com"], sources_n: 7, first_seen: "2026-09-26 00:15:00+00:00",
      last_seen: "2026-09-27 17:15:00+00:00", as_of: "2026-09-27T23:45:00+00:00", stage: "passed", topic: "tariffs by {US} on {CA}: auto parts",
      upcoming: null, since: null, lead, questions: [], distinct: 7, events_total: 9,
      events: [
        { event_id: "ev-old", stage: "proposal", first_seen: "2026-09-20 00:00:00+00:00", reports: 3, title: "t", description: "The US proposed duties on Canadian parts.", url: "https://example.com/old" },
        { event_id: id, stage: "passed", first_seen: "2026-09-26 00:15:00+00:00", reports: 7, title: "t", description: "The US adopted duties on Canadian parts.", url: "https://example.com/rep" },
      ],
    },
    similar,
    event: {
      id, scope: "policy", source: "bge", description: "The US adopted duties on Canadian auto parts.",
      representative: { article_id: `${id}-rep`, mention_id: "m0" }, best_match: `${id}-match`, primary: 6, secondary: 1,
      supporting_n: 7, related: ["ev-old"], related_total: 1,
      also_mentioned: [{ event_id: "ev-side", description: "Mexico raised steel duties.", reports: 1, title: "x", url: "https://example.com/side" }],
    },
    consider: [],
    ...over,
  };
}

const other = (id: string, category: "policy" | "disruption") => ({
  ...card(id), category, id, title: `Single ${id}`,
  storyline: { ...card(id).storyline, reports: 1, distinct: 1, events: [], topic: `single ${id}` },
  similar: [], event: { ...card(id).event, source: "unassigned", supporting_n: 1, primary: 1, secondary: 0, related: [], also_mentioned: [] },
});

const page = (summary: unknown) => (_m: string, p: string) => {
  if (p === "/v2/stories") {
    return { days: ["20260927"], stories: 100, checked: 2, method: "tuned", model: "m", failed: 0, source: "seed",
      as_of: "2026-09-27T23:45:00+00:00", unit: "event", items: [card("ev-1")],
      others: [other("o1", "policy"), other("o2", "disruption"), other("o3", "disruption")] };
  }
  if (p.startsWith("/v2/events/")) return summary;
  if (p === "/v2/brief") return { changed: [], watching: [], settled: [] };
  return undefined;
};

const news = () => screen.getByRole("region", { name: "From the news" });

describe("An event card", () => {
  it("says what happened, and opens on its representative, its supporting articles five to a page and its storyline", async () => {
    const llm = { event_id: "ev-1", events: 2, linked: 1, method: "llm", model: "m", cached: true,
      sentences: [{ text: "The US proposed duties, then adopted them.", cites: [{ kind: "event", id: "ev-old", title: "t", url: "https://example.com/old" }, { kind: "article", id: "a", title: "Report a", url: "https://example.com/a", source: "a.com" }] }] };
    const calls = stubApi(page(llm));
    renderAt("/", TRADER);
    const row = (await within(await screen.findByRole("region", { name: "From the news" })).findAllByText("Explore event"))[0].closest("details")!;
    expect(row).toHaveTextContent("The US adopted duties on Canadian auto parts.");     // the event's, not the article's summary
    expect(row).not.toHaveTextContent("Article summary, not the event's.");
    await userEvent.click(within(row).getByText("Explore event"));
    const sup = within(row).getByText(/^Supporting articles \(7\)/).closest("section")!;
    expect(sup).toHaveTextContent("Representative report: Representative ev-1");
    expect(sup).toHaveTextContent("the report matched to your trade is “Matched ev-1”");
    const list = within(sup).getByRole("list", { name: "Supporting articles" });
    expect(within(list).getAllByRole("link")).toHaveLength(5);
    expect(list).toHaveTextContent("Report c · c.com · mentions it in passing");
    await userEvent.click(within(sup).getByRole("button", { name: "Next" }));
    expect(within(list).getAllByRole("link").map((a) => a.textContent)).toEqual(["Report e", "Report f"]);
    expect(sup).toHaveTextContent("Page 2 of 2");
    expect(sup).toHaveTextContent("6 articles are mainly about this event; 1 mention it beside another. Each article is counted once.");
    const story = within(row).getByText(/^Related events \(1\)/).closest("section")!;
    expect(await within(story).findByText(/The US proposed duties, then adopted them\./)).toBeInTheDocument();
    expect(story).toHaveTextContent("AI-assisted summary of this event and the 1 linked event below");
    expect(story).toHaveTextContent("Linked events are similar developments, not causes of one another.");
    expect(within(story).getByRole("link", { name: "[a.com]" })).toHaveAttribute("href", "https://example.com/a");
    const events = within(story).getByRole("list", { name: "This event and its closest linked events, oldest first" });
    expect(within(events).getAllByRole("listitem").map((li) => li.textContent?.split(" · ")[0].replace(/^.*UTC/, ""))).toEqual(["Linked", "This event"]);
    expect(story).toHaveTextContent("These reports also mention, in passing:");
    expect(story).toHaveTextContent("Linked in turn to others: 9 events in all. Only the closest are shown.");
    expect(calls.some((c) => c.path === "/v2/events/ev-1/summary")).toBe(true);
  });

  it("without an AI summary lists the storyline's events and says so", async () => {
    stubApi(page({ event_id: "ev-1", events: 2, linked: 1, method: "timeline", model: null, cached: false, sentences: [{ text: "x", cites: [] }] }));
    renderAt("/", TRADER);
    const row = (await within(await screen.findByRole("region", { name: "From the news" })).findAllByText("Explore event"))[0].closest("details")!;
    await userEvent.click(within(row).getByText("Explore event"));
    const story = within(row).getByText(/^Related events \(1\)/).closest("section")!;
    expect(await within(story).findByText("The 1 closest linked event, in time order (no AI summary yet):")).toBeInTheDocument();
    expect(story).not.toHaveTextContent("AI-assisted");
  });
});

describe("Other relevant news", () => {
  it("is folded below the events, counted, and filtered by kind", async () => {
    stubApi(page(null));
    renderAt("/", TRADER);
    await within(await screen.findByRole("region", { name: "From the news" })).findAllByText("Explore event");
    const fold = news().querySelector<HTMLElement>("details.other-news")!;
    expect(fold).not.toHaveAttribute("open");
    expect(fold).toHaveTextContent("Other relevant news3Single reports not yet part of an event");
    await userEvent.click(within(fold).getByText("Other relevant news"));
    const kinds = within(fold).getByRole("group", { name: "Kind of news" });
    expect(within(kinds).getAllByRole("button").map((b) => b.textContent)).toEqual(["All (3)", "Policy (1)", "Disruption (2)"]);
    await userEvent.click(within(kinds).getByRole("button", { name: "Disruption (2)" }));
    expect(fold.querySelectorAll("ul.updates > li")).toHaveLength(2);
  });
});
