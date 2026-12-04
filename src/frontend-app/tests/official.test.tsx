import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { standing } from "../src/components/Official";
import type { OfficialMeasure } from "../src/types";
import { renderAt, stubApi } from "./helpers";

function measure(over: Partial<OfficialMeasure>): OfficialMeasure {
  return {
    measure_id: "s232-fr-2025-13100", aliases: [], instrument: "s232", instrument_label: "Section 232 (national security)",
    title: "Adjusting Imports of Polysilicon and Its Derivatives Into the United States", product: "Polysilicon", kind: null,
    countries: [], all_partners: true, stage: "passed", status: "active", in_force_evidence: null,
    first_seen_at: "2025-07-16T12:00:00+00:00", last_event_at: "2026-11-12T16:38:25+00:00",
    proposed_at: "2025-07-16T12:00:00+00:00", passed_at: "2026-08-06T21:00:00+00:00",
    effective_at: "2026-12-04T05:01:00+00:00", in_force_at: null, in_transit_until: null, ended_at: null,
    next_date: "2026-12-04T05:01:00+00:00", next_date_kind: "scheduled_effective", rates: [50], hs: [], ch99: [],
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
    const poly = await screen.findByRole("article", { name: /Polysilicon/ });
    expect(within(poly).getByText("Decided 6 Aug 2026; starts 4 Dec 2026")).toBeTruthy();
    expect(within(poly).getByText(/All trading partners · Next: duties start 4 Dec 2026/)).toBeTruthy();
    expect(within(poly).getByText("50%")).toBeTruthy();
    await userEvent.click(within(poly).getByText("Timeline: 3 entries"));
    expect(within(poly).getByRole("link", { name: /Section 232 National Security Investigation/ }).getAttribute("href"))
      .toBe("https://www.federalregister.gov/d/2025-13100");
    const ca = screen.getByRole("article", { name: /Canadian/ });
    expect(within(ca).getByText("In force since 22 Aug 2026")).toBeTruthy();
    expect(within(ca).getByText(/Canada · CBP's own notices confirm the duties are collected\./)).toBeTruthy();
    expect(screen.getByText(/CBP messages since 15 Sep 2026/)).toBeTruthy();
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

describe("standing", () => {
  it("reads the stage and the dates", () => {
    expect(standing(measure({ stage: "proposal", passed_at: null, effective_at: null }))).toBe("Proposed 16 Jul 2025");
    expect(standing(measure({ effective_at: null }))).toBe("Decided 6 Aug 2026");
    expect(standing(measure({ status: "ended", ended_at: "2026-02-20T12:00:00+00:00" }))).toBe("Ended 20 Feb 2026");
  });
});
