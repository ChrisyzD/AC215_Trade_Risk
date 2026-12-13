import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { standing, where } from "../src/components/Official";
import type { OfficialMeasure } from "../src/types";
import ones from "./fixtures/official-measures-2026-12-10.json";
import { NO_DATES, renderAt, stubApi } from "./helpers";

function measure(over: Partial<OfficialMeasure>): OfficialMeasure {
  return {
    measure_id: "s232-fr-2025-13100", aliases: [], instrument: "s232", instrument_label: "Section 232 (national security)",
    title: "Adjusting Imports of Polysilicon and Its Derivatives Into the United States", product: "Polysilicon", kind: null,
    countries: [], all_partners: true, stage: "passed", status: "active", in_force_evidence: null,
    first_seen_at: "2025-07-16T12:00:00+00:00", last_event_at: "2026-11-12T16:38:25+00:00",
    proposed_at: "2025-07-16T12:00:00+00:00", passed_at: "2026-08-06T21:00:00+00:00",
    effective_at: "2026-12-04T05:01:00+00:00", in_force_at: null, in_transit_until: null, ended_at: null,
    next_date: "2026-12-04T05:01:00+00:00", next_date_kind: "scheduled_effective", next_date_label: null, ...NO_DATES,
    dates: [], landed: null, read: null, rates: [50], hs: [], ch99: [],
    n_documents: 3, needs_review: false, review_reasons: [],
    timeline: [
      { at: "2025-07-16T12:00:00+00:00", date: "2025-07-16", stage: "proposal", source: "federal_register",
        source_label: "Federal Register", doc_id: "fr:2025-13100", title: "Section 232 National Security Investigation of Imports of Polysilicon",
        url: "https://www.federalregister.gov/d/2025-13100", note: null },
      { at: "2026-08-06T21:00:00+00:00", date: "2026-08-06", stage: "passed", source: "white_house", source_label: "White House",
        doc_id: "wh:x", title: "Adjusting Imports of Polysilicon and Its Derivatives Into the United States",
        url: "https://www.whitehouse.gov/presidential-actions/2026/08/x/", note: "Signed and posted" },
      { at: "2026-12-04T05:01:00+00:00", date: "2026-12-04", stage: "scheduled", source: "derived", source_label: "From the documents",
        doc_id: null, title: "Duties scheduled to start (12:01 a.m. Eastern)", url: null, note: "as the signed text states" },
    ],
    ...over,
  };
}

const CANADA = measure({
  measure_id: "s338-wh-canada", instrument: "s338", instrument_label: "Section 338 (discrimination)",
  title: "Imposing Additional Duties To Offset Canadian Discrimination With Respect to Motor Vehicles", countries: ["CA"],
  all_partners: false, stage: "in_force", in_force_at: "2026-08-22T04:01:00+00:00", in_force_evidence: "cbp",
  effective_at: "2026-08-22T04:01:00+00:00", next_date: null, next_date_kind: null,
});

function record(items: OfficialMeasure[]) {
  return {
    source: "official", built_at: "2026-12-01T18:05:00+00:00", as_of: "2026-12-01T18:05:00+00:00",
    coverage: { csms: { documents: 100, from: "2026-09-15", to: "2026-12-01" } },
    labels: { s232: "Section 232 (national security)", s338: "Section 338 (discrimination)" }, total: items.length,
    facets: { instrument: { s232: 1, s338: 1 }, stage: { proposal: 0, passed: 1, in_force: 1 }, countries: ["CA"] },
    items,
  };
}

describe("the official record on Explore", () => {
  it("lists measures with where they stand, and opens each one's dated, linked documents", async () => {
    const calls = stubApi((_m, p) => (p.startsWith("/v2/official") ? record([measure({}), CANADA]) : undefined));
    renderAt("/explore", null);
    expect(await screen.findByRole("heading", { name: "US trade measures, 2025 to today." })).toBeTruthy();
    // what the record is read from, in a line; the account of it waits behind the mark
    expect(screen.getByText(/^Read from official documents only\. Each step is dated and links to its document\.$/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "About the official record" })).toHaveAccessibleDescription(/read by rules, never from the news/);
    const poly = await screen.findByRole("article", { name: /Polysilicon/ });
    expect(within(poly).getByText("Decided 6 Aug 2026; starts 4 Dec 2026")).toBeTruthy();
    expect(within(poly).getByText(/All trading partners · Next official date: 4 Dec 2026, duties start/)).toBeTruthy();
    expect(within(poly).getByText("50%")).toBeTruthy();
    await userEvent.click(within(poly).getByText("Timeline: 3 entries"));
    expect(within(poly).getByRole("link", { name: /Section 232 National Security Investigation/ }).getAttribute("href"))
      .toBe("https://www.federalregister.gov/d/2025-13100");
    const ca = screen.getByRole("article", { name: /Canadian/ });
    expect(within(ca).getByText("In force since 22 Aug 2026")).toBeTruthy();
    // how it is known to be in force is said with its documents, not on every row of the list
    expect(ca).not.toHaveTextContent("CBP's own notices");
    await userEvent.click(within(ca).getByRole("button", { name: /^Timeline: \d+ entr/ }));
    expect(within(ca).getByText("CBP's own notices confirm the duties are collected.")).toBeTruthy();
    // what the record holds of CBP's messages is behind the mark beside the count
    expect(screen.getByRole("button", { name: "What the record holds of CBP's messages" })).toHaveAccessibleDescription(/^CBP messages since 15 Sep 2026/);
    expect(calls[0].path).toBe("/v2/official?limit=30&offset=0&status=active");
  });

  it("sends the filters and the search to the API", async () => {
    const calls = stubApi((_m, p) => (p.startsWith("/v2/official") ? record([CANADA]) : undefined));
    renderAt("/explore", null);
    await screen.findByRole("article", { name: /Canadian/ });
    await userEvent.click(screen.getByRole("button", { name: "In force" }));
    await waitFor(() => expect(calls.at(-1)!.path).toContain("stage=in_force"));
    await userEvent.selectOptions(screen.getByLabelText("Country"), "CA");
    await waitFor(() => expect(calls.at(-1)!.path).toContain("country=CA"));
    await userEvent.click(screen.getByRole("button", { name: "Both" }));
    await waitFor(() => expect(calls.at(-1)!.path).not.toContain("status="));
    await userEvent.type(screen.getByLabelText("Words in the title"), "motor{Enter}");
    await waitFor(() => expect(calls.at(-1)!.path).toContain("q=motor"));
  });

  it("says so when no record has been built on the server", async () => {
    stubApi((_m, p) => (p.startsWith("/v2/official") ? { ...record([]), source: "none", built_at: null, labels: {} } : undefined));
    renderAt("/explore", null);
    expect(await screen.findByText(/has not been built on this server yet/)).toBeTruthy();
  });

  it("keeps the 2018-2024 duty cases one tab away", async () => {
    stubApi((_m, p) => (p.startsWith("/v2/official") ? record([CANADA]) : p.startsWith("/v2/measures") ? { as_of: "2024-12-30", total: 0, items: [] }
      : p === "/v2/countries" ? { items: [], eu_members: [] } : undefined));
    renderAt("/explore", null);
    await screen.findByRole("article", { name: /Canadian/ });
    expect(screen.getByRole("link", { name: "Official record, 2025 on" }).getAttribute("aria-current")).toBe("page");
    await userEvent.click(screen.getByRole("link", { name: /^Duty cases, to/ }));
    expect(await screen.findByRole("heading", { name: "US duty cases, to the end of 2024." })).toBeTruthy();
    expect(screen.getByRole("link", { name: /^Duty cases, to/ }).getAttribute("aria-current")).toBe("page");
  });
});

/* Measures as GET /v2/official sent them from the record built 2026-12-10 (tests/fixtures). */
const ONE = ones as unknown as Record<string, OfficialMeasure>;

describe("a measure's official dates and what a model read, on Explore", () => {
  it("lists each official date with how it stands: ahead, closed on its day, or closed by a later document", async () => {
    stubApi((_m, p) => (p.startsWith("/v2/official") ? record([ONE["adcvd-c-570-244"]]) : undefined));
    renderAt("/explore", null);
    const fence = await screen.findByRole("article", { name: /Wooden Fence Components/ });
    expect(fence.querySelector(".small.muted")).toHaveTextContent("China · Next official date: 15 Mar 2027, Commerce's preliminary determination due");
    await userEvent.click(within(fence).getByText("Official dates: 4, 1 ahead"));
    const rows = [...fence.querySelectorAll<HTMLElement>("li.timeline-row[class*=d-]")];
    expect(rows.map((r) => r.className.replace("timeline-row ", ""))).toEqual(["d-closed", "d-closed", "d-closed", "d-upcoming"]);
    // a conference is over on its own day
    expect(rows[0]).toHaveTextContent(/^16 Oct 2026ClosedUSITC staff conference$/);
    // a determination's day went by and its notice came the next day
    expect(rows[1]).toHaveTextContent("30 Nov 2026ClosedUSITC determination was dueClosed by Wooden Fence Components From China; Determinations, 1 Dec 2026");
    expect(within(rows[1]).getByRole("link")).toHaveAttribute("href", expect.stringContaining("2026-24415"));
    // reckoned by rule, then moved by a notice before its day: said as the date it was
    expect(rows[2]).toHaveTextContent("7 Jan 2027ClosedCommerce's preliminary determination dueSet by rule: 65 days after the initiation on 3 Nov 2026; closed by");
    expect(rows[2]).not.toHaveTextContent("was due");
    expect(rows[3]).toHaveTextContent(/^15 Mar 2027AheadCommerce's preliminary determination due$/);
    // the three lists open from one row, one at a time
    const dates = within(fence).getByRole("button", { name: "Official dates: 4, 1 ahead" });
    expect(dates).toHaveAttribute("aria-expanded", "true");
    await userEvent.click(within(fence).getByRole("button", { name: /^Timeline: \d+ entr/ }));
    expect(dates).toHaveAttribute("aria-expanded", "false");
    expect(fence.querySelectorAll("li.timeline-row[class*=d-]")).toHaveLength(0);
    expect(fence.querySelectorAll("li.timeline-row").length).toBeGreaterThan(0);
  });

  it("says a date whose notice is awaited, and one that passed with no document since", async () => {
    // the same measure's dates as the API gives them on 1 December (a notice awaited), and a comment period over with none since
    const [conf, det, , ahead] = ONE["adcvd-c-570-244"].dates;
    const awaited: OfficialMeasure = { ...ONE["adcvd-c-570-244"], dates: [conf, { ...det, status: "due", closed_at: null, closed_by: null }, ahead] };
    const [comments] = ONE["s301-ustr-2026-0364"].dates;
    const vn: OfficialMeasure = { ...ONE["s301-ustr-2026-0364"], dates: [{ ...comments, status: "passed", closed_at: null, closed_by: null }] };
    stubApi((_m, p) => (p.startsWith("/v2/official") ? record([awaited, vn]) : undefined));
    renderAt("/explore", null);
    const fence = await screen.findByRole("article", { name: /Wooden Fence Components/ });
    await userEvent.click(within(fence).getByText("Official dates: 3, 1 ahead"));
    const due = fence.querySelector<HTMLElement>("li.d-due")!;
    expect(due).toHaveTextContent("30 Nov 2026Notice awaitedUSITC determination due: no notice printed yet (it may still be printed until 9 Dec 2026)");
    expect(due).not.toHaveTextContent(/passed/i);
    const viet = screen.getByRole("article", { name: /Vietnam's Acts/ });
    await userEvent.click(within(viet).getByText("Official dates: 1"));
    expect(viet.querySelector("li.d-passed")).toHaveTextContent("2 Jul 2026Passedcomments closed: no document since");
  });

  it("keeps what a model read behind its own heading, with each value's words and a count of the dates not listed", async () => {
    stubApi((_m, p) => (p.startsWith("/v2/official") ? record([ONE["adcvd-a-570-198"], ONE["export_control-rin-0694-ak59"], CANADA]) : undefined));
    renderAt("/explore", null);
    const fence = await screen.findByRole("article", { name: /Temporary Steel Fencing/ });
    const opener = within(fence).getByRole("button", { name: "Read by a model from its documents: 4 rates, 8 dates" });
    expect(within(fence).queryByRole("group", { name: "Read by a model from its documents" })).toBeNull();
    // a closed row carries no mark: a list of thirty would carry thirty
    expect(screen.queryByRole("button", { name: "How good a model's reading is" })).toBeNull();
    await userEvent.click(opener);
    const read = within(fence).getByRole("group", { name: "Read by a model from its documents" });
    // how good a reading is, and what a model read otherwise than the record, wait behind the mark beside the open values
    expect(within(fence).getByRole("button", { name: "How good a model's reading is" })).toHaveAccessibleDescription(
      /^A model read these where our rules hold no such value; .* On 80 test documents, all of its rates, 96% of its countries and 89\.7% of its dates were right\. .* A model read other dates in one of its documents; the record's are shown\.$/);
    expect(read.querySelector("h4")).toBeNull();                              // the opener is its heading
    expect(read).toHaveTextContent("Rates");
    expect(within(read).getByRole("button", { name: "Show all 4" })).toBeInTheDocument();
    expect(read).toHaveTextContent("Starts");
    expect(read).toHaveTextContent("Ends");
    expect(read).toHaveTextContent("And 24 more dates read from its documents: past deadlines, hearings and USITC steps.");
    expect(read).not.toHaveTextContent("A model read these where our rules hold no such value");      // not a paragraph under the values
    // countries, after the record's own
    const ec = screen.getByRole("article", { name: "Additions to the Entity List" });
    await userEvent.click(within(ec).getByText("Read by a model from its documents: 3 countries"));
    const values = within(ec).getByRole("group", { name: "Read by a model from its documents" });
    expect([...values.querySelectorAll("details.mv > summary")].map((s) => s.textContent)).toEqual(["Malaysia", "Singapore", "Thailand"]);
    // a measure with no value a model read has no such heading
    expect(screen.getByRole("article", { name: /Canadian/ })).not.toHaveTextContent("Read by a model");
  });
});

describe("where", () => {
  it("names the countries, and cuts a long list to its first names and a count", () => {
    expect(where(measure({}))).toBe("All trading partners");
    expect(where(measure({ all_partners: false, countries: ["CA", "MX"] }))).toBe("Canada, Mexico");
    expect(where(measure({ all_partners: false, countries: [] }))).toBe("Countries not stated");
    expect(where(measure({ all_partners: false, countries: ["DZ", "AO", "AR", "AU", "BD", "BR", "KH", "CA"] }))).toBe("Algeria, Angola, Argentina, Australia, Bangladesh, Brazil and 2 more");
  });
});

describe("standing", () => {
  it("reads the stage and the dates", () => {
    expect(standing(measure({ stage: "proposal", passed_at: null, effective_at: null }))).toBe("Proposed 16 Jul 2025");
    expect(standing(measure({ effective_at: null }))).toBe("Decided 6 Aug 2026");
    expect(standing(measure({ status: "ended", ended_at: "2026-02-20T12:00:00+00:00" }))).toBe("Ended 20 Feb 2026");
  });
});
