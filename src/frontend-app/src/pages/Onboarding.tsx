import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api } from "../api";
import { Info } from "../components/Info";
import { Problem } from "../components/Shell";
import { country, fmt, joinNames, mondayOf } from "../format";
import { LiveStrip, useLive } from "../components/Live";
import { goodName, TRY_KEY } from "../components/News";
import { StageLegend } from "../components/visual";
import { newPage } from "../motion";
import { presets } from "../presets";
import { useApp } from "../state";
import { forgetTrade, savedTrades, saveTrade } from "../trades";
import type { MatchingProfile, Profile } from "../types";

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/** The trade as it was read, without the items the user dropped ("b:<label>" a good bought, "s:<label>" one sold). */
export function without(m: MatchingProfile, removed: string[]): MatchingProfile {
  return { ...m, buys: m.buys.filter((b) => !removed.includes(`b:${b.label}`)), sells: m.sells.filter((s) => !removed.includes(`s:${s.label}`)) };
}

/** The profile kept in the browser: the trade as read (what the news is matched on), and the same in the shape the
 *  duty-case pages take (goods, and the countries on the other side of the trade). */
export function toProfile(m: MatchingProfile, asOf: string): Profile {
  const partners = [...new Set([...m.buys.flatMap((b) => b.from), ...m.sells.flatMap((s) => s.to)])].filter((c) => c && c !== m.home);
  const goods = [...m.buys, ...m.sells];
  const seen = new Set<string>();
  return {
    role: m.role === "exporter" ? "exporter" : "importer", home: m.home,
    origins: partners.map((c) => ({ code: c, name: country(c), from: m.country_spans?.[c] ?? null })),
    products: goods.filter((g) => !seen.has(g.label) && seen.add(g.label)).map((g) => ({ label: g.label, hs: g.hs, from: g.from_text })),
    order: m.horizon ?? {}, order_from: m.horizon_from, raw_text: m.raw_text, matching: m, created_week: mondayOf(asOf),
    follow: [], mute: [],
  };
}

function Wrote({ from, label }: { from?: string | null; label: string }) {
  if (from == null) return <span className="src">we added this</span>;
  if (from.toLowerCase() === label.toLowerCase()) return null;
  return <span className="src">you wrote “{from}”</span>;
}

/** Where a good is sold: "in the US (your home market) and to Canada". */
function sellTo(to: string[], home: string, place: (c: string) => string = country): string {
  const abroad = to.filter((c) => c !== home).map(place);
  const parts = [to.includes(home) ? `in ${country(home)} (your home market)` : "", abroad.length ? `to ${joinNames(abroad)}` : ""].filter(Boolean);
  return parts.length ? parts.join(" and ") : "market not stated";
}

/** Does the reading cross a border anywhere? A bakery that sells bread in its own town is not a trade we can watch. */
function crossesBorder(m: MatchingProfile): boolean {
  return m.buys.some((b) => b.from.some((c) => c !== m.home)) || m.sells.some((s) => s.to.some((c) => c !== m.home));
}

const ROLE: Record<MatchingProfile["role"], string> = { importer: "You import", exporter: "You export", both: "You import and export" };

/** What we understood, in the terms of a trade: who you are, what you buy from where, what you sell to where, and
 *  when you next order. Each item says which of your words it came from and can be dropped. */
function TradeCard({ m, reading, removed, onRemove, onRestore }: { m: MatchingProfile | null; reading: boolean; removed: string[]; onRemove: (k: string) => void; onRestore: (k: string) => void }) {
  if (!m) {
    return (
      <div className="card dashed">
        <div className="eyebrow">Your trade, as we read it</div>
        <p className="muted" style={{ margin: 0 }}>{reading ? "Reading…" : "What we understood will appear here as you type."}</p>
      </div>
    );
  }
  const h = m.horizon ?? {};
  // a country as the reader wrote it, when we filed it under a bloc: "Germany (EU)"
  const place = (c: string) => {
    const wrote = m.country_spans?.[c];
    if (c !== "EU" || !wrote || /^(the )?(eu|europe|european union)$/i.test(wrote)) return country(c);
    return `${/^[A-Za-z]{2}$/.test(wrote) ? country(wrote.toUpperCase()) : wrote} (EU)`;
  };
  return (
    <div className="card" aria-live="polite">
      <div className="eyebrow">Your trade, as we read it</div>
      {(m.buys.length > 0 || m.sells.length > 0) && <p style={{ margin: 0 }}><b>{ROLE[m.role]}</b>, based in {country(m.home)}.</p>}
      {m.buys.length > 0 && (
        <div className="stack" style={{ gap: 6 }}>
          <div className="label">You buy</div>
          <ul className="trade-items">
            {m.buys.map((b) => (
              <li key={b.label}>
                <span className="stack" style={{ gap: 0, minWidth: 0 }}>
                  <span><b>{goodName(b.label)}</b>{b.hs.length ? <span className="muted"> · HS {b.hs.slice(0, 3).join(", ")}</span> : null}</span>
                  <span className="small muted">{b.from.length ? `from ${joinNames(b.from.map(place))}` : "from any country"}</span>
                  <Wrote from={b.from_text} label={b.label} />
                </span>
                <button type="button" className="x" aria-label={`Remove ${b.label}`} onClick={() => onRemove(`b:${b.label}`)}>×</button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {m.sells.length > 0 && (
        <div className="stack" style={{ gap: 6 }}>
          <div className="label">You sell</div>
          <ul className="trade-items">
            {m.sells.map((s) => (
              <li key={s.label}>
                <span className="stack" style={{ gap: 0, minWidth: 0 }}>
                  <span><b>{goodName(s.label)}</b>{s.hs.length ? <span className="muted"> · HS {s.hs.slice(0, 3).join(", ")}</span> : null}</span>
                  <span className="small muted">{sellTo(s.to, m.home, place)}</span>
                  <Wrote from={s.from_text} label={s.label} />
                </span>
                <button type="button" className="x" aria-label={`Remove ${s.label}`} onClick={() => onRemove(`s:${s.label}`)}>×</button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {!m.buys.length && !m.sells.length && <p style={{ margin: 0 }}>We could not read a trade in that. Name what you buy or sell, and the countries.</p>}
      {(m.buys.length > 0 || m.sells.length > 0) && !crossesBorder(m) && (
        <p style={{ margin: 0 }}>This does not look like cross-border trade: we found no other country you buy from or sell to. Name the countries.</p>
      )}
      {(m.buys.length > 0 || m.sells.length > 0) && <div className="stack" style={{ gap: 2 }}>
        <div className="label">Next order or shipment</div>
        <span>
          {h.date ? fmt(h.date) : h.lead_weeks ? `${h.lead_weeks} weeks lead time` : <span className="muted">Not stated; we look 8 weeks ahead</span>}
          {m.horizon_from && <span className="src"> · you wrote “{m.horizon_from}”</span>}
        </span>
      </div>}
      {m.notes.length > 0 && (m.buys.length > 0 || m.sells.length > 0) && <ul className="small muted" style={{ margin: 0, paddingLeft: 18 }}>{m.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
      {(m.buys.length > 0 || m.sells.length > 0) && (
        <p className="small muted" style={{ margin: 0 }}>
          Something wrong? Change your sentence, or press × to drop an item.
          <Info label="How your trade is read">
            <span className="ip">HS codes are our reading of your words, not a classification.</span>
            <span className="ip">Ports, sea lanes and delivery terms you name (Jebel Ali, the Red Sea, FOB, DDP) are not used yet: routes are worked out from the two countries.</span>
          </Info>
        </p>
      )}
      {removed.length > 0 && (
        <p className="small" style={{ margin: 0 }}>
          <span className="muted">Dropped: </span>
          {removed.map((k) => (
            <span key={k}>{k.slice(2)} <button type="button" className="linkish" onClick={() => onRestore(k)}>Undo</button>{" "}</span>
          ))}
        </p>
      )}
    </div>
  );
}

/** One box for everything. What it means appears next to it as you type; the sentence is the profile.
 *  `initial` is the sentence of a profile being changed. */
export function Onboarding({ initial = "" }: { initial?: string }) {
  const { asOf, setAsOf, setProfile, profile, meta, link } = useApp();
  const navigate = useNavigate();
  // a business picked on the news page's empty state arrives here once
  const [text, setText] = useState(() => {
    const t = sessionStorage.getItem(TRY_KEY) ?? initial;
    sessionStorage.removeItem(TRY_KEY);
    return t;
  });
  // what was dropped from the reading stays dropped when the same trade is opened again
  const [removed, setRemoved] = useState<string[]>(() => (initial && profile?.raw_text === initial ? profile.dropped ?? [] : []));
  const [read, setRead] = useState<MatchingProfile | null>(null);
  const [readFor, setReadFor] = useState("");      // the sentence the reading on screen belongs to
  const [reading, setReading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const typed = useDebounced(text.trim(), 700);
  const feed = useLive(null);

  useEffect(() => {
    if (!typed) {
      setRead(null);
      return;
    }
    let live = true;
    setReading(true);
    api.read(typed).then(
      (d) => live && (setRead(d), setReadFor(typed), setError(null), setReading(false)),
      (e: Error) => live && (setError(e.message), setReading(false)),
    );
    return () => {
      live = false;
    };
  }, [typed]);

  const m = useMemo(() => (read ? without(read, removed) : null), [read, removed]);
  // the reading must be of the sentence as it now stands: an old one would start the page for another trade
  const current = !reading && readFor === text.trim();
  const ready = current && !!m && m.buys.length + m.sells.length > 0 && crossesBorder(m);
  const [trades, setTrades] = useState(savedTrades);
  const others = trades.filter((t) => t.raw_text !== text);
  const all = presets(meta);
  const fill = (t: string) => {
    setRemoved([]);
    setText(t);
    if (meta.example.as_of) setAsOf(meta.example.as_of);
  };
  const start = () => {
    if (!m) return;
    const next = { ...toProfile({ ...m, raw_text: text }, asOf), dropped: removed, follow: profile?.follow ?? [], mute: profile?.mute ?? [] };
    saveTrade(next);
    setProfile(next);
    navigate(link("/"));
    newPage();      // the first page takes this one's place on "/": it opens as a page, with its motion (motion.ts)
  };

  return (
    <section className="onboard">
      <div className="stack" style={{ flex: "3 1 460px", minWidth: 0, gap: 16 }}>
        <LiveStrip live={feed.live} now={feed.now} />
        <h1 className="h1-onboard">{initial ? "Change your trade." : "Tell us what you trade."}</h1>
        <p className="lede" style={{ margin: 0 }}>
          You get the official US measures on your goods, from the documents themselves, and the trade news that affects
          your goods and routes.
        </p>
        <div className="form">
          <label htmlFor="imports" className="label">What do you buy or sell, from where to where, and when is your next order?</label>
          <textarea id="imports" rows={Math.min(10, Math.max(4, Math.ceil(text.length / 70) + 1))} className="input" value={text} autoFocus
            onChange={(e) => setText(e.target.value)}
            placeholder="Type here. For example: We import auto parts from Mexico into the US; next order in a month." />
          <div className="row" style={{ justifyContent: "space-between", alignItems: "center", gap: 8 }}>
            <span className="small muted" aria-live="polite">
              {reading ? "Reading… this usually takes a few seconds, sometimes up to a minute." : read ? "Check what we understood before you continue." : "In your own words, as you would tell a partner."}
            </span>
          </div>
        </div>
        <p className="small muted" style={{ margin: 0, maxWidth: "72ch" }}>
          Your description is saved only in this browser. To be read, it is sent to our server and to a language model
          (Google Gemini); leave out customer names and anything confidential.
        </p>
        {error && <Problem message={error} />}
        {others.length > 0 && (
          <section className="card" aria-labelledby="saved-trades">
            <h2 id="saved-trades" className="h2">Trades described in this browser</h2>
            <ul className="trade-items" aria-label="Saved trades">
              {others.map((t) => (
                <li key={t.raw_text}>
                  <button type="button" className="linkish saved-trade" onClick={() => { setProfile(t); navigate(link("/")); newPage(); }}>{t.raw_text}</button>
                  <button type="button" className="x" aria-label={`Forget: ${t.raw_text.slice(0, 40)}`} onClick={() => setTrades(forgetTrade(t.raw_text))}>×</button>
                </li>
              ))}
            </ul>
          </section>
        )}
        {!text && (
          <section className="card how-use" aria-labelledby="how-use">
            <h2 id="how-use" className="h2">How to use</h2>
            <ol className="how-use-steps">
              <li><span className="semibold">Describe your business</span> in a sentence or two: what you buy or sell, from where, to where.</li>
              <li><span className="semibold">Check what we understood.</span> Your goods, countries and next order appear as you type; drop anything wrong.</li>
              <li><span className="semibold">See what affects you.</span> The official US measures on your goods come first; then the news, checked against them.</li>
            </ol>
            <div className="stack" style={{ gap: 8 }}>
              <div className="label">Or start from one of these</div>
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
      </div>

      <aside className="onboard-side" aria-label="Your trade and what it shows">
        <div className="trade-read" style={{ opacity: m && !current ? 0.5 : 1 }} aria-busy={m ? !current : undefined}>
        <TradeCard m={m} reading={reading} removed={removed} onRemove={(k) => setRemoved([...removed, k])} onRestore={(k) => setRemoved(removed.filter((x) => x !== k))} />
        </div>
        <button type="button" className="btn-hero" style={{ alignSelf: "stretch" }} disabled={!ready} aria-busy={reading || (!!m && !current)} onClick={start}>
          {ready ? "Show what affects my trade" : m && !current ? "Reading your change…" : "Type your trade on the left first"}
        </button>
        {!m && !reading && (
          <div className="card legend-card">
            <div className="card-title">How to read what you get</div>
            <p className="muted s15" style={{ margin: 0 }}>Every update is placed on the road from talk to law, so you can tell at a glance what applies now and what is only being discussed.</p>
            <StageLegend />
          </div>
        )}
        {initial ? (
          <p className="small muted" style={{ margin: 0, textAlign: "center" }}>
            <button type="button" className="linkish" onClick={() => { setProfile(null); navigate(link("/")); }}>Start over with an empty box</button>
          </p>
        ) : (
          <p className="small muted" style={{ margin: 0, textAlign: "center" }}>
            <Link to={link("/explore")}>Or browse every US measure from 2025 on, from official documents</Link>
          </p>
        )}
      </aside>
    </section>
  );
}
