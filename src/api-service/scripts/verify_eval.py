"""The verify agent (v2/verify.py) measured on the links labels (tests/eval/links), beside the rule linker and the
LLM linker experiment (scripts/links_llm.py). docs/official-verification/PLAN_VERIFY.md, step 3.

    uv run python scripts/verify_eval.py one <report id> [--later]          # one labelled report: the whole answer
    uv run python scripts/verify_eval.py run --set tune,dev,dev2 [--sample 80] [--errors]
    uv run python scripts/verify_eval.py run --set test,test2 --open-test   # once, logged
    uv run python scripts/verify_eval.py score --set tune,dev,dev2          # from the cache, no call
    uv run python scripts/verify_eval.py looked --set test                  # what reported-only answers list; no call
    uv run python scripts/verify_eval.py spend                              # what every run so far cost

What is run: every report of the named sets that layer 3 read as a US policy report, with the record its labellers
saw (links_eval.record) as it stood at the report's own time: what a user checking fresh news gets. A report read as
something else gets its answer from the reading, with no call, as in the app (verify.by_reading).

What is scored:
- which measures: per report (the measures it is labelled with that had a document by its time) and per storyline
  (the union over its reports), precision, recall and F1, with the rule linker and the LLM linker's cached answers on
  the same reports;
- the verdict: official or not, per report; and on the storylines whose labels are all empty, the verdict beside the
  labelled reason (not_in_record, not_yet_official, no_specific_measure);
- what a run took: model calls, tool calls beyond the first answer, answers sent back, quotes dropped, USD, seconds;
- (`looked`) the measures a reported-only answer lists because the run opened them (verify.looked_at): how many per
  answer, and how often a listed measure is one the report is labelled with.

Answers are cached by the model, the instructions' fingerprint and the message sent (CACHE, outside git), so a rerun
costs nothing; every paid run is also a line in LEDGER. The test sets are scored apart, once: the openings are logged
in tests/eval/verify/TEST_OPENED.jsonl and a different fingerprint is refused.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import random
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

from trade_risk_api import config
from trade_risk_api.agent import ledger
from trade_risk_api.v2 import official, verify, verify_prompt


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


le = _load("links_eval")
REPO = Path(__file__).resolve().parents[3]
OUT = Path(os.environ.get("VERIFY_EVAL_DIR", REPO / "data" / "verify_eval"))
CACHE = OUT / "answers.jsonl"
LEDGER = ledger.Ledger(OUT / "ledger.jsonl")
OPENED = le.EVAL.parent / "verify" / "TEST_OPENED.jsonl"
TUNE_SETS, TEST_SETS = ("tune", "dev", "dev2"), ("test", "test2")
REASON_OF = {"outside_record": "not_in_record", "reported_only": "not_yet_official",
             "no_specific_measure": "no_specific_measure", "not_us": "no_specific_measure"}
_LOCK = threading.Lock()


def _t(s) -> datetime:
    return official.ts(s)


def rows_of(sets) -> list[dict]:
    labels = le.labels()
    return [s for s in le.read(le.EVAL / "storylines.jsonl") if s["set"] in sets and s["storyline"] in labels]


def when_of(s: dict, r: dict, data: dict, later: bool) -> datetime:
    """The time a report is asked at: its own, or the storyline's last report plus 90 days (capped at the record)."""
    if not later:
        return _t(r["crawl_time"])
    last = max(_t(x["crawl_time"]) for x in s["reports"])
    return min(last + timedelta(days=90), datetime.fromisoformat(data["as_of"]))


def key_of(report: verify.Report, data: dict, as_of: datetime) -> tuple[str, str]:
    s = verify.Session(report, data, as_of)
    tools = s.tools()
    fp = verify_prompt.fingerprint(tools)
    blob = json.dumps([config.VERIFY_MODEL, fp, s.message()], ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:24], fp


def read_cache() -> dict[str, dict]:
    if not CACHE.exists():
        return {}
    out = {}
    for x in CACHE.read_text(encoding="utf-8").splitlines():
        if x.strip():
            rec = json.loads(x)
            out[rec["key"]] = rec
    return out


def ask(todo: list[dict], workers: int) -> None:
    """Run what the cache does not hold, a few at a time; each answer is written as it comes."""
    cache = read_cache()
    todo = [q for q in {q["key"]: q for q in todo}.values() if q["key"] not in cache]
    if not todo:
        return
    OUT.mkdir(parents=True, exist_ok=True)
    done = Counter()

    def one(q: dict) -> None:
        try:
            res = verify.check(q["report"], q["data"], q["as_of"])
        except Exception as e:  # a run that cannot start (credentials) must not hide the others
            print(f"  {q['report'].id}: {type(e).__name__}: {e}", file=sys.stderr)
            done["failed"] += 1
            return
        run = res.get("run") or {}
        usage = run.get("usage") or {}
        if run.get("stop") in ("error", "time"):      # Vertex AI did not answer: paid for, not an answer to keep
            with _LOCK:
                LEDGER.add(q["key"], usage.get("usd", 0.0), usage.get("calls", 0), task="verify_eval_failed",
                           report=q["report"].id)
                done["failed"] += 1
            print(f"  {q['report'].id}: stopped on {run.get('stop')}: {run.get('error')}", file=sys.stderr)
            return
        rec = {"key": q["key"], "report": q["report"].id, "as_of": q["as_of"].isoformat(), "prompt": q["prompt"],
               "model": config.VERIFY_MODEL, "at": datetime.now(UTC).isoformat(timespec="seconds"), "result": res}
        with _LOCK:
            with CACHE.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
            LEDGER.add(q["key"], usage.get("usd", 0.0), usage.get("calls", 0), task="verify_eval",
                       report=q["report"].id)
            done["ok"] += 1
            done["usd"] += usage.get("usd", 0.0)
            if done["ok"] % 20 == 0:
                print(f"  {done['ok']}/{len(todo)} runs, ${done['usd']:.2f}", file=sys.stderr)

    print(f"{len(todo)} runs to make, {len(cache)} answers cached", file=sys.stderr)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, todo))
    print(f"made {done['ok']} runs for ${done['usd']:.2f}; {done['failed']} failed", file=sys.stderr)


def plan(rows: list[dict], later: bool = False) -> tuple[list[dict], dict]:
    """The runs the sets need, and per storyline what each US policy report is asked with: {sid: {report id: key}}."""
    todo, asked = [], {}
    for s in rows:
        data = le.record(set_=s["set"])
        per = asked.setdefault(s["storyline"], {})
        for r in s["reports"]:
            if not official.about_us(r):
                continue
            at = when_of(s, r, data, later)
            if _t(r["crawl_time"]) > at:
                continue
            rep = verify.from_feed(r)
            k, fp = key_of(rep, data, at)
            per[r["id"]] = k
            todo.append({"key": k, "report": rep, "data": data, "as_of": at, "prompt": fp})
    return todo, asked


def _ids(rec: dict | None) -> set[str]:
    return {m["measure_id"] for m in (rec or {}).get("result", {}).get("measures", [])}


def linker_answers(rows: list[dict]) -> dict[str, dict[str, set]] | None:
    """The LLM linker's cached answers for the same reports at their own time (scripts/links_llm.py, v1), if the
    cache is on this machine. No call is made."""
    try:
        ll = _load("links_llm")
        cache = ll.read_cache()
        if not cache:
            return None
        _, asked = ll.plan(rows, "v1")
        out = {sid: {rid: (ll.answer_of(cache.get(k)) if k else set()) for rid, k in per["own"].items()}
               for sid, per in asked.items()}
        missing = sum(1 for per in asked.values() for k in per["own"].values() if k and k not in cache)
        return None if missing else out
    except Exception as e:  # the experiment's script or cache is not here: the comparison is left out
        print(f"(LLM linker not compared: {type(e).__name__}: {e})", file=sys.stderr)
        return None


def score(rows: list[dict], asked: dict, later: bool = False, errors: bool = False) -> dict:
    cache, labels = read_cache(), le.labels()
    linker = None if later else linker_answers(rows)
    who_all = ["agent", "rules"] + (["llm_linker"] if linker else [])
    rep_n = {w: Counter() for w in who_all}
    sto_n = {w: Counter() for w in who_all}
    sto_w = {w: Counter() for w in who_all}
    binary, reasons, took, wrong = Counter(), Counter(), Counter(), []
    stops, by = Counter(), Counter()
    for s in rows:
        data, lab = le.record(set_=s["set"]), labels[s["storyline"]]
        reps = {r["id"]: r for r in s["reports"]}
        got = {w: set() for w in who_all}
        want_s: set[str] = set()
        for rid, k in asked[s["storyline"]].items():
            rec = cache.get(k)
            if rec is None:
                took["missing"] += 1
                continue
            res = rec["result"]
            t = when_of(s, reps[rid], data, later)
            want = {m for m in lab["reports"].get(rid) or [] if le.visible(data, m, t)}
            answers = {"agent": _ids(rec), "rules": {h.view.id for h in official.link_report(reps[rid], data, t)}}
            if linker:
                answers["llm_linker"] = linker.get(s["storyline"], {}).get(rid, set())
            want_s |= want
            for w, g in answers.items():
                got[w] |= g
                rep_n[w]["tp"] += len(g & want)
                rep_n[w]["fp"] += len(g - want)
                rep_n[w]["fn"] += len(want - g)
            binary[("official" if want else "none", "official" if answers["agent"] else "none")] += 1
            if lab.get("none") and res["verdict"] != "official":
                reasons[(lab["none"], REASON_OF.get(res["verdict"], res["verdict"]))] += 1
            run = res.get("run") or {}
            usage = run.get("usage") or {}
            tools = Counter(x["tool"] for x in res.get("trail", []))
            took["runs"] += 1
            took["calls"] += usage.get("calls", 0)
            took["usd"] += usage.get("usd", 0.0)
            took["seconds"] += run.get("seconds", 0.0)
            took["prompt"] += usage.get("prompt", 0)
            took["cached"] += usage.get("cached", 0)
            took["output"] += usage.get("output", 0) + usage.get("thoughts", 0)
            took["searched"] += 1 if tools["search_measures"] else 0
            took["opened_measure"] += 1 if tools["get_measure"] else 0
            took["read_document"] += 1 if tools["read_document"] else 0
            took["sent_back"] += 1 if tools["finish"] > 1 else 0
            took["dropped"] += len(res.get("dropped") or [])
            took["unquoted"] += sum(1 for m in res["measures"] if not m.get("evidence_checked"))
            took["checks"] += sum(len(m.get("checks") or []) for m in res["measures"])
            took["notes"] += len(res.get("notes") or [])
            stops[run.get("stop")] += 1
            by[res.get("verdict_by")] += 1
            if errors:
                wrong += [(s["set"], s["storyline"], rid, "extra", m) for m in sorted(answers["agent"] - want)]
                wrong += [(s["set"], s["storyline"], rid, "missed", m) for m in sorted(want - answers["agent"])]
        wt = float(s.get("weight") or 1.0)
        for w in who_all:
            for what, k in (("tp", len(got[w] & want_s)), ("fp", len(got[w] - want_s)), ("fn", len(want_s - got[w]))):
                sto_n[w][what] += k
                sto_w[w][what] += wt * k
    out: dict = {"reading": "later" if later else "own"}
    for w in who_all:
        out[w] = {"report_links": {"labelled": rep_n[w]["tp"] + rep_n[w]["fn"], "given": rep_n[w]["tp"] + rep_n[w]["fp"],
                                   **le._prf(rep_n[w]["tp"], rep_n[w]["fp"], rep_n[w]["fn"])},
                  "storyline_pairs": {"labelled": sto_n[w]["tp"] + sto_n[w]["fn"],
                                      **le._prf(sto_n[w]["tp"], sto_n[w]["fp"], sto_n[w]["fn"])}}
        if any(s.get("weight") for s in rows):
            out[w]["storyline_pairs_weighted"] = le._prf(sto_w[w]["tp"], sto_w[w]["fp"], sto_w[w]["fn"])
    n = max(took["runs"], 1)
    both = binary[("official", "official")] + binary[("none", "none")]
    out["verdict"] = {
        "official_or_not": {"right": both, "of": sum(binary.values()),
                            "said_official_label_none": binary[("none", "official")],
                            "said_none_label_official": binary[("official", "none")]},
        "reason_on_empty_storylines": {
            "right": sum(v for (a, b), v in reasons.items() if a == b), "of": sum(reasons.values()),
            "label_then_agent": {f"{a} -> {b}": v for (a, b), v in sorted(reasons.items())}}}
    out["runs"] = {"runs": took["runs"], "missing": took["missing"], "stops": dict(stops), "verdict_by": dict(by),
                   "calls_per_run": round(took["calls"] / n, 2), "usd_per_run": round(took["usd"] / n, 4),
                   "usd": round(took["usd"], 2), "seconds_per_run": round(took["seconds"] / n, 1),
                   "tokens_in_per_run": round(took["prompt"] / n), "cached_share": round(
                       took["cached"] / max(took["prompt"], 1), 2), "tokens_out_per_run": round(took["output"] / n),
                   "share_searched": round(took["searched"] / n, 3),
                   "share_opened_a_measure": round(took["opened_measure"] / n, 3),
                   "share_read_a_document": round(took["read_document"] / n, 3),
                   "share_sent_back": round(took["sent_back"] / n, 3), "dropped_parts": took["dropped"],
                   "measures_without_checked_evidence": took["unquoted"], "comparisons": took["checks"],
                   "notes": took["notes"]}
    if errors:
        out["errors"] = wrong
    return out


def trail_ids(trail: list[dict], data: dict, at: datetime) -> tuple[list[dict], int]:
    """The trail with each opened measure's id: as the step carries it, or, for an answer cached before the steps
    carried it, the measure of that title (or id) in the record at the time asked. A title more than one measure has
    is left without an id, and counted."""
    titles: dict[str, set[str]] = {}
    for v in official._index(data, at).views:
        titles.setdefault(str(v.m.get("title") or v.id).strip()[:600], set()).add(v.id)
        titles.setdefault(v.id, set()).add(v.id)
    out, unsure = [], 0
    for st in trail:
        if st.get("tool") == "get_measure" and st.get("ok") and not st.get("measure_id"):
            ids = titles.get(str(st.get("detail") or ""), set())
            if len(ids) == 1:
                st = {**st, "measure_id": next(iter(ids))}
            else:
                unsure += 1
        out.append(st)
    return out, unsure


def looked(rows: list[dict], asked: dict) -> dict:
    """What the answers list under "Measures the check looked at" (verify.looked_at: the measures the run opened and
    did not name), from the cache, no call. The page shows the list on reported-only answers; the same counts for the
    other verdicts say what it would hold there."""
    cache, labels = read_cache(), le.labels()
    per: dict[str, Counter] = {}
    sizes: dict[str, Counter] = {}
    unsure = 0
    for s in rows:
        data, lab = le.record(set_=s["set"]), labels[s["storyline"]]
        reps = {r["id"]: r for r in s["reports"]}
        for rid, k in asked[s["storyline"]].items():
            rec = cache.get(k)
            if rec is None:
                continue
            res = rec["result"]
            t = when_of(s, reps[rid], data, False)
            want = {m for m in lab["reports"].get(rid) or [] if le.visible(data, m, t)}
            named = _ids(rec)
            trail, n = trail_ids(res.get("trail") or [], data, t)
            unsure += n
            listed = [m for m in verify.looked_at(trail) if m not in named]
            c = per.setdefault(res["verdict"], Counter())
            sizes.setdefault(res["verdict"], Counter())[min(len(listed), 3)] += 1
            c["answers"] += 1
            c["with_a_list"] += 1 if listed else 0
            c["listed"] += len(listed)
            c["listed_labelled"] += len(set(listed) & want)
            c["labelled"] += 1 if want else 0
            c["labelled_and_listed"] += 1 if set(listed) & want else 0
            c["missed_links"] += len(want - named)
            c["missed_links_listed"] += len((want - named) & set(listed))
    out = {}
    for verdict in sorted(per, key=lambda v: (v != "reported_only", v)):
        c = per[verdict]
        out[verdict] = {**c, "listed_per_answer": round(c["listed"] / max(c["answers"], 1), 2),
                        "answers_by_measures_listed": {("3+" if k == 3 else str(k)): v
                                                       for k, v in sorted(sizes[verdict].items())},
                        "share_listed_labelled": round(c["listed_labelled"] / c["listed"], 3) if c["listed"] else None}
    return {"verdicts": out, "titles_not_resolved": unsure}


def cmd_looked(a) -> None:
    sets = a.set.split(",")
    rows = rows_of(sets)
    _, asked = plan(rows)
    print(json.dumps({"sets": sets, "storylines": len(rows), **looked(rows, asked)}, indent=1))


def cmd_run(a) -> None:
    sets = a.set.split(",")
    rows = rows_of(sets)
    if a.sample:
        rnd = random.Random(a.seed)
        rows = sorted(rnd.sample(rows, min(a.sample, len(rows))), key=lambda s: s["storyline"])
    todo, asked = plan(rows, a.later)
    if a.dry:
        cache = read_cache()
        print(f"{len(rows)} storylines, {len(todo)} runs, {sum(1 for q in todo if q['key'] not in cache)} not cached")
        return
    if a.cmd == "run":
        if set(sets) & set(TEST_SETS):
            if set(sets) & set(TUNE_SETS):
                sys.exit("score the test sets apart from the tuning sets")
            if not a.open_test:
                sys.exit("test and test2 are scored once, with the instructions fixed: pass --open-test")
            fps = {q["prompt"] for q in todo}
            prev = le.read(OPENED) if OPENED.exists() else []
            if any(p["prompt"] not in fps for p in prev):
                sys.exit(f"the test sets were opened with {sorted({p['prompt'] for p in prev})}; refusing {sorted(fps)}")
            OPENED.parent.mkdir(parents=True, exist_ok=True)
            with OPENED.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"sets": sets, "prompt": sorted(fps), "model": config.VERIFY_MODEL,
                                     "reading": "later" if a.later else "own",
                                     "at": datetime.now(UTC).isoformat(timespec="seconds")}) + "\n")
        ask(todo, a.workers)
    print(json.dumps({"sets": sets, "storylines": len(rows), "model": config.VERIFY_MODEL,
                      **score(rows, asked, a.later, a.errors)}, indent=1, default=str))


def cmd_one(a) -> None:
    for s in le.read(le.EVAL / "storylines.jsonl"):
        for r in s["reports"]:
            if r["id"] == a.report:
                if s["set"] in TEST_SETS:
                    sys.exit("that report is in a test set")
                data = le.record(set_=s["set"])
                at = when_of(s, r, data, a.later)
                res = verify.check(verify.from_feed(r), data, at)
                usage = (res.get("run") or {}).get("usage") or {}
                LEDGER.add(f"one:{r['id']}", usage.get("usd", 0.0), usage.get("calls", 0), task="verify_dev")
                lab = le.labels().get(s["storyline"], {})
                print(json.dumps(res, indent=1, ensure_ascii=False, default=str))
                print("LABEL:", lab.get("reports", {}).get(r["id"]), "| none:", lab.get("none"), "| note:",
                      lab.get("note"), file=sys.stderr)
                return
    sys.exit("no such report in the labelled storylines")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "score"):
        p = sub.add_parser(name)
        p.add_argument("--set", default=",".join(TUNE_SETS))
        p.add_argument("--sample", type=int, default=0, help="this many storylines, drawn with --seed")
        p.add_argument("--seed", type=int, default=7)
        p.add_argument("--later", action="store_true", help="ask as of the storyline's last report plus 90 days")
        p.add_argument("--errors", action="store_true")
        p.add_argument("--open-test", action="store_true")
        p.add_argument("--dry", action="store_true")
        p.add_argument("--workers", type=int, default=6)
    p = sub.add_parser("one")
    p.add_argument("report")
    p.add_argument("--later", action="store_true")
    p = sub.add_parser("looked")
    p.add_argument("--set", default=",".join(TUNE_SETS))
    sub.add_parser("spend")
    a = ap.parse_args()
    if a.cmd == "spend":
        print(json.dumps({"ledger": str(LEDGER.path), **LEDGER.total()}))
    elif a.cmd == "one":
        cmd_one(a)
    elif a.cmd == "looked":
        cmd_looked(a)
    else:
        cmd_run(a)


if __name__ == "__main__":
    main()
