import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import { api } from "../api";
import { Chip, ErrorBox } from "../components/ui";
import { useApp } from "../context";
import type { HSCodeLabel, ParseMethod, Profile, ProfileFields, Role } from "../types";

export const EXAMPLES = [
  "We import leather footwear and handbags from Brazil and glassware from Canada, and sell to US retailers.",
  "We import aluminium windows and doors from China into Australia.",
  "UK paint maker buying titanium dioxide from China.",
  "Toy company in Ohio. Our ABS plastic and finished toys come from China and Vietnam.",
];

const METHOD_TEXT: Record<ParseMethod, string> = {
  gemini: "Read by Gemini",
  rules: "Read by the keyword parser (no language model configured)",
  rules_fallback: "Read by the keyword parser (the language model was unavailable)",
};

interface Draft extends ProfileFields {
  raw_text: string;
  parse_method: ParseMethod | null;
  notes: string[];
}

function fromProfile(p: Profile): Draft {
  return { ...p, notes: [] };
}

export default function ProfilePage() {
  const { vocab, profile, profileLost, setProfile, label } = useApp();
  const navigate = useNavigate();
  const [text, setText] = useState(profile?.raw_text ?? "");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState<"parse" | "save" | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [newCountry, setNewCountry] = useState("");
  const [newCode, setNewCode] = useState("");

  async function parse(e?: FormEvent) {
    e?.preventDefault();
    if (!text.trim()) return;
    setBusy("parse");
    setError(null);
    try {
      const d = await api.parseProfile(text.trim());
      setDraft({ ...d });
    } catch (err) {
      setError(err as Error);
    } finally {
      setBusy(null);
    }
  }

  async function confirm() {
    if (!draft) return;
    setBusy("save");
    setError(null);
    const fields = {
      role: draft.role,
      home_market: draft.home_market,
      counterpart_countries: draft.counterpart_countries,
      hs_codes: draft.hs_codes,
      // Sectors are re-derived from the codes, unless there are no codes to derive from.
      sectors: draft.hs_codes.length ? [] : draft.sectors,
      raw_text: draft.raw_text,
      confirmed: true,
    };
    try {
      const saved = profile
        ? await api.updateProfile(profile.profile_id, fields)
        : await api.createProfile({ ...fields, parse_method: draft.parse_method });
      setProfile(saved);
      navigate("/brief");
    } catch (err) {
      setError(err as Error);
    } finally {
      setBusy(null);
    }
  }

  const update = (patch: Partial<Draft>) => setDraft((d) => (d ? { ...d, ...patch } : d));

  function addCountry(e: FormEvent) {
    e.preventDefault();
    const c = newCountry.trim().toUpperCase();
    if (!draft || !/^[A-Z]{2}$/.test(c)) return;
    if (c !== draft.home_market && !draft.counterpart_countries.includes(c)) {
      update({ counterpart_countries: [...draft.counterpart_countries, c] });
    }
    setNewCountry("");
  }

  function addCode(e: FormEvent) {
    e.preventDefault();
    const c = newCode.trim().replace(/\./g, "");
    if (!draft || !/^\d{2}(\d{2})?$/.test(c) || !vocab?.hs_chapters[c.slice(0, 2)]) return;
    if (!draft.hs_codes.some((h) => h.code === c)) {
      const code: HSCodeLabel = { code: c, label: "", sector: null };
      update({ hs_codes: [...draft.hs_codes, code] });
    }
    setNewCode("");
  }

  const codeLabel = (h: HSCodeLabel) =>
    h.label || (vocab?.hs_chapters[h.code.slice(0, 2)] ?? "") + (h.code.length === 4 ? " (heading)" : "");

  // A saved profile, not being edited
  if (profile && !draft) {
    return (
      <div className="page">
        <header className="page-head">
          <h1>Your profile</h1>
          <p className="muted">Briefs and alerts use this profile until you change it.</p>
        </header>
        <div className="card profile-summary">
          <dl className="kv">
            <dt>Role</dt>
            <dd>{label("role", profile.role)}</dd>
            <dt>Home market</dt>
            <dd>{label("country", profile.home_market)}</dd>
            <dt>Buy from or sell to</dt>
            <dd>{profile.counterpart_countries.map((c) => label("country", c)).join(", ") || "—"}</dd>
            <dt>Products</dt>
            <dd className="chips">
              {profile.hs_codes.map((h) => (
                <Chip key={h.code} kind="code">
                  {h.code} {h.label}
                </Chip>
              ))}
              {profile.hs_codes.length === 0 && "—"}
            </dd>
            <dt>Sectors</dt>
            <dd>{profile.sectors.map((s) => label("sector", s)).join(", ") || "—"}</dd>
          </dl>
          {profile.raw_text && <p className="quote">“{profile.raw_text}”</p>}
          <div className="row">
            <button className="btn primary" onClick={() => setDraft(fromProfile(profile))}>
              Edit profile
            </button>
            <button
              className="btn ghost"
              onClick={() => {
                setProfile(null);
                setText("");
              }}
            >
              Start over
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="page">
      <header className="page-head">
        <h1>{profile ? "Edit your profile" : "Set up your profile"}</h1>
        <p className="muted">
          Describe your business in a sentence or two. We turn it into countries and product codes you can check
          before anything is personalised.
        </p>
      </header>
      {profileLost && (
        <div className="banner" role="note">
          Your saved profile is gone because the API restarted. Profiles live in its memory in this skeleton.
        </div>
      )}

      {!draft && (
        <form className="card stack" onSubmit={parse}>
          <label className="field" htmlFor="describe">
            <span>Describe your business</span>
            <textarea
              id="describe"
              rows={4}
              maxLength={2000}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="What you buy or sell, from which countries, and where you are based."
            />
          </label>
          <div className="row small">
            <span className="muted">Try an example:</span>
            {EXAMPLES.map((ex) => (
              <button type="button" key={ex} className="chip example" onClick={() => setText(ex)}>
                {ex.length > 48 ? ex.slice(0, 46) + "…" : ex}
              </button>
            ))}
          </div>
          <div className="row">
            <button className="btn primary" type="submit" disabled={!text.trim() || busy !== null}>
              {busy === "parse" ? "Reading…" : "Read my description"}
            </button>
          </div>
        </form>
      )}

      {draft && (
        <div className="card stack">
          <div className="split">
            <h2 className="h3">What we understood</h2>
            {draft.parse_method && <span className="small muted">{METHOD_TEXT[draft.parse_method]}</span>}
          </div>
          {draft.raw_text && <p className="quote">“{draft.raw_text}”</p>}
          {draft.notes.length > 0 && (
            <ul className="notes small">
              {draft.notes.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          )}
          <div className="form-grid">
            <label className="field" htmlFor="role">
              <span>Role</span>
              <select id="role" value={draft.role} onChange={(e) => update({ role: e.target.value as Role })}>
                {(vocab?.roles ?? ["importer", "exporter", "both"]).map((r) => (
                  <option key={r} value={r}>
                    {label("role", r)}
                  </option>
                ))}
              </select>
            </label>
            <label className="field" htmlFor="home">
              <span>Home market</span>
              <select
                id="home"
                value={draft.home_market}
                onChange={(e) =>
                  update({
                    home_market: e.target.value,
                    counterpart_countries: draft.counterpart_countries.filter((c) => c !== e.target.value),
                  })
                }
              >
                {(vocab?.markets ?? ["US", "EU", "GB", "JP", "AU"]).map((m) => (
                  <option key={m} value={m}>
                    {label("country", m)}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="field">
            <span>{draft.role === "exporter" ? "Countries you sell to" : "Countries you buy from or sell to"}</span>
            <div className="chips">
              {draft.counterpart_countries.map((c) => (
                <button
                  key={c}
                  type="button"
                  className="chip removable"
                  aria-label={`Remove ${label("country", c)}`}
                  onClick={() => update({ counterpart_countries: draft.counterpart_countries.filter((x) => x !== c) })}
                >
                  {c} {label("country", c) !== c ? label("country", c) : ""} <span aria-hidden="true">×</span>
                </button>
              ))}
              <form className="inline-add" onSubmit={addCountry}>
                <input
                  id="add-country"
                  aria-label="Add a country code"
                  list="country-codes"
                  placeholder="Add code, e.g. VN"
                  value={newCountry}
                  maxLength={2}
                  onChange={(e) => setNewCountry(e.target.value)}
                />
                <datalist id="country-codes">
                  {Object.entries(vocab?.labels.country ?? {})
                    .filter(([c]) => c.length === 2)
                    .map(([c, n]) => (
                      <option key={c} value={c}>
                        {n}
                      </option>
                    ))}
                </datalist>
                <button className="btn small" type="submit">
                  Add
                </button>
              </form>
            </div>
          </div>

          <div className="field">
            <span>Products (HS-4 codes)</span>
            <div className="chips">
              {draft.hs_codes.map((h) => (
                <button
                  key={h.code}
                  type="button"
                  className="chip code removable"
                  aria-label={`Remove HS ${h.code}`}
                  onClick={() => update({ hs_codes: draft.hs_codes.filter((x) => x.code !== h.code) })}
                >
                  {h.code} {codeLabel(h)} <span aria-hidden="true">×</span>
                </button>
              ))}
              <form className="inline-add" onSubmit={addCode}>
                <input
                  id="add-code"
                  aria-label="Add an HS code"
                  inputMode="numeric"
                  placeholder="Add code, e.g. 9403"
                  value={newCode}
                  maxLength={5}
                  onChange={(e) => setNewCode(e.target.value)}
                />
                <button className="btn small" type="submit">
                  Add
                </button>
              </form>
            </div>
            {draft.sectors.length > 0 && (
              <span className="small muted">
                Sectors, used when an event names no codes: {draft.sectors.map((s) => label("sector", s)).join(", ")}
              </span>
            )}
          </div>

          <div className="split">
            <span className="small muted">Briefs and alerts use this profile until you change it.</span>
            <div className="row">
              <button className="btn ghost" type="button" onClick={() => setDraft(null)}>
                {profile ? "Cancel" : "Back"}
              </button>
              <button className="btn primary" type="button" onClick={confirm} disabled={busy !== null}>
                {busy === "save" ? "Saving…" : "Confirm profile"}
              </button>
            </div>
          </div>
        </div>
      )}
      {error && <ErrorBox error={error} />}
    </div>
  );
}
