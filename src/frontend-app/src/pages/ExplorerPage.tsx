import { useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";

import { api } from "../api";
import { EventRow } from "../components/EventCard";
import { DemoBanner, Empty, ErrorBox, Loading } from "../components/ui";
import { useApp } from "../context";
import type { EventFilter, ParseMethod } from "../types";
import { useAsync } from "../useAsync";

const PAGE = 20;
const FILTER_KEYS = ["market", "implementer", "instrument_group", "stage", "severity", "direction", "sector", "hs", "q"] as const;
type FilterKey = (typeof FILTER_KEYS)[number];

const FILTER_NAMES: Record<FilterKey, string> = {
  market: "Market",
  implementer: "Implementer",
  instrument_group: "Instrument",
  stage: "Stage",
  severity: "Severity",
  direction: "Direction",
  sector: "Sector",
  hs: "HS code",
  q: "Text",
};

const METHOD_TEXT: Record<ParseMethod, string> = {
  gemini: "Interpreted by Gemini",
  rules: "Interpreted by the keyword parser",
  rules_fallback: "Interpreted by the keyword parser (language model unavailable)",
};

export default function ExplorerPage() {
  const { vocab, asOf, label } = useApp();
  const [params, setParams] = useSearchParams();
  const [nl, setNl] = useState(params.get("nl") ?? "");
  const [method, setMethod] = useState<ParseMethod | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<Error | null>(null);

  const get = (k: string) => params.get(k) ?? "";
  const offset = Number(params.get("offset") ?? 0) || 0;
  const hideDemo = params.get("hide_demo") === "1";
  const sort = get("sort") || "last_updated";

  const filterParams = Object.fromEntries(FILTER_KEYS.map((k) => [k, params.get(k)]));
  const { data, error, loading } = useAsync(
    () =>
      asOf
        ? api.events({ ...filterParams, as_of: asOf, sort, limit: PAGE, offset, synthetic: hideDemo ? false : null })
        : null,
    [params.toString(), asOf],
  );

  function set(key: string, value: string | null) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "offset") next.delete("offset");
    setParams(next, { replace: true });
  }

  async function search(e: FormEvent) {
    e.preventDefault();
    if (!nl.trim()) return;
    setSearching(true);
    setSearchError(null);
    try {
      const r = await api.search(nl.trim(), asOf);
      const next = new URLSearchParams();
      for (const k of FILTER_KEYS) {
        const v = r.interpreted[k as keyof EventFilter];
        if (v) next.set(k, String(v));
      }
      next.set("nl", nl.trim());
      if (hideDemo) next.set("hide_demo", "1");
      setParams(next);
      setMethod(r.method);
    } catch (err) {
      setSearchError(err as Error);
    } finally {
      setSearching(false);
    }
  }

  const active = FILTER_KEYS.filter((k) => params.get(k));
  const valueLabel = (k: FilterKey, v: string) =>
    k === "market" || k === "implementer"
      ? label("country", v)
      : k === "instrument_group" || k === "stage" || k === "sector"
        ? label(k, v)
        : k === "q"
          ? `“${v}”`
          : v;

  const select = (key: FilterKey, options: string[], kind: string) => (
    <label className="field compact" htmlFor={`f-${key}`}>
      <span>{FILTER_NAMES[key]}</span>
      <select id={`f-${key}`} value={get(key)} onChange={(e) => set(key, e.target.value || null)}>
        <option value="">Any</option>
        {options.map((o) => (
          <option key={o} value={o}>
            {label(kind, o)}
          </option>
        ))}
      </select>
    </label>
  );

  return (
    <div className="page">
      <header className="page-head">
        <p className="eyebrow">Event explorer · public</p>
        <h1>Every trade-policy event we track</h1>
        <p className="muted">Updated daily. Search in plain words, or filter by the controlled fields.</p>
      </header>

      <form className="search" onSubmit={search} role="search">
        <label htmlFor="nl" className="visually-hidden">
          Search events in plain words
        </label>
        <input
          id="nl"
          value={nl}
          onChange={(e) => setNl(e.target.value)}
          placeholder="e.g. steel tariffs in the EU, anti-dumping on Chinese aluminium"
        />
        <button className="btn primary" type="submit" disabled={searching}>
          {searching ? "Searching…" : "Search"}
        </button>
      </form>
      {searchError && <ErrorBox error={searchError} />}

      {active.length > 0 && (
        <div className="row small active-filters">
          <span className="muted">{method ? `${METHOD_TEXT[method]}:` : "Filters:"}</span>
          {active.map((k) => (
            <button key={k} className="chip removable" onClick={() => set(k, null)} aria-label={`Remove ${FILTER_NAMES[k]} filter`}>
              {FILTER_NAMES[k]} = {valueLabel(k, params.get(k)!)} <span aria-hidden="true">×</span>
            </button>
          ))}
          <button className="link-btn" onClick={() => setParams(new URLSearchParams(), { replace: true })}>
            Clear all
          </button>
        </div>
      )}

      {vocab && (
        <div className="filters">
          {select("market", vocab.implementers.filter((m) => m !== "unknown"), "country")}
          {select("instrument_group", vocab.instrument_groups, "instrument_group")}
          {select("stage", vocab.stages, "stage")}
          <label className="field compact" htmlFor="f-severity">
            <span>Severity</span>
            <select id="f-severity" value={get("severity")} onChange={(e) => set("severity", e.target.value || null)}>
              <option value="">Any</option>
              {vocab.severities.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
          <label className="field compact" htmlFor="f-direction">
            <span>Direction</span>
            <select id="f-direction" value={get("direction")} onChange={(e) => set("direction", e.target.value || null)}>
              <option value="">Any</option>
              {vocab.directions.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
          {select("sector", vocab.sectors, "sector")}
          <label className="field compact" htmlFor="f-hs">
            <span>HS prefix</span>
            <input
              id="f-hs"
              inputMode="numeric"
              placeholder="72 or 7208"
              defaultValue={get("hs")}
              key={get("hs")}
              onBlur={(e) => set("hs", /^\d{2}(\d{2})?$/.test(e.target.value) ? e.target.value : null)}
              onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
            />
          </label>
          <label className="field compact" htmlFor="f-sort">
            <span>Sort</span>
            <select id="f-sort" value={sort} onChange={(e) => set("sort", e.target.value === "last_updated" ? null : e.target.value)}>
              <option value="last_updated">Last updated</option>
              <option value="probability">Probability</option>
              <option value="severity">Severity</option>
            </select>
          </label>
          <label className="check" htmlFor="f-demo">
            <input id="f-demo" type="checkbox" checked={hideDemo} onChange={(e) => set("hide_demo", e.target.checked ? "1" : null)} />
            Hide demo data
          </label>
        </div>
      )}

      {loading && <Loading what="Loading events" />}
      {error && <ErrorBox error={error} />}
      {data && (
        <>
          <DemoBanner meta={data.meta} />
          <p className="small muted">
            {data.total} event{data.total === 1 ? "" : "s"} as of {data.as_of}
          </p>
          {data.items.length === 0 ? (
            <Empty>No events match. Remove a filter or try other words.</Empty>
          ) : (
            <div className="grid">
              {data.items.map((e) => (
                <EventRow key={e.event_id} e={e} />
              ))}
            </div>
          )}
          {data.total > PAGE && (
            <nav className="row pager" aria-label="Pages">
              <button className="btn ghost" disabled={offset === 0} onClick={() => set("offset", String(Math.max(0, offset - PAGE)) || null)}>
                Previous
              </button>
              <span className="small muted">
                {offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}
              </span>
              <button className="btn ghost" disabled={offset + PAGE >= data.total} onClick={() => set("offset", String(offset + PAGE))}>
                Next
              </button>
            </nav>
          )}
        </>
      )}
    </div>
  );
}
