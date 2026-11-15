import { useEffect, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import { api } from "../api";
import type { Explain, ExplainCall } from "../types";

const EXAMPLES = [
  "We import steel pipes and aluminium extrusions from China and Vietnam into the US.",
  "we export soybeans from brazil to china",
  "Small German company, we buy solar panels and lithium batteries from China",
];

/** One query, taken apart: what we read from the words, how the relevance model sees the user, the shortlist and
 * why, every call to the fine-tuned model with its exact input and answer, and what the user is finally shown. */
export function HowPage() {
  const [params] = useSearchParams();
  const [text, setText] = useState(params.get("q") || EXAMPLES[0]);
  const [data, setData] = useState<Explain | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (q = text) => {
    setBusy(true);
    setError(null);
    try {
      setData(await api.explain(q));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    if (params.get("q")) run(params.get("q")!);   // a shared link runs its query
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <>
      <section className="stack" style={{ gap: 12, paddingTop: 16 }}>
        <div className="eyebrow">How it works</div>
        <h1 className="h1">From your words to the news that matters to you</h1>
        <p className="lede">Type how you would describe your business. Each step below shows what the system read and decided.</p>
        <textarea aria-label="Your business, in your words" value={text} onChange={(e) => setText(e.target.value)} rows={3}
          className="how-input" />
        <div className="chips">
          <button type="button" className="btn-ink" disabled={busy || !text.trim()} onClick={() => run()}>
            {busy ? "Working… (about 6 s)" : "Take it apart"}
          </button>
          {EXAMPLES.map((q) => (
            <button key={q} type="button" className="chip btn" onClick={() => { setText(q); run(q); }}>{q.length > 42 ? `${q.slice(0, 42)}…` : q}</button>
          ))}
        </div>
        {error && <p className="how-error">{error}</p>}
      </section>
      {data && <Steps d={data} />}
    </>
  );
}

function Step({ n, title, sub, children }: { n: number; title: string; sub: string; children: ReactNode }) {
  return (
    <section className="how-step">
      <div className="how-num" aria-hidden>{n}</div>
      <div className="stack" style={{ gap: 12, minWidth: 0 }}>
        <div>
          <h2 className="h2">{title}</h2>
          <p className="muted" style={{ margin: "4px 0 0" }}>{sub}</p>
        </div>
        {children}
      </div>
    </section>
  );
}

function Steps({ d }: { d: Explain }) {
  const p = d.parsed;
  const t = d.trace;
  const answered = t.calls.filter((c) => c.answer);
  const kept = answered.filter((c) => c.answer!.relevance !== "none");
  const maxCount = Math.max(...Object.values(t.score_counts), 1);
  return (
    <>
      <Step n={1} title="What we read from your words"
        sub={p.method === "gemini" ? "Gemini (gemini-3.5-flash-lite) reads the text; every item keeps the words it came from, and HS codes are checked against real headings." : "Rule-based reading (Gemini not configured)."}>
        <p className="how-quote"><Highlight text={d.query} goods={p.products.map((x) => x.from).filter(Boolean) as string[]}
          countries={p.origins.map((o) => o.from).filter(Boolean) as string[]} /></p>
        <div className="how-legend"><span className="how-mark goods">goods</span><span className="how-mark country">country</span></div>
        <dl className="how-grid">
          <dt>Role</dt><dd>{p.role}</dd>
          <dt>Goods go into</dt><dd>{p.home}</dd>
          <dt>Goods come from</dt><dd>{p.origins.map((o) => `${o.name} (${o.code})`).join(", ") || "not stated"}</dd>
          <dt>Goods</dt>
          <dd>
            <ul className="how-list">
              {p.products.map((x) => (
                <li key={x.label}><b>{x.label}</b> · HS {x.hs.slice(0, 4).join(", ")}{x.hs.length > 4 ? "…" : ""}
                  <span className="muted"> · {x.from ? `from “${x.from}”` : `added by ${x.source}`}</span></li>
              ))}
            </ul>
          </dd>
        </dl>
        {p.notes.length > 0 && <p className="muted s15" style={{ margin: 0 }}>{p.notes.join(" ")}</p>}
      </Step>

      <Step n={2} title="How the fine-tuned model sees you"
        sub="The profile is written out in the exact format the model was trained on. Goods keep their first HS heading.">
        {d.translation_note && <p className="how-note">{d.translation_note}</p>}
        <pre className="how-pre">{d.user_card}</pre>
        <details>
          <summary className="semibold">The model’s whole instruction (3 lines: the long guideline was trained in)</summary>
          <pre className="how-pre">{t.system}</pre>
        </details>
      </Step>

      <Step n={3} title={`Shortlist: ${t.shortlisted} of ${t.stories.toLocaleString()} recent stories`}
        sub={`Stories layer 3 kept from GDELT on ${t.days.map((x) => `${x.slice(6)}/${x.slice(4, 6)}`).join(" and ")}. A cheap overlap score, no model call: 2 for a shared HS heading, 1 for a measure on all goods, +1 per shared country (max 2). Score 2 or more passes; the best ${t.shortlist_size} go on.`}>
        <div className="how-bars" role="img" aria-label="Stories by overlap score">
          {Object.entries(t.score_counts).map(([s, n]) => (
            <div key={s} className="how-bar-row" title={`score ${s}: ${n} stories`}>
              <span>score {s}</span>
              <div className="how-track"><div className={`how-bar ${Number(s) >= 2 ? "pass" : ""}`} style={{ width: `${(n / maxCount) * 100}%` }} /></div>
              <span className="how-v">{n}</span>
            </div>
          ))}
        </div>
        <p className="muted s15" style={{ margin: 0 }}>{t.passing} stories pass; the {t.shortlisted} with the highest score (newest first among ties) are sent to the model.</p>
      </Step>

      <Step n={4} title={`The fine-tuned model judges each one: ${kept.length} of ${t.calls.length} matter`}
        sub={t.model ? `Tuned gemini-3.1-flash-lite on Vertex AI (${t.model.split("/").pop()}), ${answered.length} answers. Open a row to see the exact input and the JSON answer.` : "No endpoint configured: the shortlist would be shown as it is."}>
        <ul className="how-calls">
          {t.calls.map((c) => <Call key={c.story.id} c={c} />)}
        </ul>
      </Step>

      <Step n={5} title="What you are shown"
        sub="None is dropped; direct before indirect, urgent first; several reports of one story are folded together.">
        {d.result.items.length ? (
          <ul className="how-list">
            {d.result.items.map((s) => (
              <li key={s.id} style={{ marginBottom: 10 }}>
                <span className={`chip ${s.relevance === "direct" ? "flag" : "outline"}`}>{s.relevance}</span>
                {s.urgency === "high" && <span className="chip ink">high urgency</span>} <b>{s.title}</b>
                <div>{s.why}</div>
                {s.similar.length > 0 && <div className="muted s15">+ {s.similar.length} similar {s.similar.length === 1 ? "report" : "reports"}</div>}
              </li>
            ))}
          </ul>
        ) : <p className="muted" style={{ margin: 0 }}>Nothing in these days touches you.</p>}
      </Step>
    </>
  );
}

function Call({ c }: { c: ExplainCall }) {
  const a = c.answer;
  const w = c.why_shortlisted;
  const reasons = [w.hs.length ? `HS ${w.hs.join(", ")}` : "", w.all_goods ? "all goods" : "", w.countries.length ? w.countries.join(", ") : ""].filter(Boolean);
  return (
    <li>
      <details className="how-call">
        <summary>
          <span className={`how-verdict ${a?.relevance ?? "fail"}`}>{a ? a.relevance : "failed"}</span>
          <span className="how-title">{c.story.title}</span>
          <span className="muted s15">score {w.score} · {reasons.join(" · ")} · {c.ms < 5 ? "cached" : `${c.ms} ms`}</span>
        </summary>
        <div className="how-io">
          <div><div className="semibold s15">Input</div><pre className="how-pre">{c.input}</pre></div>
          <div><div className="semibold s15">Answer</div><pre className="how-pre">{a ? JSON.stringify(a, null, 2) : "no answer"}</pre></div>
        </div>
      </details>
    </li>
  );
}

/** The query with the words each item was read from marked. */
function Highlight({ text, goods, countries }: { text: string; goods: string[]; countries: string[] }) {
  const marks: { a: number; b: number; kind: string }[] = [];
  const low = text.toLowerCase();
  for (const [list, kind] of [[goods, "goods"], [countries, "country"]] as const) {
    for (const ph of list) {
      const a = low.indexOf(ph.toLowerCase());
      if (a >= 0 && !marks.some((m) => a < m.b && a + ph.length > m.a)) marks.push({ a, b: a + ph.length, kind });
    }
  }
  marks.sort((x, y) => x.a - y.a);
  const out: ReactNode[] = [];
  let i = 0;
  for (const m of marks) {
    out.push(text.slice(i, m.a));
    out.push(<mark key={m.a} className={`how-mark ${m.kind}`}>{text.slice(m.a, m.b)}</mark>);
    i = m.b;
  }
  out.push(text.slice(i));
  return <>{out}</>;
}
