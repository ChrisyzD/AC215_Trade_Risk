// Mirrors src/api-service/src/trade_risk_api/models.py. Keep the two in step.

export type Stage = "rumor" | "proposal" | "passed" | "in_force";
export type Severity = "low" | "medium" | "high";
export type Role = "importer" | "exporter" | "both";
export type ParseMethod = "gemini" | "rules" | "rules_fallback";

export interface Meta {
  demo_data: boolean;
  seed: string;
  note: string;
}

export interface EvidenceItem {
  gkg_record_id: string;
  url: string;
  source: string;
  title: string | null;
  available_at: string;
  text_source: string;
  synthetic: boolean;
}

export interface EventVersion {
  version_no: number;
  as_of: string;
  horizon_end: string;
  stage: Stage;
  severity: Severity;
  prob_in_force_within_8w: number;
  probability_rationale: string;
  expected_effective_date: string | null;
  already_in_force_at_issue: boolean;
  measure_summary: string;
  evidence_ids: string[];
  source_alert_ids: string[];
  synthetic: boolean;
}

export interface EventSummary {
  event_id: string;
  title: string;
  implementer: string;
  affected_markets: string[];
  instrument_group: string;
  direction: "restrictive" | "liberalising";
  product_text: string;
  hs_codes: string[];
  product_scope: "specific" | "all_products";
  sectors: string[];
  impact_channel: string | null;
  stage: Stage;
  severity: Severity;
  prob_in_force_within_8w: number;
  expected_effective_date: string | null;
  measure_summary: string;
  first_seen: string;
  last_updated: string;
  version_count: number;
  evidence_count: number;
  settled: boolean;
  synthetic: boolean;
}

export interface Settlement {
  settled_at: string;
  outcome: "in_force" | "not_in_force" | "withdrawn" | "unresolved";
  actual_effective_date: string | null;
  source: string;
  note: string;
}

export interface TimelineItem {
  at: string;
  kind: "evidence" | "version" | "settlement";
  ref_id: string;
  label: string;
  synthetic: boolean;
}

export interface EventDetail extends EventSummary {
  versions: EventVersion[];
  evidence: EvidenceItem[];
  gta: { status: "unlinked" | "linked"; intervention_id: string | null; url: string | null };
  settlement: Settlement | null;
  provenance: { kind: "baseline" | "synthetic"; baseline_run: string | null; hs_source: string };
  timeline: TimelineItem[];
  as_of: string;
}

export interface EventList {
  items: EventSummary[];
  total: number;
  limit: number;
  offset: number;
  as_of: string;
  meta: Meta;
}

export interface EventFilter {
  market?: string | null;
  implementer?: string | null;
  instrument_group?: string | null;
  stage?: string | null;
  severity?: string | null;
  direction?: string | null;
  hs?: string | null;
  sector?: string | null;
  q?: string | null;
}

export interface SearchResult extends EventList {
  query: string;
  interpreted: EventFilter;
  method: ParseMethod;
}

export interface HSCodeLabel {
  code: string;
  label: string;
  sector: string | null;
}

export interface ProfileFields {
  role: Role;
  home_market: string;
  counterpart_countries: string[];
  hs_codes: HSCodeLabel[];
  sectors: string[];
}

export interface ProfileDraft extends ProfileFields {
  raw_text: string;
  parse_method: ParseMethod;
  notes: string[];
}

export interface Profile extends ProfileFields {
  profile_id: string;
  raw_text: string;
  confirmed: boolean;
  parse_method: ParseMethod | null;
  created_at: string;
  updated_at: string;
}

export interface Match {
  score: number;
  relevance: "direct" | "indirect";
  side: "import" | "export";
  product_match: "hs" | "sector" | "all_products" | "undetermined";
  reasons: string[];
}

export interface SuggestedAction {
  code: string;
  title: string;
  text: string;
}

export interface VersionChange {
  kind: string;
  kinds: string[];
  label: string;
  from_version: number | null;
  to_version: number;
  from_stage: Stage | null;
  to_stage: Stage;
  from_prob: number | null;
  to_prob: number;
}

export interface BriefItem {
  event: EventSummary;
  match: Match;
  change: VersionChange;
  impact_channel: string | null;
  action: SuggestedAction;
  evidence: EvidenceItem[];
}

export interface Brief {
  profile_id: string;
  profile_confirmed: boolean;
  as_of: string;
  brief_date: string;
  window_start: string;
  window_end: string;
  new_or_changed: BriefItem[];
  still_watching: BriefItem[];
  counts: { matched: number; new: number; changed: number; watching: number };
  meta: Meta;
}

export interface Alert {
  alert_id: string;
  event_id: string;
  title: string;
  trigger: string;
  trigger_label: string;
  issued_at: string;
  from_stage: Stage | null;
  to_stage: Stage;
  from_prob: number | null;
  to_prob: number;
  expected_effective_date: string | null;
  days_to_effective: number | null;
  severity: Severity;
  impact_channel: string | null;
  match: Match;
  action: SuggestedAction;
  measure_summary: string;
  synthetic: boolean;
}

export interface AlertList {
  profile_id: string;
  as_of: string;
  since: string | null;
  items: Alert[];
  meta: Meta;
}

export interface ReportCardCell {
  key: string;
  issued: number;
  eligible: number;
  materialized: number;
  hit_rate: number | null;
  mean_predicted_prob: number | null;
  brier: number | null;
  baseline_brier: number | null;
  median_lead_time_days: number | null;
}

export interface CalibrationBin {
  lo: number;
  hi: number;
  n: number;
  mean_predicted: number | null;
  observed_rate: number | null;
}

export interface ReportCard {
  as_of: string;
  settled_events: number;
  totals: ReportCardCell;
  by_market: ReportCardCell[];
  by_instrument: ReportCardCell[];
  calibration: {
    model: CalibrationBin[];
    baseline: CalibrationBin[];
    model_brier: number | null;
    baseline_brier: number | null;
    baseline_description: string;
  };
  pending: { events: number; warnings: number; eligible: number; earliest_settlement: string | null };
  eligibility_rule: string;
  demo_data: true;
  note: string;
}

export interface Vocab {
  markets: string[];
  implementers: string[];
  instrument_groups: string[];
  directions: string[];
  stages: Stage[];
  severities: Severity[];
  impact_channels: string[];
  roles: Role[];
  sectors: string[];
  triggers: string[];
  action_codes: { code: string; title: string }[];
  hs_chapters: Record<string, string>;
  labels: Record<string, Record<string, string>>;
  default_as_of: string;
  horizon_days: number;
}

export interface Health {
  status: string;
  version: string;
  llm: "gemini" | "rules";
  seed: { events: number; default_as_of: string; data_through: string };
}
