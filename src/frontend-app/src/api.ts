import type {
  AlertItem,
  Backtest,
  Brief,
  Country,
  EventSummary,
  Explain,
  ListResult,
  Live,
  MatchingProfile,
  Measure,
  Meta,
  NewsOutcomeFilter,
  NewsQuestionKey,
  NewsTrack,
  OfficialList,
  OfficialStage,
  Preview,
  Profile,
  ProfileDraft,
  RecordAlerts,
  SearchResult,
  Status,
  Stories,
  Story,
  StoryVerdict,
  TrackRecord,
  UserMeasures,
  VerifyRun,
  VerifyStatus,
} from "./types";

/** Same-origin "/api" behind nginx (Docker); VITE_API_URL overrides it (e.g. http://localhost:8000 for `npm run dev`). */
export const API_URL = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") || "/api";

export class ApiError extends Error {
  /** `code` is set when the API refuses in words of its own: `detail: {code, message}` (the verify routes). */
  constructor(public status: number, message: string, public code?: string) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    let msg = res.statusText;
    let code: string | undefined;
    try {
      const body = await res.json();
      const d = body.detail;
      if (d && typeof d === "object" && typeof d.message === "string") {
        msg = d.message;
        code = typeof d.code === "string" ? d.code : undefined;
      } else msg = typeof d === "string" ? d : JSON.stringify(d ?? body);
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, msg, code);
  }
  if (res.status === 204) return undefined as T;   // no body, e.g. feedback
  return res.json() as Promise<T>;
}

const post = <T>(path: string, body: unknown) => call<T>(path, { method: "POST", body: JSON.stringify(body) });

/** The profile as the API takes it: country codes, products, the order date or lead time. */
export function wire(p: Profile | null) {
  if (!p) return null;
  return {
    role: p.role, home: p.home, origins: p.origins.map((o) => o.code),
    products: p.products.map(({ label, hs, match }) => ({ label, hs: hs.slice(0, 12), match: match ?? "any" })),
    order: p.order, follow: p.follow ?? [], mute: p.mute ?? [],
  };
}

export const api = {
  meta: () => call<Meta>("/v2/meta"),
  countries: () => call<{ items: Country[] }>("/v2/countries"),
  parse: (text: string, orderText: string, asOf: string) =>
    post<ProfileDraft>("/v2/profile/parse", { text, order_text: orderText, as_of: asOf }),
  preview: (p: Profile, asOf: string, skip: string[]) =>
    post<Preview>("/v2/profile/preview", { profile: wire(p), as_of: asOf, skip }),
  brief: (p: Profile | null, asOf: string) => post<Brief>("/v2/brief", { profile: wire(p), as_of: asOf }),
  alerts: (p: Profile | null, asOf: string, weeks = 12) =>
    post<{ as_of: string; items: AlertItem[] }>(`/v2/alerts?weeks=${weeks}`, { profile: wire(p), as_of: asOf }),
  measure: (id: string, p: Profile | null, asOf: string) =>
    post<Measure>(`/v2/measures/${encodeURIComponent(id)}`, { profile: wire(p), as_of: asOf }),
  list: (q: { asOf: string; country?: string; hs?: string; status?: Status | ""; offset?: number; limit?: number }) => {
    const s = new URLSearchParams({ as_of: q.asOf, limit: String(q.limit ?? 30), offset: String(q.offset ?? 0) });
    if (q.country) s.set("country", q.country);
    if (q.hs) s.set("hs", q.hs);
    if (q.status) s.set("status", q.status);
    return call<ListResult>(`/v2/measures?${s}`);
  },
  search: (query: string, p: Profile | null, asOf: string) =>
    post<SearchResult>("/v2/measures/search", { query, profile: wire(p), as_of: asOf, limit: 60 }),
  read: (text: string) => post<MatchingProfile>("/v2/profile/read", { text, order_text: "" }),
  stories: (p: Profile, limit = 40) => post<Stories>("/v2/stories", { profile: wire(p), matching: p.matching, text: p.raw_text ?? "", limit }),
  live: (p: Profile | null, batches = 8) => post<Live>("/v2/live", { profile: wire(p), matching: p?.matching, text: p?.raw_text ?? "", batches }),
  /** The official measures on this trade's goods, and the order of its reported-only news. */
  yourMeasures: (p: Profile, limit = 30) =>
    post<UserMeasures>("/v2/official", { profile: wire(p), matching: p.matching, text: p.raw_text ?? "", limit }),
  /** What the official record gained for this trade's goods over the last weeks: the alerts, the newest first. */
  recordAlerts: (p: Profile, weeks = 12) =>
    post<RecordAlerts>("/v2/official/alerts", { profile: wire(p), matching: p.matching, text: p.raw_text ?? "", weeks }),
  storyFeedback: (p: Profile, s: Story, verdict: StoryVerdict) =>
    call<void>("/v2/stories/feedback", {
      method: "POST",
      body: JSON.stringify({ story_id: s.id, verdict, profile: wire(p), matching: p.matching, text: p.raw_text ?? "",
        shown: { relevance: s.relevance, urgency: s.urgency, why: s.why } }),
    }),
  explain: (text: string) => post<Explain>("/v2/explain", { text }),
  eventSummary: (id: string) => call<EventSummary>(`/v2/events/${encodeURIComponent(id)}/summary`),
  trackRecord: (asOf: string) => call<TrackRecord>(`/v2/track-record?as_of=${asOf}`),
  backtest: (q: { limit?: number; offset?: number } = {}) =>
    call<Backtest>(`/v2/track-record/backtest?limit=${q.limit ?? 8}&offset=${q.offset ?? 0}`),
  newsTrack: (q: { question?: NewsQuestionKey | ""; outcome?: NewsOutcomeFilter | ""; limit?: number; offset?: number }) => {
    const s = new URLSearchParams({ limit: String(q.limit ?? 30), offset: String(q.offset ?? 0) });
    if (q.question) s.set("question", q.question);
    if (q.outcome) s.set("outcome", q.outcome);
    return call<NewsTrack>(`/v2/track-record/news?${s}`);
  },
  official: (q: { instrument?: string; country?: string; stage?: OfficialStage | ""; status?: "active" | "ended" | "";
    q?: string; limit?: number; offset?: number }) => {
    const s = new URLSearchParams({ limit: String(q.limit ?? 30), offset: String(q.offset ?? 0) });
    for (const k of ["instrument", "country", "stage", "status", "q"] as const) if (q[k]) s.set(k, String(q[k]));
    return call<OfficialList>(`/v2/official?${s}`);
  },
  /** Check a report against the official record: is the checker there, start a check, read it as it runs. */
  verifyStatus: () => call<VerifyStatus>("/v2/verify"),
  verifyStart: (q: { url?: string; text?: string; title?: string; report_id?: string; force?: boolean }) =>
    post<{ run: VerifyRun; reused: boolean }>("/v2/verify", q),
  verifyRun: (id: string) => call<VerifyRun>(`/v2/verify/${encodeURIComponent(id)}`),
};
