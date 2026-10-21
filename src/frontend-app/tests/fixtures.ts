import type { BriefItem, EventList, EventSummary, ProfileDraft, Profile, Vocab, Brief } from "../src/types";

export const vocab: Vocab = {
  markets: ["US", "EU", "GB", "JP", "AU"],
  implementers: ["US", "EU", "GB", "JP", "AU", "CN", "CA", "BR", "other", "unknown"],
  instrument_groups: ["import_barrier", "trade_defence"],
  directions: ["restrictive", "liberalising"],
  stages: ["rumor", "proposal", "passed", "in_force"],
  severities: ["low", "medium", "high"],
  impact_channels: ["landed_cost", "supply_access", "compliance", "market_access", "lead_time"],
  roles: ["importer", "exporter", "both"],
  sectors: ["metals", "textiles_apparel"],
  triggers: ["stage_advanced"],
  action_codes: [{ code: "check_landed_cost", title: "Check landed cost" }],
  hs_chapters: { "64": "Footwear", "70": "Glass and glassware", "72": "Iron and steel" },
  labels: {
    stage: { rumor: "Rumor", proposal: "Proposal", passed: "Passed", in_force: "In force" },
    instrument_group: { import_barrier: "Import barrier", trade_defence: "Trade defence" },
    impact_channel: { landed_cost: "Landed cost" },
    country: { US: "United States", BR: "Brazil", CA: "Canada", CN: "China", other: "Other countries" },
    role: { importer: "Importer", exporter: "Exporter", both: "Importer and exporter" },
    sector: { metals: "Metals", textiles_apparel: "Textiles, apparel and footwear" },
  },
  default_as_of: "2026-10-19",
  horizon_days: 56,
};

export const summary: EventSummary = {
  event_id: "ev-1",
  title: "United States: import barrier on all goods from Brazil",
  implementer: "US",
  affected_markets: ["BR"],
  instrument_group: "import_barrier",
  direction: "restrictive",
  product_text: "Imports from Brazil, including footwear and apparel",
  hs_codes: [],
  product_scope: "all_products",
  sectors: ["all_goods"],
  impact_channel: "landed_cost",
  stage: "in_force",
  severity: "medium",
  prob_in_force_within_8w: 0.95,
  expected_effective_date: null,
  measure_summary: "Section 301 tariffs took effect.",
  first_seen: "2026-09-20",
  last_updated: "2026-10-18",
  version_count: 2,
  evidence_count: 1,
  settled: false,
  synthetic: true,
};

export const briefItem: BriefItem = {
  event: summary,
  match: { score: 0.49, relevance: "direct", side: "import", product_match: "all_products", reasons: ["United States is your home market", "applies to all goods"] },
  change: { kind: "stage_advanced", kinds: ["stage_advanced"], label: "Stage ↑ Passed → In force", from_version: 1, to_version: 2, from_stage: "passed", to_stage: "in_force", from_prob: 0.8, to_prob: 0.95 },
  impact_channel: "landed_cost",
  action: { code: "check_landed_cost", title: "Check landed cost", text: "Recompute landed cost for footwear." },
  evidence: [
    { gkg_record_id: "g1", url: "https://example.com/a", source: "example.com", title: "Tariffs on Brazil take effect", available_at: "2026-10-14T14:00:00Z", text_source: "full_text", synthetic: false },
  ],
};

export const eventList: EventList = {
  items: [summary],
  total: 1,
  limit: 20,
  offset: 0,
  as_of: "2026-10-19",
  meta: { demo_data: true, seed: "events.jsonl", note: "Includes synthetic demo data." },
};

export const draft: ProfileDraft = {
  raw_text: "We import leather footwear from Brazil",
  parse_method: "rules",
  notes: [],
  role: "importer",
  home_market: "US",
  counterpart_countries: ["BR"],
  hs_codes: [{ code: "6403", label: "Footwear, leather uppers", sector: "textiles_apparel" }],
  sectors: ["textiles_apparel"],
};

export const profile: Profile = {
  ...draft,
  profile_id: "pf-abc",
  confirmed: true,
  created_at: "2026-10-21T00:00:00Z",
  updated_at: "2026-10-21T00:00:00Z",
};

export const brief: Brief = {
  profile_id: "pf-abc",
  profile_confirmed: true,
  as_of: "2026-10-19",
  brief_date: "2026-10-19",
  window_start: "2026-10-12",
  window_end: "2026-10-18",
  new_or_changed: [briefItem],
  still_watching: [],
  counts: { matched: 1, new: 0, changed: 1, watching: 0 },
  meta: { demo_data: true, seed: "events.jsonl", note: "Includes synthetic demo data." },
};

type Route = [method: string, pattern: RegExp, body: unknown, status?: number];

/** A fetch stub that answers by method and URL, and records every call. */
export function fakeFetch(routes: Route[]) {
  const calls: { method: string; url: string; body?: unknown }[] = [];
  const fn = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    calls.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const hit = routes.find(([m, rx]) => m === method && rx.test(url));
    if (!hit) return new Response(JSON.stringify({ detail: `no route for ${method} ${url}` }), { status: 404 });
    return new Response(JSON.stringify(hit[2]), { status: hit[3] ?? 200, headers: { "content-type": "application/json" } });
  };
  return { fn, calls };
}
