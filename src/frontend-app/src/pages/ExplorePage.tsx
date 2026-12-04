import { useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api } from "../api";
import { OfficialRecord } from "../components/Official";
import { WatchRow } from "../components/rows";
import { Loading, Problem } from "../components/Shell";
import { useApp, useAsync } from "../state";
import type { ListResult, SearchResult, Status } from "../types";

const STATUS: [Status | "", string][] = [["", "All"], ["active", "Open"], ["news_only", "News only"], ["in_force", "In force"], ["ended", "Ended"]];

/** Two lists: the official record from 2025 on (the default), and the duty cases of 2018-2024 (?list=duty). */
export function ExplorePage() {
  const [params] = useSearchParams();
  return params.get("list") === "duty" ? <DutyCases /> : <OfficialRecord />;
}

/** Every duty case, not only matched ones: natural-language search with the reading shown back, and filters. */
function DutyCases() {
  const { asOf, profile } = useApp();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const country = params.get("country") ?? "";
  const hs = params.get("hs") ?? "";
  const status = (params.get("status") ?? "") as Status | "";
  const [text, setText] = useState(q);
  const [limit, setLimit] = useState(30);
  const countries = useAsync(() => api.countries(), []);

  const set = (k: string, v: string) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v);
    else next.delete(k);
    setParams(next, { replace: true });
    setLimit(30);
  };

  const res = useAsync<ListResult | SearchResult>(
    () => (q ? api.search(q, profile, asOf) : api.list({ asOf, country, hs, status, limit })),
    [q, country, hs, status, asOf, limit, JSON.stringify(profile)],
  );
  const interp = res.data && "interpreted" in res.data ? res.data.interpreted : null;

  return (
    <>
      <section className="stack" style={{ gap: 16, paddingTop: 16 }}>
        <div className="eyebrow">Explore</div>
        <h1 className="h1">US duty cases, to the end of 2024.</h1>
        <p className="lede">Search in plain words, or filter by country, product and where the case stands.</p>
      </section>
      <form
        className="form"
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          set("q", text.trim());
        }}
      >
        <div className="field">
          <label htmlFor="q">What about…</label>
          <div className="row" style={{ gap: 10 }}>
            <input id="q" className="input grow" style={{ flex: "1 1 320px" }} value={text} onChange={(e) => setText(e.target.value)}
              placeholder="steel from China in force, or pressure washers from Vietnam" />
            <button type="submit" className="btn-hero">Search</button>
            {q && <button type="button" className="btn-outline" onClick={() => { setText(""); set("q", ""); }}>Clear</button>}
          </div>
        </div>
        {interp && (
          <div className="chips" aria-live="polite">
            <span className="muted">We read this as:</span>
            {interp.products.map((p) => <span key={p.label} className="chip">{p.label}{p.hs.length ? `, HS ${p.hs.slice(0, 3).join(", ")}` : ""}</span>)}
            {interp.origins.map((o) => <span key={o.code} className="chip">From {o.name}</span>)}
            {interp.status && <span className="chip">{STATUS.find(([k]) => k === interp.status)?.[1]}</span>}
            {!interp.products.length && !interp.origins.length && !interp.status && <span className="chip">Words in the product name</span>}
          </div>
        )}
        {!q && (
          <div className="row" style={{ gap: 12, alignItems: "flex-end" }}>
            <div className="field" style={{ flex: "1 1 200px" }}>
              <label htmlFor="country" className="small">Country of origin</label>
              <select id="country" className="input sm" value={country} onChange={(e) => set("country", e.target.value)}>
                <option value="">Any</option>
                {countries.data?.items.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
              </select>
            </div>
            <div className="field" style={{ flex: "0 1 160px" }}>
              <label htmlFor="hs" className="small">HS code</label>
              <input id="hs" className="input sm" inputMode="numeric" pattern="\d{2}(\d{2})?" placeholder="e.g. 8424" defaultValue={hs}
                onBlur={(e) => set("hs", /^\d{2}(\d{2})?$/.test(e.target.value) ? e.target.value : "")} />
            </div>
            <div className="row" role="group" aria-label="Where it stands" style={{ gap: 6 }}>
              {STATUS.map(([k, label]) => (
                <button key={k || "all"} type="button" className="seg-btn" aria-pressed={status === k} onClick={() => set("status", k)}>{label}</button>
              ))}
            </div>
          </div>
        )}
      </form>
      {res.error && <Problem message={res.error} />}
      {!res.data && !res.error && <Loading label="Searching" />}
      {res.data && (
        <section className="stack" style={{ gap: 14 }}>
          <div className="section-head">
            <h2 className="h2">{res.data.total} {res.data.total === 1 ? "measure" : "measures"}</h2>
            <span className="muted s15">{profile ? "Numbers are for your order date." : "Numbers are for the next 8 weeks."}</span>
          </div>
          {res.data.items.length > 0 ? (
            <ul className="list">{res.data.items.map((s) => <li key={s.id}><WatchRow s={s} /></li>)}</ul>
          ) : (
            <p className="muted">Nothing matches. Try fewer words, or another country.</p>
          )}
          {!q && res.data.total > res.data.items.length && (
            <button type="button" className="btn-outline" style={{ alignSelf: "flex-start" }} onClick={() => setLimit(limit + 30)}>Show more</button>
          )}
        </section>
      )}
    </>
  );
}
