import { useEffect, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import { api } from "../api";
import { Seal, StageLegend } from "../components/visual";
import { presets } from "../presets";
import { useApp } from "../state";
import type { Explain, ExplainCall, StoryMatch } from "../types";

/** One query, taken apart: what we read from the words, how the relevance model sees the user, the shortlist and
 * why, every call to the fine-tuned model with its exact input and answer, and what the user is finally shown. */
export function HowPage() {
  const [params] = useSearchParams();
  const { meta } = useApp();
  const all = presets(meta);
  const [text, setText] = useState(params.get("q") || all[0].text);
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
      <section className="stack" style={{ gap: 16, paddingTop: 8 }}>
        <h1 className="h1">How it works</h1>
        <p className="lede">We start from the official record of US measures on your goods, check the world's trade news against it, and show you what lands on your goods and lanes.</p>
        <ol className="how-flow" aria-label="From the documents and the news to your page">
          <li>
            <h2 className="h3">What we read</h2>
            <p>The official documents of US trade measures, every hour: the Federal Register, the White House, USTR, CBP's messages to importers and the USITC. And news from around the world as it is published, every 15 minutes, through GDELT: a public index that lists new online news articles in over 100 languages.</p>
          </li>
          <li>
            <h2 className="h3">What we keep</h2>
            <p>Reports on trade policy (tariffs, import and export limits, sanctions, trade agreements) and on disruptions to supply routes (ports, straits, strikes, attacks, disasters).</p>
          </li>
          <li>
            <h2 className="h3">How reports are grouped</h2>
            <p>Each item is one event: the reports that describe the same development, found by comparing what each report says happened (a text-embedding model). A report that covers several events is listed in each, and every report is counted once. Events at other stages of the same development (proposed, adopted, in force) are linked into a storyline, shown with a summary and a timeline when you open an item. Reports no event holds yet are under “Other relevant news”. For each line of your trade we read at least the three strongest events, then the strongest of the rest; the results page says how many were read and how many were set aside.</p>
          </li>
          <li>
            <h2 className="h3">What you see</h2>
            <p>First the official US measures on your goods, each with the news about it. Then reports of a US measure that no official document stands behind yet, closed until you open them. Then the rest of the news that lands on your goods and routes: a measure by or on a country you trade with, or a disruption at one end of your route or on a strait it passes. A model reads each match and writes why it matters to you.</p>
          </li>
        </ol>
      </section>

      <section className="card" aria-labelledby="how-statuses">
        <h2 className="h2" id="how-statuses">What the statuses mean</h2>
        <p className="muted" style={{ margin: 0, maxWidth: "72ch" }}>A government measure moves along four stages. The colour warms as it gets closer to being applied at the border.</p>
        <StageLegend />
        <ul className="how-scale">
          <li><span className="status soon"><Seal />Official: decided</span><span>A US measure in the official record: the stage its own documents give, whatever the reports say.</span></li>
          <li><span className="status act"><i aria-hidden />In force</span><span>Reports say it applies now.</span></li>
          <li><span className="status soon"><i aria-hidden />Adopted, not yet in force</span><span>Decided, with a later effective date.</span></li>
          <li><span className="status watch"><i aria-hidden />Proposed</span><span>Also <b>Rumoured</b> and <b>In talks</b>: not law.</span></li>
          <li><span className="status act"><i aria-hidden />Ongoing</span><span>A disruption under way. <b>Resolved</b>: it is over.</span></li>
          <li><span className="status done"><i aria-hidden />Agreement in force</span><span>A trade agreement that applies. <b>Agreed, not yet in force</b>: decided, the date ahead.</span></li>
          <li><span className="status info"><i aria-hidden />Reported suspended or lifted</span><span>Reports say a measure was paused or removed.</span></li>
        </ul>
        <p className="note">A stage counts once two different reports say it; one report, or one reprinted, is shown as “One report says: …”.</p>
      </section>

      <section className="card" aria-labelledby="how-groups">
        <h2 className="h2" id="how-groups">What the groups mean</h2>
        <p className="muted" style={{ margin: 0, maxWidth: "72ch" }}>Below your measures and the unconfirmed news, the other updates are sorted into six groups, the strongest first. Law comes before talk.</p>
        <ul className="how-groups">
          <li className="tier-group now"><i className="tier-mark" aria-hidden="true" /><b>In effect or under way</b><span>In force, or a disruption that is happening.</span></li>
          <li className="tier-group soon"><i className="tier-mark" aria-hidden="true" /><b>Adopted, not yet in force</b><span>Decided, with the date ahead.</span></li>
          <li className="tier-group early"><i className="tier-mark" aria-hidden="true" /><b>Proposed or in talks</b><span>Not law.</span></li>
          <li className="tier-group loose"><i className="tier-mark" aria-hidden="true" /><b>Possibly related</b><span>The reports name other goods in the same HS chapter or sector as yours, not your goods.</span></li>
          <li className="tier-group single"><i className="tier-mark" aria-hidden="true" /><b>Reported once, not confirmed</b><span>Only one report so far, whatever it claims.</span></li>
          <li className="tier-group over"><i className="tier-mark" aria-hidden="true" /><b>Resolved, lifted or unclear</b><span>For information; we state no effect on you.</span></li>
        </ul>
      </section>

      <section aria-label="What to keep in mind">
        <dl className="how-cards">
          <div className="how-card">
            <dt>How sources are weighed</dt>
            <dd>They are counted, not ranked: a blog and a wire each count as one report. Reports from news wires, the business press and the shipping and trade press (a fixed list of well-known titles, not a judgement on the others) are tagged “wire, business or trade press”, and each update says how many of its newest reports carry that tag. We have not measured an error rate for the statuses, nor for how the reports are grouped into events on this feed.</dd>
          </div>
          <div className="how-card">
            <dt>Which official measures are yours</dt>
            <dd>The first page starts from the official record of US measures (the Federal Register, the White House, USTR, CBP and the USITC), not from the news, so a measure is listed whether or not anyone has written about it. A measure is yours when it names one of your countries, or every trading partner, and your goods: an HS heading of yours is on its list, or on the list of a document it shares with other measures. For a Section 232 action, a safeguard and an antidumping or countervailing case, the product it names counts too; a title's words never do. Each row says which. Antidumping and countervailing cases on the same product are one row. A measure whose documents state no goods is listed on the country and the legal basis alone, and says so. Reports of a US measure with no official document are kept apart, under “Unconfirmed news”.</dd>
          </div>
          <div className="how-card">
            <dt>When an alert is raised</dt>
            <dd>By the official record, never by the news. A measure on your goods raises an alert when it gets its first official document, takes a new step (decided, in force, ended; for an antidumping or countervailing case also Commerce’s preliminary determination and the USITC’s final vote), gets or changes its start date, or CBP sends the trade a message about it. A postponement, a hearing notice or a correction raises none; the Alerts page counts them. Each alert links its document, and the reports that follow are listed under it. Alerts are shown on the page; nothing is emailed.</dd>
          </div>
          <div className="how-card">
            <dt>What may happen next</dt>
            <dd>
              A measure in the official record that is not yet in force gets one forecast: whether it is in force (on a news update, whether its duties
              are collected) by a date 8 weeks and one 12 weeks ahead. First comes the step it stands at, such as “Section 232 measure proposed, no start
              set”. Then, for each date, a sentence about past measures at that step: <b>“13 measures have stood at this step since 2025; in 33 of their
              559 weeks there, the measure was in force within 8 weeks.”</b> It counts weeks: each week a past measure spent at that step, in the official
              record since 2025, is one (559 here), and 33 are those after which the measure was in force within 8 weeks. The percentage beside it is
              that share, 6%: how often it happened before, not a model of this measure. Where fewer than 10 measures have stood at the step, no
              percentage is given and the sentence says so. An update that is only reported gets a count instead: how many past reports like it got an official document within 90 days.
            </dd>
          </div>
          <div className="how-card">
            <dt>“Read by a model”</dt>
            <dd>
              Our rules read each official document for a measure's rates, the countries it falls on and its dates. A model (Google Gemini) read each
              document too, once, and every value it found is checked to be in the document's words. Its rates are shown where our rules do not hold them, its
              countries and dates where our rules read none in that document. These values are shown apart from the
              record's own, marked “read by a model”, and each opens to the words it was read from and a link to the document. They are only shown: they
              never decide which measures are yours, raise an alert, set a measure's next date or enter a forecast. On 80 test documents, scored once:
              <b> all of the rates</b> it read were right (it found 97% of them), <b>96% of the countries</b> (it found all of them) and <b>89.7% of the
              dates</b> (it found 91%). Dates fell just short of the 90% we asked of a value before showing it; we show them anyway, so check a date in
              its document before you plan by it. A date is what its document said that day: a later notice may have moved it.
            </dd>
          </div>
          <div className="how-card">
            <dt>Where it can differ or miss</dt>
            <dd>Your sentence is read by a language model: typed another way, the goods and HS codes it reads can differ, and so can which policy items match. A strait or port on the route between your two countries is matched by rule and does not depend on wording. An item can be missed; “nothing found” covers only the reports and days stated on the page. When the banner says “Not live”, the page runs on a saved sample.</dd>
          </div>
          <div className="how-card">
            <dt>What it cannot tell you</dt>
            <dd>Whether your own goods fall under a measure's legal text, or whether goods already in transit are covered: the rates and dates shown come from the documents, but a later notice can change them, and our reading of a document or a report can be wrong. Confirm with your broker before you act.</dd>
          </div>
          <div className="how-card wide">
            <dt>Who runs it</dt>
            <dd>A university course project team, as a working demonstration. It is not a commercial service and not advice.</dd>
          </div>
        </dl>
      </section>
      <section className="stack" style={{ gap: 12 }}>
        <h2 className="h2">For engineers: one description, step by step</h2>
        <p className="muted" style={{ margin: 0, maxWidth: "72ch" }}>Not needed to use the product. Type a business and see what the system read from it, which reports it matched, and what the model answered for each report (a thread is shown when any of its reports is judged to matter).</p>
        <textarea aria-label="Your business, in your words" value={text} onChange={(e) => setText(e.target.value)} rows={3}
          className="how-input" />
        <div className="chips">
          <button type="button" className="btn-ink" disabled={busy || !text.trim()} onClick={() => run()}>
            {busy ? "Working… (about 6 s)" : "Take it apart"}
          </button>
          {all.map((p) => (
            <button key={p.label} type="button" className="chip btn" title={p.text} onClick={() => { setText(p.text); run(p.text); }}>{p.label}</button>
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

const CHANNEL: Record<string, string> = {
  landed_cost: "duty on what you buy", supply: "supplier country restricts exports", market_access: "a market you sell to",
  competitor: "duty on your rivals in a market", protection: "duty on imports that compete with you",
  own_government: "your own government", compliance: "sanctions", substitution: "duty on other origins of your goods",
  diversion: "your supplier hit elsewhere", market_supply: "export curbs on your goods elsewhere",
  same_goods: "a measure on your goods", route: "a chokepoint on your sea route", local_disruption: "a disruption at one end of your trade",
  commodity: "a disruption to your goods' supply",
};
const GOODS: Record<string, string> = { hs4: "same HS heading", words: "same product words", hs2: "same HS chapter", sector: "same sector", all_goods: "all goods" };

function laneText(l: StoryMatch["lane"]): string {
  if (l.side === "buy") return `buy ${l.good}${l.use === "input" ? " (input)" : ""} from ${l.origin ?? "abroad"} into ${l.dest}`;
  if (l.side === "sell") return `sell ${l.good} from ${l.origin} to ${l.dest ?? "markets not stated"}`;
  return `make and sell ${l.good} in ${l.dest} (competes with imports)`;
}

function Steps({ d }: { d: Explain }) {
  const p = d.parsed;
  const t = d.trace;
  const answered = t.calls.filter((c) => c.answer);
  const kept = answered.filter((c) => c.answer!.relevance !== "none");
  const maxCount = Math.max(...t.by_channel.map((x) => x.n), 1);
  const goodsSpans = [...p.buys, ...p.sells].map((x) => x.from_text).filter(Boolean) as string[];
  const horizon = p.horizon.date ? `next order ${p.horizon.date}` : p.horizon.lead_weeks ? `lead time ${p.horizon.lead_weeks} weeks` : "not stated: 8 weeks ahead";
  return (
    <>
      <Step n={1} title="What we read from your words"
        sub={p.method === "gemini" ? "Gemini reads the text from your side of the trade; every item keeps the words it came from, and HS codes are checked against real headings." : "Rule-based reading (Gemini not configured): it cannot tell inputs from resale."}>
        <p className="how-quote"><Highlight text={d.query} goods={goodsSpans} countries={Object.values(p.country_spans)} /></p>
        <div className="how-legend"><span className="how-mark goods">goods</span><span className="how-mark country">country</span></div>
        <dl className="how-grid">
          <dt>You are</dt><dd>{p.role}, based in {p.home}</dd>
          <dt>You buy</dt>
          <dd>{p.buys.length ? <ul className="how-list">{p.buys.map((x) => (
            <li key={x.label}><b>{x.label}</b> · HS {x.hs.join(", ")} · from {x.from.join(", ") || "not stated"} · <span className="muted">{x.use === "input" ? "input to what you make" : "for resale"}</span></li>
          ))}</ul> : "nothing stated"}</dd>
          <dt>You sell</dt>
          <dd>{p.sells.length ? <ul className="how-list">{p.sells.map((x) => (
            <li key={x.label}><b>{x.label}</b> · HS {x.hs.join(", ")} · to {x.to.join(", ") || "not stated"}</li>
          ))}</ul> : "nothing stated"}</dd>
          <dt>Horizon</dt><dd>{horizon}</dd>
        </dl>
        {p.notes.length > 0 && <p className="muted s15" style={{ margin: 0 }}>{p.notes.join(" ")}</p>}
      </Step>

      <Step n={2} title="Your trade as lanes"
        sub="Each good with where it comes from and goes to. A story matters when it touches a lane in a direction that changes something for you.">
        <ul className="how-list">{t.lanes.map((l, i) => <li key={i}>{laneText(l)}</li>)}</ul>
      </Step>

      <Step n={3} title={`${t.matched} of ${t.stories.toLocaleString()} recent stories touch your lanes: ${t.storylines} storylines`}
        sub={`Stories layer 3 kept from GDELT on ${t.days.map((x) => `${x.slice(6)}/${x.slice(4, 6)}`).join(" and ")}, grouped into ${t.all_storylines} storylines (reports of one development, its stages linked). No model call: the goods must match and the direction must hold (who acts, on whom, on which side of your trade). The ${t.shortlisted} strongest storylines go to the model, one report each: direct first, closest goods, newest.`}>
        <div className="how-bars" role="img" aria-label="Matched stories by how they touch you">
          {t.by_channel.map((x) => (
            <div key={`${x.relevance}-${x.channel}`} className="how-bar-row" title={`${x.n} stories`}>
              <span>{x.relevance} · {CHANNEL[x.channel] ?? x.channel}</span>
              <div className="how-track"><div className={`how-bar ${x.relevance === "direct" ? "pass" : ""}`} style={{ width: `${(x.n / maxCount) * 100}%` }} /></div>
              <span className="how-v">{x.n}</span>
            </div>
          ))}
        </div>
      </Step>

      <Step n={4} title="How the fine-tuned model sees you"
        sub="The profile in the exact format the model was trained on. Inputs and directions are not in that format yet; your own words carry them.">
        <pre className="how-pre">{d.user_card}</pre>
        <details>
          <summary className="semibold">The model’s whole instruction (3 lines: the long guideline was trained in)</summary>
          <pre className="how-pre">{t.system}</pre>
        </details>
      </Step>

      <Step n={5} title={`The fine-tuned model judges each one: ${kept.length} of ${t.calls.length} matter`}
        sub={t.model ? `Tuned gemini-3.1-flash-lite on Vertex AI (${t.model.split("/").pop()}), ${answered.length} answers. Open a row to see the exact input and the JSON answer.` : "No endpoint configured: the matched stories would be shown as they are."}>
        <ul className="how-calls">
          {t.calls.map((c) => <Call key={c.story.id} c={c} />)}
        </ul>
      </Step>

      <Step n={6} title="What you are shown"
        sub="None is dropped; direct before indirect, urgent first; one item per event.">
        {d.result.items.length ? (
          <ul className="how-list">
            {d.result.items.map((s) => (
              <li key={s.id} style={{ marginBottom: 10 }}>
                <span className={`chip ${s.relevance === "direct" ? "flag" : "outline"}`}>{s.relevance ?? s.match.relevance}</span>
                {s.urgency === "high" && <span className="chip ink">high urgency</span>} <b>{s.title}</b>
                <div>{s.why || s.match.reason}</div>
                {s.storyline.reports > 1 && <div className="muted s15">storyline: {s.storyline.reports} reports{s.storyline.events.some((e) => e.stage) ? `, ${s.storyline.events.map((e) => e.stage).filter(Boolean).join(" → ")}` : ""}</div>}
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
  const m = c.match;
  return (
    <li>
      <details className="how-call">
        <summary>
          <span className={`how-verdict ${a?.relevance ?? "fail"}`}>{a ? a.relevance : "failed"}</span>
          <span className="how-title">{c.story.title}</span>
          <span className="muted s15">{m.relevance} · {CHANNEL[m.channel] ?? m.channel}: {m.reason}{m.goods ? ` · ${GOODS[m.goods]}` : ""} · {c.ms < 5 ? "cached" : `${c.ms} ms`}</span>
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
