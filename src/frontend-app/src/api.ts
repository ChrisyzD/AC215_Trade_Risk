import type {
  AlertList,
  Brief,
  EventDetail,
  EventList,
  Health,
  Profile,
  ProfileDraft,
  ProfileFields,
  ReportCard,
  SearchResult,
  Vocab,
} from "./types";

export const API_URL = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

type Params = Record<string, string | number | boolean | null | undefined>;

export function query(params: Params): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== null && v !== undefined && v !== "") qs.set(k, String(v));
  }
  const s = qs.toString();
  return s ? `?${s}` : "";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API_URL + path, {
      ...init,
      headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError(0, `Cannot reach the API at ${API_URL}. Is it running?`);
  }
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (Array.isArray(body.detail)) message = body.detail.map((d: { msg: string }) => d.msg).join("; ");
    } catch {
      /* keep the status line */
    }
    throw new ApiError(res.status, message);
  }
  return (await res.json()) as T;
}

const json = (method: string, body: unknown): RequestInit => ({ method, body: JSON.stringify(body) });

export const api = {
  health: () => request<Health>("/health"),
  vocab: () => request<Vocab>("/meta/vocab"),

  parseProfile: (text: string) => request<ProfileDraft>("/profiles/parse", json("POST", { text })),
  createProfile: (body: ProfileFields & { raw_text: string; confirmed: boolean; parse_method?: string | null }) =>
    request<Profile>("/profiles", json("POST", body)),
  getProfile: (id: string) => request<Profile>(`/profiles/${encodeURIComponent(id)}`),
  updateProfile: (id: string, body: Partial<ProfileFields> & { raw_text?: string; confirmed?: boolean }) =>
    request<Profile>(`/profiles/${encodeURIComponent(id)}`, json("PATCH", body)),

  brief: (id: string, asOf?: string) =>
    request<Brief>(`/profiles/${encodeURIComponent(id)}/brief${query({ as_of: asOf })}`),
  alerts: (id: string, asOf?: string, since?: string) =>
    request<AlertList>(`/profiles/${encodeURIComponent(id)}/alerts${query({ as_of: asOf, since })}`),

  events: (params: Params) => request<EventList>(`/events${query(params)}`),
  search: (q: string, asOf?: string) =>
    request<SearchResult>("/events/search", json("POST", { query: q, as_of: asOf || null, limit: 200 })),
  event: (id: string, asOf?: string) =>
    request<EventDetail>(`/events/${encodeURIComponent(id)}${query({ as_of: asOf })}`),

  reportCard: (asOf?: string) => request<ReportCard>(`/report-card${query({ as_of: asOf })}`),
};
