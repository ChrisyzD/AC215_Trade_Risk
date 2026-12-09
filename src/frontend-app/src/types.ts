// Mirrors api-service /v2 (src/api-service/src/trade_risk_api/v2/views.py).

export type Status = "active" | "news_only" | "in_force" | "ended";
export type StepState = "done" | "no" | "next" | "todo" | "reported";

/** `from`: the words in the user's description this item was read from (null when we cannot point at them). */
export interface Country { code: string; name: string; from?: string | null }
export interface Product {
  label: string;
  hs: string[];
  /** "name": picked from a list, so it matches cases by name, not every case under its HS heading. */
  match?: "any" | "name";
  source?: string;
  from?: string | null;
}

export interface Order { date?: string; lead_weeks?: number }

/** Kept in localStorage; sent with every request. */
export interface Profile {
  role: "importer" | "exporter";
  home: string;
  origins: Country[];
  products: Product[];
  order: Order;
  raw_text: string;
  created_week?: string;
  order_from?: string | null;
  /** The trade as read from the words (POST /v2/profile/read): what the news is matched on. */
  matching?: MatchingProfile;
  /** Items of the reading the user dropped ("b:<label>", "s:<label>"). */
  dropped?: string[];
  /** Measures followed whatever the goods, and measures the user said do not touch them. */
  follow?: string[];
  mute?: string[];
}

export interface ProfileDraft extends Omit<Profile, "created_week" | "follow" | "mute"> {
  method: string;
  notes: string[];
}

export type Patch =
  | { op: "replace_product"; label: string; product: Product }
  | { op: "add_origin"; origin: Country }
  | { op: "order"; order: Order }
  | { op: "skip" };

export interface Question {
  id: string;
  text: string;
  why: string;
  options: { label: string; detail: string; patch: Patch }[];
}

export interface Preview {
  as_of: string;
  week: string;
  open: number;
  with_number: number;
  followed_open: number;
  per_product: { label: string; count: number }[];
  measures: Pick<Summary, "id" | "title" | "status" | "number" | "touches" | "steps" | "next" | "countries">[];
  questions: Question[];
}

export interface Numbers {
  week: string;
  target: string;
  label: string;
  own_date: boolean;
  main: number;
  second: number;
  p8_main: number;
  p8_second: number;
  p8_main_prev: number | null;
  p8_second_prev: number | null;
  main_prev: number | null;
  words: string;
  change: "up" | "down" | "none" | "first";
}

export interface Action { text: string; detail: string; by: string | null }

export interface Summary {
  id: string;
  title: string;
  product: string;
  kind: string;
  implementer: string;
  countries: Country[];
  hs: string[];
  status: Status;
  coverage: "covered" | "outside";
  touches: string;
  touches_origins: string[];
  followed?: boolean;
  number: Numbers | null;
  steps: { done: number; total: number; next: number | null; states: StepState[] };
  next: { label: string; when: string; due: string | null } | null;
  line: string;
  action: Action;
  settled: { outcome: "in_force" | "ended"; date: string } | null;
  reason?: string;
  reasons?: string[];
  we_said?: { week: string; p: number; by: string } | null;
}

export interface Step {
  key: string;
  label: string;
  state: StepState;
  when: string;
  detail: string;
  precise: string;
  due: string | null;
}

export interface CurvePoint { date: string; main: number; second: number }

export interface Band {
  from_week: number;
  to_week: number | null;
  weekly: number;
  from_date: string;
  to_date: string | null;
}

export interface Why {
  stage: string;
  stage_label: string;
  weeks_in_stage: number;
  stage_start: string;
  pattern: Band[];
  current_band: Omit<Band, "from_date" | "to_date"> | null;
  quiet_until: string | null;
  comparable: { reached: number; ended: number; in_force: number } | null;
  train_cases: number;
  fit_before: string;
  past_outlook: CurvePoint[];
}

export interface OfficialItem {
  date: string;
  known_at: string;
  agency: "ITC" | "Commerce";
  headline: string;
  precise: string;
  title: string;
  url: string;
  document_number: string;
  step: boolean;
  source: string;
}

export interface NewsItem { first_seen: string; source: string; title: string; url: string | null; linked_by: string }

export interface HistoryItem { week: string; until: string; p8: number; p8_second: number; reason: string }

export interface CalBin {
  label: string;
  lo: number;
  hi: number;
  n: number;
  said: number | null;
  observed: number | null;
  note: string | null;
}

export interface SettledView {
  outcome: "in_force" | "ended";
  date: string;
  said_on: string | null;
  rows: { label: string; date: string; main: number; second: number }[];
  curve: CurvePoint[];
  verdict?: string;
  closer?: "main" | "second" | null;
}

export interface Measure extends Summary {
  touches_you: boolean;
  touches_detail: { goods: string[]; origins: Country[] } | null;
  steps_detail: Step[];
  curve: CurvePoint[];
  target: { date: string; label: string; own: boolean };
  why: Why | null;
  evidence: { official: OfficialItem[]; news: NewsItem[]; news_lead_days: number | null; last_news: string | null };
  history: HistoryItem[];
  calibration: { bins: CalBin[]; band: CalBin | null; second_band: CalBin | null; rows: number };
  settled_view: SettledView | null;
  models: Record<string, { label: string }>;
  provenance: {
    official_records: number;
    news: number;
    train_cases: number | null;
    folds: number[];
    export_created_at: string;
    code_version: string;
    investigations: string[];
    news_linking: string;
  };
}

export interface Brief {
  as_of: string;
  week: string;
  changed: Summary[];
  watching: Summary[];
  settled: Summary[];
  track_note: { band: string; happened: number; n: number } | null;
  quiet_next: { label: string; when: string; due: string | null } | null;
  target: { date: string; label: string; own: boolean } | null;
}

export interface AlertItem {
  id: string;
  week: string;
  kind: "step" | "in_force" | "ended" | "crossed" | "deadline";
  what: string;
  when: string;
  measure: string;
  title: string;
  touches: string;
  number: Numbers | null;
  action: Action;
  line: string;
}

export interface Calibration { bins: CalBin[]; rows: number; events: number; log_loss: number | null; brier: number | null }

export interface TrackRecord {
  as_of: string;
  scored_from: string;
  main: Calibration;
  second: Calibration;
  baseline: Calibration;
  by_type: Record<string, { label: string; rows: number; events: number; log_loss: number | null; brier: number | null; cases: number }>;
  settled: { id: string; title: string; outcome: "in_force" | "ended"; date: string; said_on: string | null; said_main: number | null; said_second: number | null }[];
  cases: number;
  horizon_weeks: number;
  models: Record<string, { name: string; label: string }>;
}

/** The news line's track record (GET /v2/track-record/news, step 4 of the plan): every forecast issued on the news,
 *  frozen when issued and settled by the official record when due. Live, not as of a date. */
export type NewsQuestionKey = "q1" | "q2" | "q3_date" | "q3_rate";
export type NewsOutcome = "happened" | "did_not_happen" | "void" | "due" | "not_due";
export type NewsOutcomeFilter = "settled" | "happened" | "did_not_happen" | "void" | "pending";
/** One probability range (the cards' words): how many were given in it, how many of those are not settled yet, were
 *  scored (settled as happened or not) and came true. */
export interface NewsTrackBin {
  label: string; lo: number; hi: number; given: number; pending: number; scored: number; came_true: number; said: number | null;
}
export interface NewsTrackScores { bins: NewsTrackBin[]; given: number; scored: number; came_true: number; brier: number | null }
export interface NewsTrackCounts {
  issued: number;
  /** the same forecast on several threads counts once; this is how many threads showed them */
  threads: number;
  measures: number;
  storylines: number;
  settled: number;
  happened: number;
  did_not_happen: number;
  void: number;
  /** due, waiting for the next settlement run */
  due: number;
  not_due: number;
  next_due: string | null;
}
export interface NewsTrackQuestion extends NewsTrackCounts {
  question: NewsQuestionKey;
  name: string;
  asks: string;
  forecast: NewsTrackScores;
  baselines: (NewsTrackScores & { name: string; label: string; about: string })[];
}
export interface NewsTrackItem {
  forecast_id: string;
  question: NewsQuestionKey;
  name: string;
  text: string;
  window_days: number | null;
  issued_at: string;
  due: string;
  p: number | null;
  word: string | null;
  baselines: Record<string, number | null>;
  model: string;
  measure_id: string | null;
  /** the measure's title, or what a news-only storyline's reports were about */
  title: string | null;
  threads: number;
  outcome: NewsOutcome;
  y: number | null;
  settled_at: string | null;
  /** the outcome in words, from the settlement's evidence */
  result: string;
  documents: { date: string; title: string | null; url: string | null; source: string | null; stage: string | null }[];
}
export interface NewsTrack extends NewsTrackCounts {
  source: "log" | "none";
  as_of: string;
  days: number;
  first_issued: string | null;
  last_issued: string | null;
  last_settled: string | null;
  /** what priced the forecasts, and how many each */
  models: Record<string, number>;
  questions: NewsTrackQuestion[];
  record_built_at: string | null;
  total: number;
  limit: number;
  offset: number;
  items: NewsTrackItem[];
}

export interface Meta {
  default_as_of: string;
  data_starts: string;
  data_ends: string;
  sealed_from: string;
  cases: number;
  track: string;
  models: Record<string, { name: string; label: string }>;
  export_created_at: string;
  code_version: string;
  example: { as_of: string | null; measure?: string; text: string; order_text: string };
}

export interface ListResult { as_of: string; total: number; items: Summary[]; limit?: number; offset?: number }

/** The official record (GET /v2/official): US measures from 2025 on, from official documents only. */
export type OfficialStage = "proposal" | "passed" | "in_force";
export interface OfficialEvent {
  at: string | null;
  date: string;
  /** proposal, passed, in_force, ended, procedural; "scheduled" for a start or vote still ahead */
  stage: string | null;
  source: string;
  source_label: string;
  doc_id: string | null;
  title: string;
  url: string | null;
  note: string | null;
}
export interface OfficialMeasure {
  measure_id: string;
  aliases: string[];
  instrument: string;
  instrument_label: string;
  title: string;
  product: string;
  kind: string | null;
  countries: string[];
  all_partners: boolean;
  stage: OfficialStage;
  status: "active" | "ended";
  /** cbp: CBP's own record confirms collection; text: only the signed text gives the start; order; rule */
  in_force_evidence: string | null;
  first_seen_at: string | null;
  last_event_at: string | null;
  proposed_at: string | null;
  passed_at: string | null;
  effective_at: string | null;
  in_force_at: string | null;
  in_transit_until: string | null;
  /** the end the decision states (a Section 122 surcharge's 150 days), if any */
  expires_at?: string | null;
  ended_at: string | null;
  next_date: string | null;
  next_date_kind: string | null;
  rates: number[];
  hs: string[];
  ch99: string[];
  n_documents: number;
  needs_review: boolean;
  review_reasons: string[];
  timeline: OfficialEvent[];
}
export interface OfficialList {
  source: "official" | "none";
  built_at: string | null;
  as_of: string | null;
  coverage: Record<string, { documents?: number; from?: string; to?: string } | null | Record<string, unknown>>;
  labels: Record<string, string>;
  total: number;
  facets: { instrument: Record<string, number>; stage: Record<string, number>; countries: string[] };
  items: OfficialMeasure[];
}

export interface SearchResult extends ListResult {
  query: string;
  interpreted: { origins: Country[]; products: Product[]; status: Status | null; method: string };
}

/** A GDELT story judged for this user by the fine-tuned relevance model (POST /v2/stories). */
/** Why a story reached the model: the user's lane it touches and how (docs/matching/SPEC.md). */
export interface StoryMatch {
  relevance: "direct" | "indirect";
  channel: string;
  sign: string;
  goods: string | null;
  reason: string;
  lane: { good: string; use: string; origin: string | null; dest: string | null; side: "buy" | "sell" | "compete" };
}

export interface Story {
  id: string;
  title: string;
  source: string;
  url: string;
  crawl_time: string;
  category: "policy" | "disruption";
  summary: string;
  countries: string[];
  stage: string | null;
  chokepoint: string | null;
  /** Layer 3's reading of the shown report: the facts a row's key-facts block prints. */
  instrument?: string | null;
  implementers?: string[] | null;
  affected?: string[] | null;
  products?: string | null;
  hs_codes?: string[] | null;
  effective_date?: string | null;
  place?: string | null;
  disruption_type?: string | null;
  direction?: string | null;
  relevance: "direct" | "indirect" | "none" | null;
  urgency: "high" | "medium" | "low" | null;
  touches: string;
  why: string;
  match: StoryMatch;
  /** The user's other goods and routes the report touches. */
  also?: StoryMatch[];
  storyline: Storyline;
  /** What an experienced trader would check, for this user and this storyline. */
  consider?: string[];
  similar: { id: string; title: string; source: string; url: string; crawl_time?: string }[];
}

/** Reports of one development grouped into events, the events at different stages linked. */
export interface Storyline {
  id: string;
  reports: number;
  first_seen: string;
  last_seen: string;
  sources: string[];
  events: { event_id: string; stage: string | null; first_seen: string; reports: number; title: string }[];
  /** How likely the next stage is within `days`, as a comparison with the usual for the stage; null when there is no
   *  ladder to climb. */
  /** How many sources in all; `sources` lists at most twelve. */
  sources_n?: number;
  /** The three questions that apply to a thread about a US measure (step 3 of the plan), each with its probability.
   *  The card shows only `q2` (PLAN_V2, step 1). */
  questions?: ForecastQuestion[];
  /** For a thread about a US measure with no official document: `k` of `n` past storylines like it (`similar` says
   *  which) got one within `window_days`. Counts, not a probability. */
  history?: { k: number; n: number; window_days: number; cell: string; similar: string } | null;
  /** Reports in the last 24 hours and in the 24 before, and per `step_hours` over the last two days, oldest first. */
  activity?: { last24h: number; prev24h: number; series?: number[]; step_hours?: number } | null;
  /** The storyline in a few words, countries as `{CODE}`; empty when its reports do not say. */
  topic?: string;
  /** Where it stands: the shown report's own stage. */
  stage?: string | null;
  /** The effective dates the reports give, each with how many state it: the next still to come, and the one passed. */
  /** How many different reports there are, by title: a wire story reprinted is one witness. */
  distinct?: number;
  /** Which way the measure goes, as most reports read it. */
  direction?: string | null;
  /** The data's "now": the time of its newest report. */
  as_of?: string | null;
  upcoming?: { date: string; reports: number } | null;
  since?: { date: string; reports: number } | null;
  /** The report that stands for the thread, the same for every reader: its title, summary and facts. */
  lead?: Pick<Story, "id" | "title" | "source" | "url" | "crawl_time" | "category" | "summary" | "stage" | "chokepoint" | "instrument"
    | "implementers" | "affected" | "products" | "hs_codes" | "effective_date" | "place" | "disruption_type" | "direction"> | null;
  /** Whether `stage` comes from the official record (the thread is linked to a measure in it) or from the reports. */
  stage_source?: "official" | "reports";
  /** The stage the reports give, whatever the official record says. */
  reported_stage?: string | null;
  /** The official US measures the thread is about, as of `as_of`; `links` is empty when no official document is
   *  linked yet. Null when the thread is not about a US measure or no official record is served. */
  official?: { links: OfficialLink[]; more: number; record_built_at: string | null } | null;
}

/** One forecast on a thread: a question, its window, its probability from the base rates, and the past cases behind
 *  it (`k` of `n` came true, from `m` measures or storylines, in the cell `similar` describes). */
export interface ForecastQuestion {
  question: "q1" | "q2" | "q3_date" | "q3_rate";
  text: string;
  window_days: number | null;
  issued_at: string;
  due: string;
  /** the date it is about: the window's end, or the announced date */
  by: string | null;
  p: number | null;
  word: string | null;
  k: number | null;
  n: number | null;
  m: number | null;
  few: boolean;
  cell: string | null;
  similar: string | null;
  measure_id: string | null;
  measure_title: string | null;
  baselines: Record<string, number | null>;
}

/** A measure of the official record that a thread is about, as it stood at the data's now. */
export interface OfficialLink {
  measure_id: string;
  title: string;
  instrument: string;
  instrument_label: string;
  countries: string[];
  all_partners: boolean;
  stage: OfficialStage;
  status: "active" | "ended";
  in_force_evidence: string | null;
  passed_at: string | null;
  effective_at: string | null;
  ended_at: string | null;
  next_date: string | null;
  next_date_kind: string | null;
  /** what the next date is the date of, in the record's words ("Commerce's final determination due") */
  next_date_label?: string | null;
  /** its documents public by then, newest first (at most six) */
  documents: { date: string; source_label: string; title: string; url: string | null; stage: string | null }[];
  n_documents: number;
  as_of: string;
  /** how strongly the best report points to it, how many of the thread's reports do, and on what */
  score: number;
  support: number;
  reasons: string[];
}

/** How one lane of the reader's trade meets an official measure: a heading on the measure's own list, on the list
 *  of a document it shares with other measures, its title or product naming the good, or no goods read for it at all
 *  (then it is matched on the country and the legal basis). */
export interface MeasureMatch {
  goods: "hs4" | "hs4_shared" | "words" | "unstated";
  headings: string[];
  lane: { good: string; use: string; origin: string | null; dest: string | null; side: "buy" | "sell" | "compete" };
}

/** A storyline the linker ties to a measure, with its newest reports. */
export interface MeasureStoryline {
  storyline: string;
  title: string;
  reports: number;
  sources_n: number;
  first_seen: string;
  last_seen: string;
  latest: { id: string; title: string | null; source: string | null; url: string | null; crawl_time: string }[];
}

/** One antidumping or countervailing case of a row that holds several on the same product. */
export interface MeasureCase {
  measure_id: string;
  title: string;
  kind: "AD" | "CVD" | null;
  countries: string[];
  stage: OfficialStage;
  passed_at: string | null;
  effective_at: string | null;
  next_date: string | null;
  next_date_kind: string | null;
  next_date_label?: string | null;
  n_documents: number;
}

/** An official measure on the reader's goods (POST /v2/official), as it stood at the page's time. Antidumping and
 *  countervailing cases on one product are one row: `cases` lists them, and the row is led by the first. */
export interface UserMeasure extends Omit<OfficialLink, "score" | "support" | "reasons"> {
  cases: MeasureCase[] | null;
  product: string | null;
  rates: number[];
  /** HS headings its own documents list (at most twelve of `n_headings`) */
  headings: string[];
  n_headings: number;
  n_headings_shared: number;
  changed_at: string;
  cbp: { date: string; title: string; url: string | null } | null;
  match: MeasureMatch;
  also: MeasureMatch[];
  storylines: MeasureStoryline[];
  n_storylines: number;
  reports: number;
}

export type RecordAlertKind = "first_document" | "step" | "start_date" | "cbp" | "goods";
export type RecordAlertStep = "preliminary" | "passed" | "itc_final" | "in_force" | "ended";

/** One measure's side of an alert: what the moment brought to it and where it stood before and after. `row` is its
 *  row on the first page when it is listed there now. */
export interface AlertMeasure {
  measure_id: string;
  row: string | null;
  title: string;
  instrument: string;
  instrument_label: string;
  kind: "AD" | "CVD" | null;
  countries: string[];
  kinds: RecordAlertKind[];
  step: RecordAlertStep | null;
  stage_before: OfficialStage | null;
  stage: OfficialStage;
  ended: boolean;
  start_before: string | null;
  start: string | null;
}

/** An alert the official record raised for the reader's goods (POST /v2/official/alerts): a moment that brought a
 *  first document, a new step, a start date, a CBP message, or a document that first covers their goods. Measures
 *  that share the document, and cases on one product, are one alert: `measures` lists them, the alert's own fields
 *  are those of the one that moved furthest, and `title` is null when they are different measures. */
export interface RecordAlert extends Omit<AlertMeasure, "measure_id" | "title" | "kind" | "kinds"> {
  id: string;
  at: string;
  kinds: RecordAlertKind[];
  /** a start or an end reached on the date the documents state: no document of its own */
  by_date: boolean;
  title: string | null;
  product: string | null;
  all_partners: boolean;
  rates: number[];
  measures: AlertMeasure[];
  documents: { date: string; source: string; source_label: string; title: string; url: string | null; stage: string }[];
  match: MeasureMatch;
  also: MeasureMatch[];
  /** the reports linked to the measure that came after the alert and before its next one */
  news: { reports: number; sources_n: number; storylines: string[]; latest: MeasureStoryline["latest"] };
}

export interface RecordAlerts {
  source: "official" | "none";
  built_at: string | null;
  as_of: string | null;
  from: string | null;
  weeks: number;
  total: number;
  kinds: Record<RecordAlertKind, number>;
  /** documents on the reader's measures in the same weeks that raised no alert */
  quiet: number;
  items: RecordAlert[];
}

/** The reader's measures in two groups, and their reported-only storylines in the order the page lists them. */
export interface UserMeasures {
  source: "official" | "none";
  built_at: string | null;
  as_of: string | null;
  news: { source: string; as_of: string | null; storylines: number };
  /** `total` counts rows; `measures` the measures they hold (a row of three cases counts three) */
  in_process: { total: number; measures?: number; items: UserMeasure[] };
  in_force: { total: number; measures?: number; items: UserMeasure[] };
  unconfirmed: { total: number; items: { storyline: string; signals: { rate_stated: boolean; formal_proposal: boolean } }[] };
}

export type OddsBand = "much_more" | "more" | "usual" | "less";
export interface Odds {
  next: string;
  stage: string;
  days: number;
  p: number;
  base: number;
  ratio: number | null;
  band: OddsBand;
  band_day_ago: OddsBand | null;
  /** What storylines given this band went on to do, each rated by a model that had not seen it. */
  track: { n: number; moved: number } | null;
  /** The same over every rating: the usual. */
  usual?: { n: number; moved: number } | null;
  /** The signals that set it apart from a typical storyline at its stage, strongest first. */
  factors: { factor: "coverage" | "breadth" | "date" | "claimed" | "age"; multiple: number; up: boolean }[];
  facts: {
    reports: number; sources: number; last24h: number; prev24h: number; days_at_stage: number | null;
    effective_date: string | null; claims_next: number; claim: string | null;
  } | null;
}

/** One storyline a batch's new reports started or joined. */
export interface LiveLine {
  storyline: string;
  started: boolean;
  reports: number;
  reports_before: number;
  stage_before: string | null;
  stage: string | null;
  for_you: StoryMatch | null;
  new: { id: string; title: string; source: string; url: string; category: string; stage: string | null }[];
}

export interface LiveBatch {
  batch: string;
  finished_at: string;
  in_batch: { collected: number; layer1: number; layer2: number; stories: number };
  new_stories: number;
  updated_stories: number;
  for_you: number;
  stage_changes: number;
  storylines: LiveLine[];
  /** What the official record gained in the batch's window: a document, or the start of duties, on a US measure. */
  official?: LiveOfficial[];
}

export interface LiveOfficial {
  kind: "document" | "in_force";
  at: string;
  title: string;
  url: string | null;
  source_label: string;
  doc_stage: string | null;
  measure_id: string;
  measure_title: string;
  instrument_label: string;
  stage_before: OfficialStage | null;
  stage: OfficialStage | null;
  ended: boolean;
  /** the storylines in the feed that are about the measure, the ones on the reader's lanes first */
  storylines: { storyline: string; title: string; url: string; source: string; reports: number; for_you: StoryMatch | null }[];
  for_you: number;
}

/** GET or POST /v2/live: where the 15-minute feed stands and what its last batches changed. */
export interface Live {
  source: "live" | "seed";
  stories: number;
  days: string[];
  storylines: number;
  check_every_s: number;
  latest: {
    batch: string; finished_at: string; age_seconds: number; delay_seconds: number; run_seconds: number;
    in_batch: LiveBatch["in_batch"]; day_so_far: { layer1: number; layer2: number; stories: number; unjudged: number };
  } | null;
  batches: LiveBatch[];
}

export interface Stories {
  days: string[];
  stories: number;
  source?: "live" | "seed";
  as_of?: string | null;
  checked: number;
  /** How many threads touch the reader's lanes at all; `checked` of them, the strongest, were read. */
  candidates?: number;
  /** Threads read and judged not to matter to this reader. */
  set_aside?: number;
  /** The lane each set-aside thread was matched to. */
  aside?: StoryMatch["lane"][];
  method: "tuned" | "rules";
  model: string | null;
  note?: string | null;
  failed?: number;
  items: Story[];
}

export type StoryVerdict = "useful" | "not_relevant" | "already_knew";

/** POST /v2/profile/read: the matching profile, from the user's side of the trade. */
export interface MatchingProfile {
  method: string;
  role: "importer" | "exporter" | "both";
  home: string;
  buys: { label: string; hs: string[]; from: string[]; use: "resale" | "input"; from_text: string | null }[];
  sells: { label: string; hs: string[]; to: string[]; from_text: string | null }[];
  horizon: { date?: string; lead_weeks?: number };
  horizon_from: string | null;
  country_spans: Record<string, string>;
  notes: string[];
  raw_text: string;
}

/** POST /v2/explain: one query taken apart, step by step. */
export interface ExplainCall {
  story: Pick<Story, "id" | "title" | "source" | "url" | "crawl_time" | "category" | "summary" | "countries" | "stage" | "chokepoint">;
  match: StoryMatch;
  storyline: Storyline;
  input: string;
  answer: { relevance: "direct" | "indirect" | "none"; urgency: "high" | "medium" | "low"; touches: string; why: string } | null;
  ms: number;
}

export interface Explain {
  query: string;
  parsed: MatchingProfile;
  user_card: string;
  trace: {
    stories: number; days: string[]; matched: number; storylines: number; all_storylines: number; shortlisted: number;
    shortlist_size: number;
    lanes: StoryMatch["lane"][];
    by_channel: { relevance: "direct" | "indirect"; channel: string; n: number }[];
    model: string | null; system: string; user_card: string; calls: ExplainCall[];
  };
  result: Stories;
}

/* ---- Check a report (/verify): the verify agent's run and its answer (docs/official-verification/PLAN_VERIFY.md) ---- */

export type VerifyVerdict = "official" | "reported_only" | "outside_record" | "not_us" | "no_specific_measure" | "unclear";

/** One line of the comparison: what the report gives (with its own words) beside what the record holds. */
export interface VerifyCheck {
  what: "rate" | "start" | "stage";
  report: string;
  quote: string;
  record: string;
  result: "agrees" | "differs" | "record_silent" | "report_ahead" | "record_ahead";
}

export interface VerifyDocument {
  date: string | null;
  source_label: string | null;
  title: string | null;
  url: string | null;
  stage: string | null;
}

/** A measure of the official record the report is about: its facts are the record's, never the model's. */
export interface VerifyMeasure {
  measure_id: string;
  title: string | null;
  instrument: string;
  instrument_label: string | null;
  countries: string[];
  all_partners: boolean;
  stage: OfficialStage;
  status: "active" | "ended";
  passed_at: string | null;
  effective_at: string | null;
  ended_at: string | null;
  next_date: string | null;
  next_date_kind: string | null;
  next_date_label: string | null;
  documents: VerifyDocument[];
  n_documents: number;
  product: string | null;
  /** the report's own words that tie it to the measure; null when the tie is the rule linker's */
  evidence: string | null;
  by: "model" | "rules";
  checks: VerifyCheck[];
}

/** Words of an official document the model opened, checked to be in it; `says` is the model's own sentence. */
export interface VerifyNote {
  measure_id: string;
  doc_id: string;
  quote: string;
  says: string;
  doc_title: string | null;
  doc_url: string | null;
  doc_date: string | null;
}

export interface VerifyStep {
  turn: number;
  tool: string;
  label: string;
  detail: string;
  ok: boolean;
  ms: number;
  /** on a step that opened a measure: its id in the record (runs stored before 2026-12-07 have none) */
  measure_id?: string;
}

/** A measure the check opened and did not tie to the report, as the record holds it. */
export type VerifyLooked = Omit<VerifyMeasure, "evidence" | "by" | "checks">;

export interface VerifyResult {
  verdict: VerifyVerdict;
  /** model: the agent's checked answer; rules: the run did not finish, the rule linker's links; reading: our
   *  pipeline had read the report as not about a US measure, and no model was asked */
  verdict_by: "model" | "rules" | "reading";
  headline: string;
  explain: string;
  report: {
    id: string | null;
    title: string;
    url: string | null;
    source: string | null;
    origin: "feed" | "link" | "text";
    seen: string | null;
    claim: { what: string; quote: string | null } | null;
  };
  measures: VerifyMeasure[];
  notes: VerifyNote[];
  /** of past storylines with no official document, how many got one within the window: counts, not a chance */
  history: { k: number; n: number; window_days: number; similar: string } | null;
  first_document: string | null;
  outside: string | null;
  /** on a reported-only answer, the measures the run opened (from its steps, no model call); empty otherwise, and
   *  absent from answers stored before 2026-12-07 */
  looked_at?: VerifyLooked[];
  reason: string;
  dropped: string[];
  record: { as_of: string; built_at: string | null; measures: number };
  trail: VerifyStep[];
  run: { stop: string; turns: number; seconds: number; model: string | null; error: string | null } | null;
}

export interface VerifyRun {
  id: string;
  status: "queued" | "running" | "done" | "failed";
  input: { kind: "link" | "text" | "report"; url?: string; text?: string; title?: string; report_id?: string };
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  steps: VerifyStep[];
  result: VerifyResult | null;
  error: { code: string; message: string } | null;
}

export interface VerifyStatus {
  available: boolean;
  /** false once the day's cap is reached */
  open: boolean;
  model: string;
  today: { day: string; runs: number; usd: number; limit_usd: number; limit_runs: number };
  active: number;
  reuse_hours: number;
  text_min: number;
  text_max: number;
}
