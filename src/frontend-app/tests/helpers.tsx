import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

import { App } from "../src/App";
import type { Meta, Profile } from "../src/types";
import meta from "./fixtures/meta.json";

export const PROFILE: Profile = {
  role: "importer", home: "US", origins: [{ code: "VN", name: "Vietnam" }],
  products: [{ label: "pressure washers", hs: ["8424"] }], order: { date: "2023-11-15" },
  raw_text: "We import gas-powered pressure washers from Vietnam into the US.", created_week: "2023-08-28",
};

/** The dates the API sends besides the next one, for a measure that has none of them (most measures). */
export const NO_DATES = {
  passed_date: null, passed_date_kind: null, passed_date_label: null,
  due_date: null, due_date_kind: null, due_date_label: null, due_date_note: null, due_until: null,
};

/** Stub fetch with a router: (method, path, body) -> JSON. Records every call. */
export function stubApi(route: (method: string, path: string, body: any) => unknown) {
  const calls: { method: string; path: string; body: any }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(String(init.body)) : null;
    calls.push({ method, path, body });
    const out = route(method, path, body);
    if (out === undefined) return new Response(JSON.stringify({ detail: `no stub for ${method} ${path}` }), { status: 404 });
    return new Response(JSON.stringify(out), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  return calls;
}

export function renderAt(path: string, profile: Profile | null = PROFILE) {
  if (profile) localStorage.setItem("trw.profile.v2", JSON.stringify(profile));
  return render(<MemoryRouter initialEntries={[path]}><App meta={meta as Meta} /></MemoryRouter>);
}
