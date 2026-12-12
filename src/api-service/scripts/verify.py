"""Check one report against the official record, from the command line: the verify agent of
docs/official-verification/PLAN_VERIFY.md, as the page runs it (v2/verify_runs.py), printed as text.

    uv run python scripts/verify.py https://example.com/a-report
    uv run python scripts/verify.py --text report.txt [--title "The headline"]     # "-" reads the text from stdin
    uv run python scripts/verify.py --again https://example.com/a-report           # not the stored answer
    uv run python scripts/verify.py --json https://example.com/a-report            # the run as the API gives it

Needs the official record (API_OFFICIAL_DIR) and Gemini on Vertex AI (GOOGLE_CLOUD_PROJECT and gcloud's
application-default credentials). A run is stored under API_VERIFY_DIR and is one line of its ledger, under the same
daily cap as the page. A report of our own feed is not looked up here: a link is always fetched.
"""

from __future__ import annotations

import argparse
import json
import sys

from trade_risk_api import config
from trade_risk_api.v2 import verify_runs

RESULT = {"agrees": "agrees", "differs": "DIFFERS", "record_silent": "not in the record",
          "report_ahead": "the report is ahead of the record", "record_ahead": "the record is further along"}
STAGE = {"proposal": "Proposed or under investigation", "passed": "Decided", "in_force": "In force"}


def _day(s: str | None) -> str:
    return (s or "")[:10]


def standing(m: dict) -> str:
    if m["status"] == "ended":
        return f"Ended {_day(m['ended_at'])}".strip()
    if m["stage"] == "in_force":
        return f"In force since {_day(m['effective_at'])}" if m["effective_at"] else "In force"
    if m["stage"] == "passed":
        decided = f"Decided {_day(m['passed_at'])}".strip()
        return f"{decided}; starts {_day(m['effective_at'])}" if m["effective_at"] else f"{decided}; no start date yet"
    return STAGE["proposal"]


def text_of(run: dict) -> str:
    """A run as lines of text: the verdict, the report, each measure with the comparison, and how it was checked."""
    if run["status"] != "done":
        err = run.get("error") or {}
        return f"The check did not run: {err.get('message') or run['status']}"
    r = run["result"]
    rep = r["report"]
    out = [f"{r['verdict'].upper().replace('_', ' ')}: {r['headline']}"]
    out += [f"  {x}" for x in (r.get("explain"), r.get("outside")) if x]
    out += ["", f"The report   {rep['title'] or '(pasted text)'}"]
    where = ", ".join(x for x in (rep.get("source"), _day(rep.get("seen")), rep.get("url")) if x)
    if where:
        out.append(f"             {where}")
    if rep.get("claim"):
        out.append(f"  it says    {rep['claim']['what']}  (the model's reading)")
        if rep["claim"].get("quote"):
            out.append(f"             \"{rep['claim']['quote']}\"")
    for m in r["measures"]:
        on = "all trading partners" if m["all_partners"] else ", ".join(m["countries"]) or "countries not stated"
        out += ["", f"Measure      {m['title']}", f"             [{m['measure_id']}]",
                f"             {standing(m)} | {m.get('instrument_label') or m['instrument']} | {on}"]
        out.append(f"  tied by    \"{m['evidence']}\"" if m.get("evidence") else "  tied by    our rules, no quote checked")
        for c in m["checks"]:
            out.append(f"  {c['what']:<10} report: {c['report']} \"{c['quote']}\"")
            out.append(f"             record: {c['record']} -> {RESULT[c['result']]}")
        for n in r["notes"]:
            if n["measure_id"] == m["measure_id"]:
                out.append(f"  document   \"{n['quote']}\"")
                out.append(f"             {n.get('doc_title') or n['doc_id']} ({_day(n.get('doc_date'))})")
                out.append(f"             model's note: {n['says']}")
        for d in m["documents"][:4]:
            out.append(f"  {_day(d.get('date')):<10} {d.get('source_label')}: {d.get('title')}")
            if d.get("url"):
                out.append(f"             {d['url']}")
        if m.get("next_date"):
            out.append(f"  next date  {_day(m['next_date'])} {m.get('next_date_label') or ''}".rstrip())
    if r["verdict"] == "reported_only":
        out += ["", f"What would make it official: {r.get('first_document') or ''}"]
        h = r.get("history")
        if h:
            out.append(f"History: {h['k']} of {h['n']} reports like this got an official document within "
                       f"{h['window_days']} days (a count, not a chance for this one).")
    out += ["", "How this was checked"]
    out += [f"  {i}. {s['label']}{': ' + s['detail'] if s['detail'] else ''}{'' if s['ok'] else '  (failed)'}"
            for i, s in enumerate(r["trail"], 1)] or ["  No step: the answer follows from the reading we held."]
    if r.get("reason"):
        out.append(f"  reason ({r['verdict_by']}): {r['reason']}")
    out += [f"  left out, a check on it failed: {d}" for d in r.get("dropped") or []]
    u = (r.get("run") or {}).get("usage") or {}
    ran = r.get("run")
    out.append(f"  record as of {r['record']['as_of'][:16]} UTC, {r['record']['measures']} measures"
               + (f"; {ran['turns']} model calls, {ran['seconds']:.0f} s, ${u.get('usd', 0):.4f}, stop {ran['stop']}"
                  if ran else ""))
    out += ["", "Read by a model. Check the document before acting."]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check one report against the official record.")
    ap.add_argument("url", nargs="?", help="a link to the report")
    ap.add_argument("--text", help="a file with the report's text, or - for stdin")
    ap.add_argument("--title", help="the headline of a pasted text")
    ap.add_argument("--again", action="store_true", help="check again, though a recent answer is stored")
    ap.add_argument("--json", action="store_true", help="print the run as JSON")
    a = ap.parse_args(argv)
    if bool(a.url) == bool(a.text):
        ap.error("give a link, or --text")
    text = None
    if a.text:
        text = sys.stdin.read() if a.text == "-" else open(a.text, encoding="utf-8").read()
    runner = verify_runs.Runner(inline=True)
    try:
        run, reused = runner.start(url=a.url, text=text, title=a.title, force=a.again)
    except verify_runs.Refused as e:
        print(f"Refused ({e.code}): {e.message}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(verify_runs.public(run), ensure_ascii=False, indent=1))
    else:
        if reused:
            print(f"(a stored answer from {run.get('finished_at')}; --again checks afresh)\n")
        print(text_of(run))
        day = runner.ledger.day()
        print(f"\nToday: {day['runs']} of {config.VERIFY_DAY_RUNS} runs, ${day['usd']:.2f} of "
              f"${config.VERIFY_DAY_USD:g}. Stored as {run['id']} under {runner.root}.")
    return 0 if run["status"] == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
