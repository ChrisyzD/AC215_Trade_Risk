import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api } from "../api";
import { Problem } from "../components/Shell";
import { StepDots } from "../components/steps";
import { fmt, mondayOf, pct, plural } from "../format";
import { presets } from "../presets";
import { useApp, useAsync } from "../state";
import type { Country, Order, Patch, Preview, Product, Profile, ProfileDraft } from "../types";

export function draftToProfile(d: ProfileDraft, asOf: string): Profile {
  return {
    role: d.role, home: d.home, origins: d.origins, products: d.products, order: d.order, order_from: d.order_from,
    raw_text: d.raw_text, created_week: mondayOf(asOf),
  };
}

/** What the user changed by hand on top of what we read; kept while they keep typing. */
interface Edits {
  removed: string[]; // "p:<label>", "o:<code>", "order"
  replaced: Record<string, Product>;
  products: Product[];
  origins: Country[];
  order: Order | null;
  skip: string[]; // questions answered or dismissed
}

const NO_EDITS: Edits = { removed: [], replaced: {}, products: [], origins: [], order: null, skip: [] };

export function merge(d: ProfileDraft | null, e: Edits): Omit<Profile, "raw_text"> {
  const base = d ?? { role: "importer" as const, home: "US", origins: [], products: [], order: {}, order_from: null };
  const products = base.products.filter((p) => !e.removed.includes(`p:${p.label}`))
    .map((p) => (e.replaced[p.label] ? { ...e.replaced[p.label], from: p.from } : p));
  for (const p of e.products) if (!products.some((x) => x.label === p.label)) products.push(p);
  const origins = base.origins.filter((o) => !e.removed.includes(`o:${o.code}`));
  for (const o of e.origins) if (!origins.some((x) => x.code === o.code)) origins.push(o);
  const order = e.order ?? (e.removed.includes("order") ? {} : base.order);
  return { role: base.role, home: base.home, products, origins, order, order_from: e.order ? null : base.order_from };
}

export function apply(e: Edits, patch: Patch, questionId: string): Edits {
  const skip = [...e.skip, questionId];
  switch (patch.op) {
    case "replace_product":
      return { ...e, skip, replaced: { ...e.replaced, [patch.label]: patch.product },
        products: e.products.map((p) => (p.label === patch.label ? patch.product : p)) };
    case "add_origin":
      return { ...e, skip, origins: [...e.origins, patch.origin], removed: e.removed.filter((r) => r !== `o:${patch.origin.code}`) };
    case "order":
      return { ...e, skip, order: patch.order };
    default:
      return { ...e, skip };
  }
}

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/** One box for everything; what it means appears beside it as you type, and only questions that change it are asked. */
export function Onboarding() {
  const { asOf, setAsOf, setProfile, meta, link } = useApp();
  const navigate = useNavigate();
  const [text, setText] = useState("");
  const [edits, setEdits] = useState<Edits>(NO_EDITS);
  const [draft, setDraft] = useState<ProfileDraft | null>(null);
  const [reading, setReading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const typed = useDebounced(text.trim(), 700);

  useEffect(() => {
    if (!typed) {
      setDraft(null);
      return;
    }
    let live = true;
    setReading(true);
    api.parse(typed, "", asOf).then(
      (d) => live && (setDraft(d), setError(null), setReading(false)),
      (e: Error) => live && (setError(e.message), setReading(false)),
    );
    return () => {
      live = false;
    };
  }, [typed, asOf]);

  const profile = useMemo(() => merge(draft, edits), [draft, edits]);
  const ready = profile.products.length > 0 || profile.origins.length > 0;
  const key = useDebounced(JSON.stringify([profile, edits.skip, asOf]), 250);
  const [preview, setPreview] = useState<Preview | null>(null);
  useEffect(() => {
    if (!ready) {
      setPreview(null);
      return;
    }
    let live = true;
    api.preview({ ...profile, raw_text: text }, asOf, edits.skip).then((p) => live && setPreview(p), () => undefined);
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, ready]);

  const start = () => {
    setProfile({ ...profile, raw_text: text, created_week: mondayOf(asOf), follow: [], mute: [] });
    navigate(link("/"));
  };
  const all = presets(meta);
  const fill = (t: string) => {
    setEdits(NO_EDITS);
    setText(t);
    setAsOf(meta.example.as_of);
  };
  const example = () => fill(all[0].text);

  return (
    <section className="onboard">
      <div className="stack" style={{ flex: "3 1 460px", minWidth: 0, gap: 20 }}>
        <h1 className="h1-onboard">Tell us what you trade.</h1>
        <p className="lede" style={{ maxWidth: 560, margin: 0 }}>
          In your own words, as you would tell a partner. What it means for you appears beside it as you type.
        </p>
        <div className="form" style={{ gap: 12 }}>
          <label htmlFor="imports" className="label">What do you buy or sell, from where to where, and when is your next order?</label>
          <textarea id="imports" rows={4} className="input" value={text} autoFocus
            onChange={(e) => setText(e.target.value)}
            placeholder="We supply auto repair shops across the US. We import auto parts from Mexico and Canada, and motor oil refined from Saudi crude oil. Next order in a month." />
          <div className="row" style={{ justifyContent: "space-between", alignItems: "center", gap: 8 }}>
            <span className="small muted" aria-live="polite">
              {reading ? "Reading…" : draft ? (draft.method === "gemini" ? "Read by Gemini. Check the profile beside it." : "Read by our keyword parser. Check the profile beside it.") : "Nothing is stored on our side."}
            </span>
            <button type="button" className="linkish" onClick={example}>Try the worked example</button>
          </div>
        </div>
        {!text && (
          <section className="card how-use" aria-labelledby="how-use">
            <h2 id="how-use" className="h2" style={{ fontSize: 22 }}>How to use</h2>
            <ol className="how-use-steps">
              <li><span className="semibold">Describe your business</span> in a sentence or two: what you buy or sell, from where, to where.</li>
              <li><span className="semibold">Check what we understood.</span> Your goods, countries and sea routes appear beside the box; correct anything.</li>
              <li><span className="semibold">Read the news that touches you.</span> New reports from around the world are checked against your trade every 15 minutes.</li>
            </ol>
            <div className="stack" style={{ gap: 8 }}>
              <div className="eyebrow">Or start from one of these</div>
              <ul className="presets" aria-label="Preset businesses">
                {all.map((p) => (
                  <li key={p.label}>
                    <button type="button" className="preset" onClick={() => fill(p.text)}>
                      <span className="semibold">{p.label}</span>
                      <span className="small muted">{p.text}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          </section>
        )}
        {error && <Problem message={error} />}
        {preview?.questions.map((q) => (
          <div key={q.id} className="card question" role="group" aria-labelledby={`q-${q.id}`}>
            <div className="eyebrow link">One question</div>
            <h2 id={`q-${q.id}`} className="h2" style={{ fontSize: 22 }}>{q.text}</h2>
            <p className="muted s15" style={{ margin: 0 }}>{q.why}</p>
            <div className="chips">
              {q.options.map((o) => (
                <button key={o.label} type="button" className="answer" onClick={() => setEdits(apply(edits, o.patch, q.id))}>
                  <span className="semibold">{o.label}</span>{o.detail && <span className="small muted">{o.detail}</span>}
                </button>
              ))}
            </div>
          </div>
        ))}
        {draft?.notes.length ? (
          <ul className="small muted stack" style={{ margin: 0, paddingLeft: 18, gap: 4 }}>
            {draft.notes.map((n) => <li key={n}>{n}</li>)}
          </ul>
        ) : null}
      </div>

      <aside className="onboard-side" aria-label="Your profile and what it shows">
        <ProfileCard profile={profile} edits={edits} setEdits={setEdits} />
        <PreviewCard preview={ready ? preview : null} profile={profile} />
        <button type="button" className="btn-hero" style={{ alignSelf: "stretch" }} disabled={!ready} onClick={start}>
          {ready ? "Start my brief" : "Describe your goods to start"}
        </button>
        <p className="small muted" style={{ margin: 0, textAlign: "center" }}>
          <Link to={link("/explore")} className="semibold">Or browse all measures without a profile</Link>
        </p>
      </aside>
    </section>
  );
}

function Source({ from, label }: { from?: string | null; label: string }) {
  if (from === null || from === undefined) return <span className="src">we added this</span>;
  if (from.toLowerCase() === label.toLowerCase()) return null;
  return <span className="src">you wrote “{from}”</span>;
}

function ProfileCard({ profile, edits, setEdits }: { profile: Omit<Profile, "raw_text">; edits: Edits; setEdits: (e: Edits) => void }) {
  const [adding, setAdding] = useState("");
  const countries = useAsync(() => api.countries(), []);
  const remove = (k: string) => setEdits({
    ...edits, removed: [...edits.removed, k],
    products: k.startsWith("p:") ? edits.products.filter((p) => `p:${p.label}` !== k) : edits.products,
    origins: k.startsWith("o:") ? edits.origins.filter((o) => `o:${o.code}` !== k) : edits.origins,
    order: k === "order" ? null : edits.order,
  });
  const addProduct = () => {
    const t = adding.trim();
    if (!t) return;
    const code = t.match(/^(?:hs\s*)?(\d{4})$/i)?.[1];
    const p: Product = code ? { label: `HS ${code}`, hs: [code], from: t } : { label: t.toLowerCase(), hs: [], match: "name", from: t };
    setEdits({ ...edits, products: [...edits.products, p], removed: edits.removed.filter((r) => r !== `p:${p.label}`) });
    setAdding("");
  };
  const o = profile.order;
  return (
    <div className="card profile-card">
      <div className="eyebrow">Your profile</div>
      <div className="stack" style={{ gap: 8 }}>
        <div className="label">Goods</div>
        <ul className="chips">
          {profile.products.map((p) => (
            <li key={p.label} className={`tag${p.from === null ? " inferred" : ""}`}>
              <span className="stack" style={{ gap: 0 }}>
                <span className="semibold">{p.label}{p.hs.length ? <span className="muted"> · HS {p.hs.slice(0, 3).join(", ")}{p.hs.length > 3 ? "…" : ""}</span> : null}</span>
                <Source from={p.from} label={p.label} />
              </span>
              <button type="button" className="x" aria-label={`Remove ${p.label}`} onClick={() => remove(`p:${p.label}`)}>×</button>
            </li>
          ))}
          {!profile.products.length && <li className="muted s15">None yet</li>}
        </ul>
        <form className="row" style={{ gap: 8 }} onSubmit={(e) => { e.preventDefault(); addProduct(); }}>
          <label htmlFor="add-good" className="sr-only">Add a product or HS code</label>
          <input id="add-good" className="input sm" style={{ flex: 1, minWidth: 0 }} value={adding} onChange={(e) => setAdding(e.target.value)} placeholder="Add a product or HS code" />
          <button type="submit" className="btn-outline sm" disabled={!adding.trim()}>Add</button>
        </form>
      </div>
      <div className="stack" style={{ gap: 8 }}>
        <div className="label">From</div>
        <ul className="chips">
          {profile.origins.map((c) => (
            <li key={c.code} className={`tag${c.from === null ? " inferred" : ""}`}>
              <span className="semibold">{c.name}</span>
              <button type="button" className="x" aria-label={`Remove ${c.name}`} onClick={() => remove(`o:${c.code}`)}>×</button>
            </li>
          ))}
          {!profile.origins.length && <li className="muted s15">Any country</li>}
        </ul>
        <label htmlFor="add-origin" className="sr-only">Add a country</label>
        <select id="add-origin" className="input sm" value="" onChange={(e) => {
          const c = countries.data?.items.find((x) => x.code === e.target.value);
          if (c) setEdits({ ...edits, origins: [...edits.origins, c], removed: edits.removed.filter((r) => r !== `o:${c.code}`) });
        }}>
          <option value="">Add a country…</option>
          {countries.data?.items.filter((c) => !profile.origins.some((x) => x.code === c.code)).map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
        </select>
      </div>
      <div className="stack" style={{ gap: 8 }}>
        <div className="label">Next order</div>
        {o.date || o.lead_weeks ? (
          <ul className="chips">
            <li className="tag flag">
              <span className="stack" style={{ gap: 0 }}>
                <span className="semibold">{o.date ? fmt(o.date) : `${o.lead_weeks} weeks lead time`}</span>
                {profile.order_from && <span className="src">you wrote “{profile.order_from}”</span>}
              </span>
              <button type="button" className="x" aria-label="Remove the order date" onClick={() => remove("order")}>×</button>
            </li>
          </ul>
        ) : (
          <div className="row" style={{ gap: 8, alignItems: "center" }}>
            <label htmlFor="order-date" className="sr-only">Next order date</label>
            <input id="order-date" type="date" className="input sm" style={{ flex: 1, minWidth: 0 }}
              onChange={(e) => e.target.value && setEdits({ ...edits, order: { date: e.target.value } })} />
            <span className="small muted">or the next 8 weeks</span>
          </div>
        )}
      </div>
      <p className="small muted" style={{ margin: 0 }}>Importing into {profile.home === "US" ? "the US" : profile.home}. Click × to drop anything we got wrong.</p>
    </div>
  );
}

function PreviewCard({ preview, profile }: { preview: Preview | null; profile: Omit<Profile, "raw_text"> }) {
  if (!preview) {
    return (
      <div className="card dashed preview-card">
        <div className="eyebrow">Your brief would show</div>
        <p className="muted s15" style={{ margin: 0 }}>Name a product or a country, and the measures that touch it appear here.</p>
      </div>
    );
  }
  const n = preview.open;
  return (
    <div className="card preview-card" aria-live="polite">
      <div className="eyebrow">Your brief would show · {fmt(preview.week)}</div>
      <div className="row" style={{ alignItems: "baseline", gap: 10 }}>
        <span className="preview-n">{n}</span>
        <span className="mid">{n === 1 ? "open measure touches" : "open measures touch"} {profile.products.length ? "your goods" : "these origins"}</span>
      </div>
      {preview.per_product.length > 1 && (
        <p className="small muted" style={{ margin: 0 }}>{preview.per_product.map((p) => `${p.label}: ${p.count}`).join(" · ")}</p>
      )}
      {n === 0 && (
        <p className="muted s15" style={{ margin: 0 }}>
          None of the {preview.followed_open} open US cases we follow matches yet. That can be good news; check the goods and origins above.
        </p>
      )}
      <ul className="list">
        {preview.measures.map((m) => (
          <li key={m.id} className="preview-row">
            <span className="stack" style={{ flex: 1, minWidth: 0, gap: 4 }}>
              <span className="semibold s15">{m.title}</span>
              <StepDots states={m.steps.states} />
            </span>
            <span className="stack" style={{ alignItems: "flex-end", gap: 0 }}>
              <span className="preview-num">{m.number ? pct(m.number.main) : "–"}</span>
              <span className="small muted">{m.number ? m.number.label : m.status === "news_only" ? "news only" : ""}</span>
            </span>
          </li>
        ))}
      </ul>
      {n > preview.measures.length && <p className="small muted" style={{ margin: 0 }}>and {n - preview.measures.length} more {plural(n - preview.measures.length, "measure")}.</p>}
    </div>
  );
}
