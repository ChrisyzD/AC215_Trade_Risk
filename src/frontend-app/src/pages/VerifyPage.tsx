import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";

import { api } from "../api";
import { Info } from "../components/Info";
import { Loading, Problem } from "../components/Shell";
import { Answer, Trail } from "../components/Verify";
import { stamp } from "../format";
import { useAsync } from "../state";
import type { VerifyRun } from "../types";

/** How often a run on its way is read again. */
export const POLL_MS = 1500;
type Mode = "link" | "text";
type Ask = { url?: string; text?: string; title?: string; report_id?: string; force?: boolean };

/** Check a report against the official record (docs/official-verification/PLAN_VERIFY.md): the reader gives a link
 *  or the report's text; a run is started, read again while it works (its steps are shown as they happen), and its
 *  answer stays at its own address (`?run=`), so it can be opened again. `?report=` starts a check of a report of
 *  our feed. */
export function VerifyPage() {
  const [params, setParams] = useSearchParams();
  const runId = params.get("run");
  const reportId = params.get("report");
  const status = useAsync(() => api.verifyStatus(), []);
  const [mode, setMode] = useState<Mode>("link");
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [title, setTitle] = useState("");
  const [run, setRun] = useState<VerifyRun | null>(null);
  const [reused, setReused] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const asked = useRef<string | null>(null);

  const start = useCallback(async (q: Ask) => {
    setBusy(true);
    setError(null);
    try {
      const got = await api.verifyStart(q);
      setRun(got.run);
      setReused(got.reused);
      setParams({ run: got.run.id });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, [setParams]);

  // a report of our feed, asked for by its id: started once
  useEffect(() => {
    if (!reportId || runId || asked.current === reportId) return;
    asked.current = reportId;
    void start({ report_id: reportId });
  }, [reportId, runId, start]);

  // the run named in the address: read until it is done
  useEffect(() => {
    if (!runId) {
      setRun(null);
      return;
    }
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const read = async () => {
      try {
        const r = await api.verifyRun(runId);
        if (!live) return;
        setRun(r);
        if (r.status === "queued" || r.status === "running") timer = setTimeout(read, POLL_MS);
      } catch (e) {
        if (live) setError((e as Error).message);
      }
    };
    void read();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [runId]);

  const st = status.data;
  const closed = st != null && (!st.available || !st.open);
  const left = st ? st.today.limit_runs - st.today.runs : null;
  const working = run != null && (run.status === "queued" || run.status === "running");
  const min = st?.text_min ?? 80;
  const max = st?.text_max ?? 20000;
  const ready = mode === "link" ? /^https?:\/\/\S+\.\S+/i.test(url.trim()) : text.trim().length >= min && text.trim().length <= max;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!ready || busy) return;
    void start(mode === "link" ? { url: url.trim() } : { text: text.trim(), title: title.trim() || undefined });
  };
  const again = () => {
    if (!run) return;
    const i = run.input;
    // a pasted text comes back cut short, so it is checked again only from the box it was pasted into
    if (i.kind === "text") void start({ text: text.trim(), title: title.trim() || undefined, force: true });
    else void start(i.kind === "report" ? { report_id: i.report_id, force: true } : { url: i.url, force: true });
  };
  const paste = () => {
    setMode("text");
    setParams({});
    setError(null);
  };
  const fresh = () => {
    setParams({});
    setError(null);
    setReused(false);
  };

  return (
    <>
      <section className="stack" style={{ gap: 16, paddingTop: 16 }}>
        <h1 className="h1">Is there an official document behind this report?</h1>
        <p className="lede">
          Give a news report about a US trade measure. We look for the measure in the official record and set what the
          report says beside what the documents say.
          <Info label="How a check works">
            <span className="ip">A model reads the report and searches the official record: US measures from 2025 on, from the Federal Register, the White House, USTR, CBP and the USITC.</span>
            <span className="ip">A measure's stage, dates and documents in the answer are the record's own; the model only finds the measure and quotes the report.</span>
          </Info>
        </p>
      </section>

      {!runId && (
        <form className="form vf-form" onSubmit={submit} aria-label="Check a report">
          <div className="row" style={{ gap: 8 }} role="group" aria-label="What you have">
            <button type="button" className="seg-btn" aria-pressed={mode === "link"} onClick={() => setMode("link")}>A link</button>
            <button type="button" className="seg-btn" aria-pressed={mode === "text"} onClick={() => setMode("text")}>The text</button>
          </div>
          {mode === "link" ? (
            <div className="field">
              <label htmlFor="vf-url">Link to the report</label>
              <input id="vf-url" className="input" type="url" inputMode="url" autoComplete="off" placeholder="https://"
                value={url} onChange={(e) => setUrl(e.target.value)} />
              <span className="small muted">
                If the site refuses us, paste the text instead.
                <Info label="How the page is fetched">Once, by a client that names itself and keeps to the site's robots.txt.</Info>
              </span>
            </div>
          ) : (
            <>
              <div className="field">
                <label htmlFor="vf-title">Headline <span className="muted" style={{ fontWeight: 400 }}>(optional)</span></label>
                <input id="vf-title" className="input" type="text" autoComplete="off" maxLength={300} value={title} onChange={(e) => setTitle(e.target.value)} />
              </div>
              <div className="field">
                <label htmlFor="vf-text">The report's text</label>
                <textarea id="vf-text" className="input" rows={9} value={text} onChange={(e) => setText(e.target.value)} />
                <span className="small muted">
                  {text.trim().length > max ? `${text.trim().length.toLocaleString()} characters: more than the ${max.toLocaleString()} a check reads. Paste the article only.`
                    : `At least ${min} characters. The text is sent to the model, not stored: the answer is.`}
                </span>
              </div>
            </>
          )}
          <div className="row" style={{ gap: 12, alignItems: "center" }}>
            <button type="submit" className="btn-ink" disabled={!ready || busy || closed} aria-busy={busy}>
              {busy ? "Starting" : "Check the report"}
            </button>
            {st && (
              <span className="small muted">
                {!st.available ? "The checker is not set up on this server: it needs the official record and access to the model."
                  : !st.open ? "Today's checks are used up. Try again after midnight UTC."
                  : `Takes 5 to 30 seconds.${left != null ? ` ${left} ${left === 1 ? "check" : "checks"} left today.` : ""}`}
              </span>
            )}
          </div>
        </form>
      )}

      {error && <Problem message={error} />}

      {runId && !run && !error && <Loading label="Loading the check" />}

      {run && working && (
        <section className="card vf-working" aria-label="Checking the report" aria-busy="true">
          <h2 className="h3">Checking the report</h2>
          <Trail steps={run.steps} live />
          <p className="small muted" style={{ margin: 0 }}>The answer stays at this address, so you can come back to it.</p>
        </section>
      )}

      {run && run.status === "failed" && (
        <section className="card vf-failed" aria-label="The check failed">
          <h2 className="h3">The check did not run.</h2>
          <p style={{ margin: 0 }}>{run.error?.message ?? "It failed. Try again."}</p>
          {run.steps.length > 0 && <Trail steps={run.steps} />}
          <div className="row" style={{ gap: 8 }}>
            {run.input.kind === "link" && <button type="button" className="btn-ink" onClick={paste}>Paste the text instead</button>}
            <button type="button" className="btn-outline" onClick={fresh}>Check another report</button>
          </div>
        </section>
      )}

      {run && run.status === "done" && run.result && (
        <>
          <Answer r={run.result} />
          <div className="row vf-after" style={{ gap: 8, alignItems: "center" }}>
            <button type="button" className="btn-ink" onClick={fresh}>Check another report</button>
            {(run.input.kind !== "text" || text.trim()) && (
              <button type="button" className="btn-outline" onClick={again} disabled={busy || closed}>Check this one again</button>
            )}
            <span className="small muted">
              {reused ? `A stored answer, from ${stamp(run.finished_at ?? run.created_at)}.` : `Checked ${stamp(run.finished_at ?? run.created_at)}.`}
              {reused && <Info label="Why a stored answer">The same report asked again within {st?.reuse_hours ?? 6} hours is not checked twice. “Check this one again” runs it afresh.</Info>}
            </span>
          </div>
        </>
      )}
    </>
  );
}
