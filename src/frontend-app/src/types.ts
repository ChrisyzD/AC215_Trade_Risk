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

/** The rates on the measures page, replayed (GET /v2/track-record/backtest; docs/evaluation/README.md): every Monday
 *  since January 2025, each measure then in process, the rate the page would have shown from the counts known that
 *  day, and whether the measure was in force in time. A replay of the record as built, not forecasts frozen when
 *  issued. */
export interface BacktestScores extends NewsTrackScores {
  log_loss: number; auc: number | null; per_measure: { brier: number; log_loss: number };
}
export interface BacktestAgainst {
  name: string; skill: number | null;
  /** ours minus theirs (negative: ours is better), with a 90% interval from measures resampled */
  forecasts: { diff: number; low: number; high: number; better_share: number };
  per_measure: { diff: number; low: number; high: number; better_share: number };
}
export interface BacktestCount { forecasts: number; measures: number; came_true: number }
export interface BacktestWindow extends BacktestCount {
  window_days: number; weeks: number;
  /** the forecasts the page would have shown with a rate; the scores are absent when there were none */
  shown: BacktestCount & {
    forecast?: BacktestScores;
    baselines?: (BacktestScores & { name: string; label: string; about: string })[];
    against?: BacktestAgainst[];
  };
  /** the ones it gave no rate for: too few past measures had stood at the step */
  not_shown: BacktestCount;
}
export interface BacktestMeasure {
  measure_id: string; title: string | null; group: string; label: string; first: string; last: string; forecasts: number;
  in_force_at: string | null; came_true: boolean;
  /** the first Monday the answer was yes, and the rate shown then (null: the page gave none) */
  said_at: string | null; said: number | null;
  said_last: number | null; likely_at: string | null;
}
export interface Backtest {
  source: "seed" | "none";
  version?: string; record_built_at?: string; first?: string | null; last?: string | null; mondays?: number;
  enough?: number; resamples?: number;
  windows: BacktestWindow[];
  early?: {
    window_days: number; measures: number; came_into_force: number; with_rate: number; likely_before_start: number;
    lead_days: { n: number; median?: number; p25?: number; p75?: number };
    likely: { measures: number; in_window: number; later: number; not_in_force: number };
  };
  notice?: { group: string; label: string; started: number; no_notice: number; n: number; median?: number;
    ahead: Record<string, number> }[];
  measures: BacktestMeasure[];
  total: number; limit: number; offset: number;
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

/** The official dates a measure turns on, as they stood at the endpoint's time (api-service `View.public`): the next
 *  one ahead; a determination whose day is over while its notice may still be printed (until `due_until`), which is
 *  due, never passed; and the latest one that went by with no document since. Null where the record has none; no
 *  date is due or passed for a measure in force or ended. */
export interface AwaitedDates {
  next_date: string | null;
  next_date_kind: string | null;
  /** what the next date is the date of, in the record's words ("Commerce's final determination due") */
  next_date_label: string | null;
  passed_date: string | null;
  passed_date_kind: string | null;
  /** "comments closed", "public hearing was scheduled" */
  passed_date_label: string | null;
  due_date: string | null;
  due_date_kind: string | null;
  due_date_label: string | null;
  /** "no notice printed yet" */
  due_date_note: string | null;
  due_until: string | null;
}

/** What the reports said before a measure's first decision, beside what the decision set (step 6 of PLAN_V2):
 *  `text` is the sentence the page shows. Null until forecast-live writes a line, three days after the decision, and
 *  for a measure read as of a time before that. */
export interface Landed {
  text: string;
  announced: {
    rates: number[]; date: string | null; reports: number; first_seen: string; last_seen: string;
    sources: { title: string | null; source: string | null; url: string | null; crawl_time: string }[];
  };
  decided: { rates: number[]; date: string | null; document: { date: string | null; title: string | null; url: string | null; source: string | null } | null };
  decided_at: string;
  computed_at: string;
}

/** Where a value a model read comes from: the document's own words and where the document can be read. */
export interface ReadSource {
  quote: string;
  doc_id: string;
  date_of_document: string;
  /** the measure the value is on: in a row of several cases, whose value it is */
  measure_id: string;
  source_label: string | null;
  url: string | null;
  read_by: "model";
}
export interface ReadRate extends ReadSource {
  rate: number;
  status: "sets" | "proposes";
  /** the company, product or country the rate is for ("China-Wide Entity") */
  applies_to: string;
  applies_to_kind: "company" | "product" | "country" | "all" | "other";
}
export interface ReadCountry extends ReadSource { country: string }
export type ReadDateKind = "effective" | "in_transit_cutoff" | "end" | "hearing" | "comments_close" | "hearing_requests_close"
  | "determination_due" | "other";
export interface ReadDate extends ReadSource {
  kind: ReadDateKind;
  date: string;
  /** the time of day in the document's words, or "" */
  time: string;
  /** the model's words for what happens that day: always shown */
  what: string;
}
/** Rates a model read from a measure's documents, and the countries and dates it read where the registry's rules read none
 *  (docs/official-verification/HANDOVER_READING.md). Display only: the page never filters, sorts, matches or counts
 *  measures by them. Null when the record holds no reading for the measure. */
export interface ModelRead {
  read_by: "model";
  model: string | null;
  prompt: string | null;
  fingerprint: string | null;
  rates: ReadRate[];
  countries: ReadCountry[];
  dates: {
    /** on or after the endpoint's day, soonest first; none for a measure that has ended */
    ahead: ReadDate[];
    /** starts (effective, in-transit cutoff) and ends before that day, newest first */
    starts: ReadDate[];
    ends: ReadDate[];
    /** the model's other dates, not sent: past deadlines, hearings and USITC steps */
    more: number;
  };
  /** fields where the model read other values than the rules in a document: the record's values stand */
  review: ("rates" | "countries" | "dates")[];
}

/** One of a measure's official dates on GET /v2/official, with how it stands at the record's time. */
export interface OfficialDate {
  date: string;
  at: string;
  kind: string;
  label: string;
  /** the label once its day is over ("comments closed", "USITC vote was scheduled") */
  label_passed: string;
  /** for a determination whose day is over: "no notice printed yet" */
  note_due: string | null;
  due_until: string | null;
  doc_id: string | null;
  known_at: string;
  /** "stated", or how the date was reckoned ("65 days after the initiation on 2026-11-03") */
  basis: string;
  closed_at: string | null;
  /** the document that settled it */
  closed_by: string | null;
  status: "closed" | "upcoming" | "due" | "passed";
}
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
export interface OfficialMeasure extends AwaitedDates {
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
  rates: number[];
  hs: string[];
  ch99: string[];
  n_documents: number;
  needs_review: boolean;
  review_reasons: string[];
  timeline: OfficialEvent[];
  /** its official dates, each with how it stands at the record's time */
  dates: OfficialDate[];
  landed: Landed | null;
  read: ModelRead | null;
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
  similar: { id: string; title: string; source: string; url: string; crawl_time?: string; primary?: boolean }[];
  /** On an event card (`Stories.unit` "event"): the BGE event the card is, its representative and supporting
   *  articles. `storyline.id` is then the event's id (the card's identity) and `storyline.storyline_id` its storyline. */
  event?: NewsEvent;
}

/** One event (a BGE cluster, or a story no event holds) as a card shows it. */
export interface NewsEvent {
  id: string;
  scope: "policy" | "disruption";
  /** "bge", or "unassigned" for a story without a mention (other news) */
  source: "bge" | "unassigned";
  /** What happened: the representative mention's description. */
  description: string;
  /** The article that stands for the event, the same for every reader. */
  representative: { article_id: string; mention_id: string | null };
  /** The article matched to this reader (the card's own `id`). */
  best_match: string;
  /** Articles whose main development it is, and those that mention it in passing. */
  primary: number;
  secondary: number;
  /** Every article with a mention in it, each once; `similar` lists them, newest first. */
  supporting_n: number;
  /** Its title, from its description (the representative mention). */
  title?: string;
  /** The events linked to it most closely (at most five); `related_total` how many are linked in all. */
  related: string[];
  related_total?: number;
  /** Events its reports mention only in passing (no article is mainly about them). */
  also_mentioned: { event_id: string; description: string; reports: number; title: string; url: string | null }[];
  /** The snapshot's cluster; `id` is the persistent event's when the grouping publishes one (event-store-v1). */
  cluster_id?: string | null;
  persistent?: boolean;
  /** From the persistent event: active, dormant or closed; ongoing, resolved or unknown; since when it is tracked. */
  status?: "active" | "dormant" | "closed" | null;
  lifecycle?: "ongoing" | "resolved" | "unknown" | null;
  first_seen?: string | null;
  n_articles_total?: number | null;
  /** Its reports from before the days served now, newest first. */
  history_n?: number;
  history?: { id: string; title: string; source: string; url: string; crawl_time: string }[];
  store_related?: { event_id: string; type: string }[];
}

/** An event and its closest linked events told in a few sentences, each citing the events and reports it rests on. */
export interface EventSummary {
  event_id: string;
  /** events it was written from: the event and its closest linked ones */
  events: number;
  /** events linked to it in all */
  linked: number;
  /** "llm": written by the model and cached; "timeline": built from the events, no model. */
  method: "llm" | "timeline";
  model: string | null;
  cached: boolean;
  generated_at?: string;
  sentences: { text: string; cites: { kind: "event" | "article"; id: string; title: string; url: string | null; source?: string; date?: string }[] }[];
}

/** Reports of one development grouped into events, the events at different stages linked. */
export interface Storyline {
  id: string;
  reports: number;
  first_seen: string;
  last_seen: string;
  sources: string[];
  events: { event_id: string; stage: string | null; first_seen: string; reports: number; title: string;
    last_seen?: string; url?: string | null; description?: string; scope?: string; source?: string }[];
  /** On an event card: the storyline the event belongs to (`id` is then the event's); `events` are then the event
   *  and its closest linked events only, `events_total` the storyline's size; `kind` the layer-3 reading. */
  storyline_id?: string;
  events_total?: number;
  kind?: string;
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

/** One forecast on a thread or a measure: a question, its window, its probability from the base rates, and the past
 *  cases behind it (`k` of `n` came true, from `m` measures or storylines, in the cell `similar` describes). The page
 *  shows only Q2, as `forecast.shown` words it: `step`, then `said`, and `p` and `word` only where `enough`. */
export interface ForecastQuestion {
  question: "q1" | "q2" | "q3_date" | "q3_rate";
  text: string;
  window_days: number | null;
  issued_at: string;
  due: string;
  /** the date it is about: the window's end, or the announced date */
  by: string | null;
  /** null for a Q2 where fewer than 10 past measures stood at its step (`enough` false) */
  p: number | null;
  word: string | null;
  /** measure-weeks: sent even without a rate, never shown then */
  k: number | null;
  n: number | null;
  m: number | null;
  few: boolean;
  cell: string | null;
  similar: string | null;
  measure_id: string | null;
  measure_title: string | null;
  baselines: Record<string, number | null>;
  priced_by?: string | null;
  /** Q2 only: where the measure stands, in words; `said` is a fact about past measures at that step ("13 measures have
   *  stood at this step since 2025; in 33 of their 559 weeks there, the measure was in force within 8 weeks.") */
  step?: string;
  said?: string;
  /** false where fewer than 10 past measures stood at the step: no rate then */
  enough?: boolean;
}

/** A measure of the official record that a thread is about, as it stood at the data's now. */
export interface OfficialLink extends AwaitedDates {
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
  /** its documents public by then, newest first (at most six) */
  documents: { date: string; source_label: string; title: string; url: string | null; stage: string | null }[];
  n_documents: number;
  as_of: string;
  landed: Landed | null;
  read: ModelRead | null;
  /** how strongly the best report points to it, how many of the thread's reports do, and on what */
  score: number;
  support: number;
  reasons: string[];
  /** who linked it: a stored answer of the linking job ("model": `reasons` is then its one sentence of evidence),
   *  or the rules, which link every report that has no stored answer */
  by?: "model" | "rules";
}

/** How one lane of the reader's trade meets an official measure: a heading on the measure's own list, on the list
 *  of a document it shares with other measures, its title or product naming the good, or no goods read for it at all
 *  (then it is matched on the country and the legal basis). */
export interface MeasureMatch {
  goods: "hs4" | "hs4_shared" | "words" | "unstated";
  headings: string[];
  lane: { good: string; use: string; origin: string | null; dest: string | null; side: "buy" | "sell" | "compete" };
}

/** News under a measure: a card of the news page (an event, or a storyline while no event grouping is served) with
 *  reports the linker ties to the measure. The row is told by those reports alone: `reports`, `sources_n`, the dates
 *  and `latest` are theirs. `storyline` is the card's id. */
export interface MeasureStoryline {
  storyline: string;
  title: string;
  reports: number;
  sources_n: number;
  /** every report of the event or storyline, those that do not link to the measure included */
  group_reports?: number;
  first_seen: string;
  last_seen: string;
  latest: { id: string; title: string | null; source: string | null; url: string | null; crawl_time: string }[];
}

/** One antidumping or countervailing case of a row that holds several on the same product. Its model readings are in
 *  the row's `read`, each value naming its case. */
export interface MeasureCase extends AwaitedDates {
  measure_id: string;
  title: string;
  kind: "AD" | "CVD" | null;
  countries: string[];
  stage: OfficialStage;
  passed_at: string | null;
  effective_at: string | null;
  n_documents: number;
  landed: Landed | null;
  /** Q2 in its two windows; [] once it is in force */
  questions: ForecastQuestion[];
}

/** An official measure on the reader's goods (POST /v2/official), as it stood at the page's time. Antidumping and
 *  countervailing cases on one product are one row: `cases` lists them, and the row is led by the first. */
export interface UserMeasure extends Omit<OfficialLink, "score" | "support" | "reasons"> {
  cases: MeasureCase[] | null;
  /** Q2 in its two windows, 8 and 12 weeks ("In force by ..."); [] for a measure in force */
  questions: ForecastQuestion[];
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
  /** what a model read from its measures' documents, as they stood at the alert's moment: not shown on an alert (its
   *  row on the first page shows the measure's) */
  read: ModelRead | null;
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
  unconfirmed: { total: number; items: UnconfirmedItem[] };
}

/** A storyline of the reader's that reports a US measure with no official document, in the order the page lists them
 *  (the news model's Q1 weights; the score is not sent). `signals` say why it ranks where it does. */
export interface UnconfirmedItem {
  storyline: string;
  title: string;
  reports: number;
  sources_n: number;
  first_seen: string;
  last_seen: string;
  signals: { rate_stated: boolean; formal_proposal: boolean };
  match: StoryMatch;
  latest: MeasureStoryline["latest"];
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
  /** "event": one card per event, and the stories no event holds in `others`; "storyline": one card per storyline. */
  unit?: "event" | "storyline";
  /** Other relevant news: stories without an event, judged and ranked the same way. */
  others?: Story[];
  others_checked?: number;
  others_candidates?: number;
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

/** A measure of the official record the report is about: its facts are the record's, never the model's (the values a
 *  model read from its documents are in `read`, marked as such). Answers stored before 2026-12-09 lack the passed and
 *  due dates, `landed` and `read`. */
export interface VerifyMeasure extends Partial<Omit<AwaitedDates, "next_date" | "next_date_kind" | "next_date_label">> {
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
  landed?: Landed | null;
  read?: ModelRead | null;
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
