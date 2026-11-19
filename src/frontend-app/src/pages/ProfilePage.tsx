import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { api } from "../api";
import { Problem } from "../components/Shell";
import { mondayOf } from "../format";
import { useApp, useAsync } from "../state";
import type { Profile } from "../types";
import { Onboarding, draftToProfile } from "./Onboarding";

/** Correct what the parser understood: every item is editable, and nothing is stored on the server. */
export function ProfilePage() {
  const { profile } = useApp();
  if (!profile) return <Onboarding />;
  return <Editor initial={profile} />;
}

function Editor({ initial }: { initial: Profile }) {
  const { setProfile, link, asOf } = useApp();
  const navigate = useNavigate();
  const [p, setP] = useState<Profile>(initial);
  const [orderMode, setOrderMode] = useState<"date" | "lead">(initial.order.lead_weeks ? "lead" : "date");
  const [newCountry, setNewCountry] = useState("");
  const [label, setLabel] = useState("");
  const [hs, setHs] = useState("");
  const [text, setText] = useState(initial.raw_text);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const countries = useAsync(() => api.countries(), []);

  const save = () => {
    setProfile(p);
    navigate(link("/"));
  };
  const reparse = async () => {
    setBusy(true);
    setError(null);
    try {
      const d = await api.parse(text, "", asOf);
      setP({ ...draftToProfile(d, asOf), order: Object.keys(d.order).length ? d.order : p.order, created_week: p.created_week ?? mondayOf(asOf),
        follow: p.follow, mute: p.mute });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <section className="stack" style={{ gap: 16, paddingTop: 16 }}>
        <div className="eyebrow">Your profile</div>
        <h1 className="h1">Check what we understood.</h1>
        <p className="lede">Every number on the brief is worked out for these goods, these origins and this date. Your profile stays in this browser.</p>
      </section>

      <form className="form" onSubmit={(e) => { e.preventDefault(); void reparse(); }}>
        <div className="field">
          <label htmlFor="desc">Describe it again</label>
          <textarea id="desc" rows={2} className="input" value={text} onChange={(e) => setText(e.target.value)} />
        </div>
        <button type="submit" className="btn-outline" style={{ alignSelf: "flex-start" }} disabled={busy}>{busy ? "Reading…" : "Read it again"}</button>
        {error && <Problem message={error} />}
      </form>

      <form className="form" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0, gap: 10 }}>
          <legend className="label" style={{ marginBottom: 8 }}>Goods</legend>
          <ul className="chips">
            {p.products.map((g) => (
              <li key={g.label} className="chip" style={{ display: "inline-flex", gap: 8, alignItems: "center" }}>
                {g.label}{g.hs.length ? `, HS ${g.hs.join(", ")}` : ""}
                <button type="button" className="linkish" aria-label={`Remove ${g.label}`} onClick={() => setP({ ...p, products: p.products.filter((x) => x !== g) })}>Remove</button>
              </li>
            ))}
            {!p.products.length && <li className="muted">None: every product matches.</li>}
          </ul>
          <div className="row" style={{ gap: 8, alignItems: "flex-end" }}>
            <div className="field" style={{ flex: "2 1 220px" }}>
              <label htmlFor="g-label" className="small">Product</label>
              <input id="g-label" className="input sm" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="pressure washers" />
            </div>
            <div className="field" style={{ flex: "1 1 140px" }}>
              <label htmlFor="g-hs" className="small">HS codes <span className="muted">(optional)</span></label>
              <input id="g-hs" className="input sm" value={hs} onChange={(e) => setHs(e.target.value)} placeholder="8424" />
            </div>
            <button type="button" className="btn-outline" disabled={!label.trim()} onClick={() => {
              const codes = hs.split(/[^0-9]+/).filter((c) => /^\d{2}(\d{2})?$/.test(c));
              setP({ ...p, products: [...p.products, { label: label.trim().toLowerCase(), hs: codes }] });
              setLabel("");
              setHs("");
            }}>Add</button>
          </div>
        </fieldset>

        <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0, gap: 10 }}>
          <legend className="label" style={{ marginBottom: 8 }}>Origins</legend>
          <ul className="chips">
            {p.origins.map((o) => (
              <li key={o.code} className="chip" style={{ display: "inline-flex", gap: 8, alignItems: "center" }}>
                {o.name}
                <button type="button" className="linkish" aria-label={`Remove ${o.name}`} onClick={() => setP({ ...p, origins: p.origins.filter((x) => x.code !== o.code) })}>Remove</button>
              </li>
            ))}
            {!p.origins.length && <li className="muted">None: every origin matches.</li>}
          </ul>
          <div className="row" style={{ gap: 8, alignItems: "flex-end" }}>
            <div className="field" style={{ flex: "0 1 280px" }}>
              <label htmlFor="o-add" className="small">Add an origin</label>
              <select id="o-add" className="input sm" value={newCountry} onChange={(e) => setNewCountry(e.target.value)}>
                <option value="">Choose a country</option>
                {countries.data?.items.filter((c) => !p.origins.some((o) => o.code === c.code)).map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
              </select>
            </div>
            <button type="button" className="btn-outline" disabled={!newCountry} onClick={() => {
              const c = countries.data?.items.find((x) => x.code === newCountry);
              if (c) setP({ ...p, origins: [...p.origins, c] });
              setNewCountry("");
            }}>Add</button>
          </div>
        </fieldset>

        <div className="row" style={{ gap: 16 }}>
          <div className="field" style={{ flex: "0 1 240px" }}>
            <label htmlFor="role">You are</label>
            <select id="role" className="input sm" value={p.role} onChange={(e) => setP({ ...p, role: e.target.value as Profile["role"] })}>
              <option value="importer">an importer</option>
              <option value="exporter">an exporter</option>
            </select>
          </div>
          <div className="field" style={{ flex: "0 1 240px" }}>
            <label htmlFor="home">Into</label>
            <select id="home" className="input sm" value={p.home} onChange={(e) => setP({ ...p, home: e.target.value })}>
              <option value="US">the US</option>
              <option value="EU">the EU</option>
              <option value="GB">the UK</option>
              <option value="other">somewhere else</option>
            </select>
          </div>
        </div>
        {(p.home !== "US" || p.role !== "importer") && <p className="small muted" style={{ margin: 0 }}>We follow US import measures only for now, so the brief will be empty.</p>}

        <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0, gap: 10 }}>
          <legend className="label" style={{ marginBottom: 8 }}>Your date</legend>
          <div className="row" role="group" aria-label="Order date or lead time" style={{ gap: 6 }}>
            <button type="button" className="seg-btn" aria-pressed={orderMode === "date"} onClick={() => setOrderMode("date")}>Next order date</button>
            <button type="button" className="seg-btn" aria-pressed={orderMode === "lead"} onClick={() => setOrderMode("lead")}>Usual lead time</button>
          </div>
          {orderMode === "date" ? (
            <div className="field" style={{ maxWidth: 260 }}>
              <label htmlFor="o-date" className="small">Next order</label>
              <input id="o-date" type="date" className="input sm" value={p.order.date ?? ""} onChange={(e) => setP({ ...p, order: e.target.value ? { date: e.target.value } : {} })} />
            </div>
          ) : (
            <div className="field" style={{ maxWidth: 260 }}>
              <label htmlFor="o-lead" className="small">Weeks from order to arrival</label>
              <input id="o-lead" type="number" min={1} max={52} className="input sm" value={p.order.lead_weeks ?? ""}
                onChange={(e) => setP({ ...p, order: e.target.value ? { lead_weeks: Math.max(1, Math.min(52, Number(e.target.value))) } : {} })} />
            </div>
          )}
          <span className="small muted">Without a date, numbers are for the next 8 weeks.</span>
        </fieldset>

        {(p.follow?.length || p.mute?.length) ? (
          <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0, gap: 10 }}>
            <legend className="label" style={{ marginBottom: 8 }}>Measures you picked by hand</legend>
            <ul className="chips">
              {p.follow?.length ? <li className="chip" style={{ display: "inline-flex", gap: 8 }}>Following {p.follow.length}
                <button type="button" className="linkish" onClick={() => setP({ ...p, follow: [] })}>Clear</button></li> : null}
              {p.mute?.length ? <li className="chip" style={{ display: "inline-flex", gap: 8 }}>Marked not relevant {p.mute.length}
                <button type="button" className="linkish" onClick={() => setP({ ...p, mute: [] })}>Clear</button></li> : null}
            </ul>
          </fieldset>
        ) : null}

        <div className="row" style={{ gap: 12 }}>
          <button type="submit" className="btn-hero">Save and see my brief</button>
          <button type="button" className="btn-outline" onClick={() => { setProfile(null); navigate(link("/")); }}>Start over</button>
        </div>
      </form>
    </>
  );
}
