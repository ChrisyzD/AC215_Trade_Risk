import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";

import { api } from "./api";
import { still } from "./motion";
import type { Meta, Profile } from "./types";

const PROFILE_KEY = "trw.profile.v2";
const THEME_KEY = "trw.theme";
export type Theme = "light" | "dark" | "system";

interface AppState {
  meta: Meta;
  /** The as-of date every screen is replayed at. */
  asOf: string;
  /** True when the user picked a date before the newest data. */
  inPast: boolean;
  setAsOf: (d: string | null) => void;
  profile: Profile | null;
  setProfile: (p: Profile | null) => void;
  theme: Theme;
  setTheme: (t: Theme) => void;
  /** A path with the current as-of date kept in the query string. */
  link: (path: string, asOf?: string) => string;
}

const Ctx = createContext<AppState | null>(null);

export function useApp(): AppState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useApp outside AppProvider");
  return v;
}

function readProfile(): Profile | null {
  try {
    const raw = localStorage.getItem(PROFILE_KEY);
    return raw ? (JSON.parse(raw) as Profile) : null;
  } catch {
    return null;
  }
}

function readTheme(): Theme {
  const t = localStorage.getItem(THEME_KEY);
  return t === "light" || t === "dark" ? t : "system";
}

function useDark(theme: Theme): boolean {
  const query = typeof window !== "undefined" && window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  const [system, setSystem] = useState(query?.matches ?? false);
  useEffect(() => {
    if (!query) return;
    const on = (e: MediaQueryListEvent) => setSystem(e.matches);
    query.addEventListener?.("change", on);
    return () => query.removeEventListener?.("change", on);
  }, [query]);
  return theme === "dark" || (theme === "system" && system);
}

export function AppProvider({ children, metaOverride }: { children: ReactNode; metaOverride?: Meta }) {
  const [meta, setMeta] = useState<Meta | null>(metaOverride ?? null);
  const [error, setError] = useState<string | null>(null);
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const location = useLocation();
  const [profile, setProfileState] = useState<Profile | null>(readProfile);
  const [theme, setThemeState] = useState<Theme>(readTheme);
  const dark = useDark(theme);

  useEffect(() => {
    if (meta) return;
    api.meta().then(setMeta, (e: Error) => setError(e.message));
  }, [meta]);

  // the whole page changes colour in one step: nothing crosses over while the theme changes (motion.ts)
  useEffect(() => {
    still(() => { document.documentElement.className = dark ? "trw trw-dark" : "trw"; });
  }, [dark]);

  const raw = params.get("as_of");
  const asOf = meta ? clamp(raw, meta) : "";

  const setAsOf = useCallback(
    (d: string | null) => {
      const s = new URLSearchParams(location.search);
      if (!d || (meta && d >= meta.default_as_of)) s.delete("as_of");
      else s.set("as_of", d);
      const q = s.toString();
      navigate(`${location.pathname}${q ? `?${q}` : ""}${location.hash}`);
    },
    [location, navigate, meta],
  );

  const setProfile = useCallback((p: Profile | null) => {
    if (p) localStorage.setItem(PROFILE_KEY, JSON.stringify(p));
    else localStorage.removeItem(PROFILE_KEY);
    setProfileState(p);
  }, []);

  const setTheme = useCallback((t: Theme) => {
    if (t === "system") localStorage.removeItem(THEME_KEY);
    else localStorage.setItem(THEME_KEY, t);
    setThemeState(t);
  }, []);

  const link = useCallback(
    (path: string, at?: string) => {
      const d = at ?? (raw && meta && raw < meta.default_as_of ? raw : null);
      if (!d || (meta && d >= meta.default_as_of)) return path;
      const [p, hash] = path.split("#");
      return `${p}${p.includes("?") ? "&" : "?"}as_of=${d}${hash ? `#${hash}` : ""}`;
    },
    [raw, meta],
  );

  const value = useMemo<AppState | null>(
    () =>
      meta
        ? { meta, asOf, inPast: asOf < meta.default_as_of, setAsOf, profile, setProfile, theme, setTheme, link }
        : null,
    [meta, asOf, setAsOf, profile, setProfile, theme, setTheme, link],
  );

  if (error) {
    return (
      <main className="page">
        <h1 className="h1">The service is not reachable.</h1>
        <p className="lede">{error}</p>
        <p>Start the API (port 8000), or run everything with <code>make app</code>.</p>
      </main>
    );
  }
  if (!value) return <main className="page" aria-busy="true"><div className="skeleton" /></main>;
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

function clamp(raw: string | null, meta: Meta): string {
  if (!raw || !/^\d{4}-\d{2}-\d{2}$/.test(raw)) return meta.default_as_of;
  if (raw > meta.default_as_of) return meta.default_as_of;
  return raw;
}

/** Fetch on dependency change; stale responses are dropped. */
export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]): { data: T | null; error: string | null; loading: boolean } {
  const [state, setState] = useState<{ data: T | null; error: string | null; loading: boolean }>({ data: null, error: null, loading: true });
  useEffect(() => {
    let live = true;
    setState((s) => ({ ...s, loading: true, error: null }));
    fn().then(
      (data) => live && setState({ data, error: null, loading: false }),
      (e: Error) => live && setState({ data: null, error: e.message, loading: false }),
    );
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return state;
}
