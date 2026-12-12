import { useEffect, useState } from "react";

import { api } from "../api";
import { ago, fmtRange, span, utcTime } from "../format";
import type { Live, LiveBatch, LiveLine, LiveOfficial, Profile } from "../types";

const POLL_MS = 60_000;
const MINE = 5;      // storylines shown per batch, at most: on the user's lanes, and the others
const OTHERS = 3;

/** The feed's state, asked again every minute. `live` is null until the first answer and stays as it was when a poll
 *  fails; `settled` turns true once the first request has answered or failed. */
export function useLive(profile: Profile | null): { live: Live | null; now: number; settled: boolean } {
  const [live, setLive] = useState<Live | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [settled, setSettled] = useState(false);
  const key = JSON.stringify(profile);
  useEffect(() => {
    let on = true;
    const done = () => { if (on) { setNow(Date.now()); setSettled(true); } };
    const load = () => api.live(profile).then((d) => { if (on) setLive(d); done(); }, done);
    load();
    const id = setInterval(load, POLL_MS);
    return () => { on = false; clearInterval(id); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return { live, now, settled };
}

const iso = (d: string) => `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}`;

function lane(l: NonNullable<LiveLine["for_you"]>["lane"]): string {
  const route = [l.origin, l.dest].filter(Boolean).join(" → ");
  return route ? `${l.good}, ${route}` : l.good;
}

function Line({ x }: { x: LiveLine }) {
  const first = x.new[0];
  const moved = !x.started && x.stage !== x.stage_before && x.stage;
  return (
    <li className="live-line">
      <div className="chips">
        {x.for_you && <span className="chip flag">On your lane: {lane(x.for_you.lane)}</span>}
        {moved && <span className="chip ink">{x.stage_before ?? "no stage"} → {x.stage}</span>}
        <span className="chip inset">{x.started ? "New update" : `+${x.new.length} report${x.new.length === 1 ? "" : "s"}, now ${x.reports}`}</span>
      </div>
      <a href={first.url} target="_blank" rel="noreferrer">{first.title}</a>
      <span className="muted s15"> · {first.source}{x.new.length > 1 ? ` and ${x.new.length - 1} more` : ""}</span>
    </li>
  );
}

const STAGE: Record<string, string> = { proposal: "proposed", passed: "decided", in_force: "in force" };
const OFFICIAL_SHOWN = 3;

/** A document, or the start of duties, that the official record gained: which measure, how its stage moved, and the
 *  updates in the feed that are about it (the page's word for a storyline). */
function Official({ x }: { x: LiveOfficial }) {
  const moved = x.stage && x.stage !== x.stage_before;
  const top = x.storylines[0];
  return (
    <li className="live-line">
      <div className="chips">
        {x.for_you > 0 && top?.for_you && <span className="chip flag">On your lane: {lane(top.for_you.lane)}</span>}
        <span className="chip ink">Official record</span>
        {moved && <span className="chip inset">{x.stage_before ? STAGE[x.stage_before] : "new"} → {x.ended ? "ended" : STAGE[x.stage ?? ""]}</span>}
      </div>
      {x.url ? <a href={x.url} target="_blank" rel="noreferrer">{x.title}</a> : <span>{x.title}</span>}
      <span className="muted s15"> · {x.kind === "in_force" ? "duties start" : x.source_label} · {x.instrument_label}
        {x.storylines.length > 0 && ` · ${x.storylines.length} update${x.storylines.length === 1 ? "" : "s"} in the news about it`}</span>
    </li>
  );
}

function Batch({ b }: { b: LiveBatch }) {
  const c = b.in_batch;
  const mine = b.storylines.filter((x) => x.for_you);
  const rest = b.storylines.filter((x) => !x.for_you);
  const more = Math.max(0, mine.length - MINE) + Math.max(0, rest.length - OTHERS);
  const off = [...(b.official ?? [])].sort((x, y) => y.for_you - x.for_you || y.storylines.length - x.storylines.length);
  return (
    <li className="live-batch">
      <p className="s15" style={{ margin: 0 }}>
        <b>{utcTime(b.batch)}</b>
        <span className="muted"> · {c.collected.toLocaleString()} articles read, {c.stories} kept
          {b.for_you > 0 && `, ${b.for_you} on your lanes`}{b.stage_changes > 0 && `, ${b.stage_changes} changed stage`}
          {b.updated_stories > 0 && `, ${b.updated_stories} re-read from the full article`}
          {off.length > 0 && `, ${off.length} new in the official record`}</span>
      </p>
      {(b.storylines.length > 0 || off.length > 0) && (
        <ul className="live-lines">
          {off.slice(0, OFFICIAL_SHOWN).map((x) => <Official key={x.measure_id + x.at + x.title} x={x} />)}
          {off.length > OFFICIAL_SHOWN && <li className="muted s15">and {off.length - OFFICIAL_SHOWN} more official {off.length - OFFICIAL_SHOWN === 1 ? "document" : "documents"}</li>}
          {mine.slice(0, MINE).map((x) => <Line key={x.storyline + x.new[0].id} x={x} />)}
          {rest.slice(0, OTHERS).map((x) => <Line key={x.storyline + x.new[0].id} x={x} />)}
          {more > 0 && <li className="muted s15">and {more} more update{more === 1 ? "" : "s"}</li>}
        </ul>
      )}
    </li>
  );
}

/** One line on how fresh the news is, and under it, when asked for, what each 15-minute batch changed and how much
 *  was read. */
export function LiveStrip({ live, now }: { live: Live | null; now: number }) {
  if (!live) return null;
  if (live.source === "seed" || !live.latest) {
    return (
      <details className="live-strip muted s15" role="status" aria-label="News feed">
        <summary>
          <span className="live-dot off" aria-hidden="true" /> Not live: a saved sample of reports from {live.days.length ? fmtRange(iso(live.days[0]), iso(live.days[live.days.length - 1])) : "an earlier run"}.
        </summary>
        <p style={{ margin: "6px 0 0" }}>
          “Latest” and “latest 24 hours” on this page are counted to the end of the sample. Your next order is counted
          from today. When the feed is live, new reports are read every 15 minutes.
        </p>
      </details>
    );
  }
  const l = live.latest;
  const age = Math.max(0, Math.round((now - Date.parse(l.batch)) / 1000));
  const late = age > 45 * 60;     // three batches behind: GDELT, the collector or a layer is stuck
  const mine = live.batches.reduce((n, b) => n + b.for_you, 0);
  return (
    <div className="live-strip" role="status" aria-label="News feed">
      <p className="s15" style={{ margin: 0 }}>
        <span className={`live-dot ${late ? "late" : ""}`} aria-hidden="true" />
        <b>{late ? "Behind" : "Live"}</b> · newest batch {utcTime(l.batch)}, {ago(age)}
      </p>
      <details>
        <summary className="s15 semibold">
          What changed in the last {live.batches.length} batches{mine > 0 ? `: ${mine} update${mine === 1 ? "" : "s"} on your lanes` : ""}
        </summary>
        <p className="small muted" style={{ margin: "8px 0 0" }}>
          The newest batch: {l.in_batch.collected.toLocaleString()} articles read, {l.in_batch.stories} kept · on the page {span(l.delay_seconds)} after the batch
        </p>
        <ul className="live-batches">{live.batches.map((b) => <Batch key={b.batch} b={b} />)}</ul>
      </details>
    </div>
  );
}
