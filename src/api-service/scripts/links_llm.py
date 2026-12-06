"""One experiment (2026-12-05): rules shortlist candidate measures for a report, then a Gemini call decides which of
them the report is about, with the labellers' part of tests/eval/links/GUIDELINE.md as its instructions. Scored on
tests/eval/links against the rule linker (official.link). Nothing here is served.

    uv run python scripts/links_llm.py shortlist [--set tune,dev,dev2]       # the shortlist's recall, no calls
    uv run python scripts/links_llm.py run --set tune,dev,dev2 [--variant v1] # ask (cached), then score
    uv run python scripts/links_llm.py run --set test,test2 --variant v1 --open-test   # once, the variant fixed

The shortlist: official.score for every measure visible at the time asked, with the rules that drop a measure for
want of evidence switched off (they are what the model decides), kept at a score of at least FLOOR, the best TOP_K.
A report with an empty shortlist is about none and costs no call.

The call: one per report, the report as the labellers read it (links_eval.storyline_text) and the candidates as the
record stood at the time asked (only the documents public by then). Gemini on Vertex AI (ADC, the quota project; the
Gemini API key as fallback), the model of layer 3's quality profile, temperature 0, a JSON answer; each variant
(VARIANTS) sets the prompt's notes and the thinking level. Every answer is cached by the text sent (CACHE), so a
rerun costs nothing. Results, cost and what storing links would take: tests/eval/links/README.md.

Readings, each over (storyline, measure) pairs as links_eval.score computes them:
- own: each report asked with the record as of its own time, as a pipeline would link it once, on arrival; the
  measures it is labelled with that had a document by then. Reported per report too.
- then: as links_eval: the storyline's reports as of its last report, against the labelled measures with a document by
  then. A report is asked again only when the record as of the last report gives it a candidate it did not have on
  arrival (what a pipeline that re-links when the record gains a measure would do); otherwise its own answer stands.
- later: the same, as of the last report plus 90 days (capped at the record's build): how settlement reads links.
The rule linker is scored on the same readings: then and later as links_eval does, own per report at its own time.
"""

from __future__ import annotations

import argparse
import asyncio
import difflib
import hashlib
import importlib.util
import json
import os
import random
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from trade_risk_api.v2 import official

spec = importlib.util.spec_from_file_location("links_eval", Path(__file__).with_name("links_eval.py"))
le = importlib.util.module_from_spec(spec)
spec.loader.exec_module(le)

REPO = Path(__file__).resolve().parents[3]
CACHE = Path(os.environ.get("LINKS_LLM_CACHE", REPO / "data" / "links_llm" / "answers.jsonl"))
OPENED = le.EVAL / "LLM_TEST_OPENED.jsonl"
TUNE_SETS = ("tune", "dev", "dev2")
TEST_SETS = ("test", "test2")
MODEL = "gemini-3.8-flash"                 # layer 3's quality profile
MAX_OUT = 4096                             # output tokens with thinking; an answer is ~100
PRICE = {"in": 1.50, "cached_in": 0.15, "out": 7.50}     # USD per million tokens, Vertex AI global, read 2026-11-28
FLOOR = 0.0
TOP_K = 12
# the rules official.score uses to drop a measure for want of evidence in the report: the model decides that now
RELAX = {"evidence": False, "narrow": False, "weak": False, "bill": False, "kind": False}


def _t(s) -> datetime:
    return official.ts(s)


# --- the shortlist ----------------------------------------------------------------------------------------------------

class _Opt:
    """official.OPT with some rules changed, for the duration of a block."""

    def __init__(self, change: dict):
        self.change, self.was = change, None

    def __enter__(self):
        self.was = dict(official.OPT)
        official.OPT.update(self.change)

    def __exit__(self, *exc):
        official.OPT.clear()
        official.OPT.update(self.was)


def shortlist(r: dict, data: dict, as_of: datetime, floor: float = FLOOR, k: int = TOP_K,
              relax: dict | None = None) -> list[official.Hit]:
    """The candidate measures for one report as of as_of, best first."""
    if not official.about_us(r) or _t(r["crawl_time"]) > as_of:
        return []
    idx = official._index(data, as_of)
    rep = official._report(r)
    with _Opt(RELAX if relax is None else relax):
        hits = [h for v in idx.views if (h := official.score(rep, v, idx)) is not None and h.score >= floor]
    return sorted(hits, key=lambda h: (-h.score, h.view.id))[:k]


def rows_of(sets) -> list[dict]:
    labels = le.labels()
    return [s for s in le.read(le.EVAL / "storylines.jsonl") if s["set"] in sets and s["storyline"] in labels]


def last_of(s: dict) -> datetime:
    return max(_t(r["crawl_time"]) for r in s["reports"])


def as_of_for(s: dict, data: dict, reading: str) -> datetime:
    last = last_of(s)
    return min(last + timedelta(days=90), datetime.fromisoformat(data["as_of"])) if reading == "later" else last


def shortlist_recall(sets, variants: list[tuple[str, float, int, dict]]) -> None:
    """Of the labelled (report, measure) pairs whose measure had a document by the report's own time, how many the
    shortlist holds; and the same over storylines' pairs as of the last report plus 90 days."""
    labels = le.labels()
    print(f"{'variant':28} own: pairs  held  recall | later: pairs  held  recall | mean size  empty reports")
    for name, floor, k, relax in variants:
        n = Counter()
        for s in rows_of(sets):
            data = le.record(set_=s["set"])
            lab = labels[s["storyline"]]["reports"]
            later = as_of_for(s, data, "later")
            want_l, got_l = set(), set()
            for r in s["reports"]:
                if not official.about_us(r):
                    continue
                t = _t(r["crawl_time"])
                gold = set(lab.get(r["id"]) or [])
                own = {h.view.id for h in shortlist(r, data, t, floor, k, relax)}
                want = {m for m in gold if le.visible(data, m, t)}
                n["own_pairs"] += len(want)
                n["own_held"] += len(want & own)
                n["size"] += len(own)
                n["reports"] += 1
                n["empty"] += not own
                got_l |= {h.view.id for h in shortlist(r, data, later, floor, k, relax)}
                want_l |= {m for m in gold if le.visible(data, m, later)}
            n["later_pairs"] += len(want_l)
            n["later_held"] += len(want_l & got_l)
        print(f"{name:28}      {n['own_pairs']:5} {n['own_held']:5}  {n['own_held'] / max(n['own_pairs'], 1):.3f} |"
              f"        {n['later_pairs']:5} {n['later_held']:5}  {n['later_held'] / max(n['later_pairs'], 1):.3f} |"
              f"   {n['size'] / max(n['reports'], 1):5.1f}     {n['empty']:4} of {n['reports']}")


def missed(sets, floor: float = FLOOR, k: int = TOP_K) -> None:
    """The labelled pairs the shortlist misses at the report's own time, with why."""
    labels = le.labels()
    for s in rows_of(sets):
        data = le.record(set_=s["set"])
        lab = labels[s["storyline"]]["reports"]
        for r in s["reports"]:
            if not official.about_us(r):
                continue
            t = _t(r["crawl_time"])
            own = shortlist(r, data, t, floor, 10_000)
            rank = {h.view.id: i for i, h in enumerate(own)}
            for m in sorted(set(lab.get(r["id"]) or [])):
                if not le.visible(data, m, t) or rank.get(m, 10_000) < k:
                    continue
                why = f"rank {rank[m] + 1} ({own[rank[m]].score:.1f})" if m in rank else "ruled out"
                print(f"{s['set']:5} {r['id'][:14]} {m[:60]:60} {why} | {r['title'][:80]}")


# --- the call ---------------------------------------------------------------------------------------------------------

def guideline() -> str:
    g = (le.EVAL / "GUIDELINE.md").read_text(encoding="utf-8")
    return g.split("<!-- labellers: from here -->")[1].split("<!-- labellers: to here -->")[0].strip()


ADAPTER = """You link one news report to the official US trade measures it is about. Labellers do this task under the
guideline below; follow it as they do. Two things differ from their setting.

- Where the guideline speaks of a storyline, you get one of its reports only: decide for that report, on the evidence
  in it.
- You do not get the whole record. You get a shortlist of candidate measures that rules drew from it, as the record
  stood at the time shown: only the documents public by then. The report may be about none of them. List only
  candidates, by their ids exactly as written in the brackets.

<guideline>
{guideline}
</guideline>

## Your answer

JSON: "measures", the ids of the candidates the report is about (an empty list when it is about none of them), and
"evidence", one short sentence: what in the report points to each measure listed, or why it is about none."""

# v2: two of the guideline's rules restated, where v1's answers on the tuning sets read it more strictly than the
# labellers did (goods alone, a law described rather than named)
NOTES = """

## Two points of the guideline that are easy to read too strictly

- The evidence need not include the legal basis. Goods the report names are evidence on their own when only one
  candidate covers them for the report's countries: a report on what "US auto tariffs" or "steel tariffs" did is
  about the Section 232 measure on those goods, when it reports on that measure or on effects it attributes to it.
  "Tariffs" with no goods, no basis, no rate and no date stays about none.
- A report names a law when it describes it with a word for a law or a bill, without its official name: "a new US
  law sanctioning buyers of Russian oil" names the act that carries out that law."""

VARIANTS = {"v1": {"notes": False, "thinking": "LOW"},
            "v2": {"notes": True, "thinking": "LOW"},
            "v3": {"notes": True, "thinking": "MEDIUM"}}


def instructions(variant: str) -> str:
    g = guideline().split("## What to write")[0].strip()      # the labellers' answer format is replaced by ADAPTER's
    return ADAPTER.format(guideline=g) + (NOTES if VARIANTS[variant]["notes"] else "")


def report_text(r: dict) -> str:
    """The report as the labellers read it (links_eval.storyline_text, one report)."""
    s = {"storyline": "x", "reports": [r]}
    return "\n".join(le.storyline_text(s).splitlines()[1:])


def measure_text(v: official.View) -> str:
    """One candidate as the record stood at v.as_of, in links_eval.measures_text's form."""
    m, pub = v.m, v.public()
    cs = ", ".join(sorted(v.countries)) or ("all partners" if v.all_partners else "-")
    dates = (f"first document {str(v.times[0].date())}; decided {le._day(pub['passed_at'])}; "
             f"effective {le._day(pub['effective_at'])}; ended {le._day(pub['ended_at'])}; stage then {v.stage}"
             f"{' (ended)' if v.ended else ''}")
    if v.instrument == "adcvd":
        return f"[{v.id}] {m['instrument_label']} | {cs} | {m['title']} | {dates}"
    seen, lines = set(), []
    for e in v.docs:
        key = (e.get("title") or "").lower()[:90]
        if key in seen:
            continue
        seen.add(key)
        lines.append(f"    {e.get('date')} {e.get('source_label')}: {(e.get('title') or '')[:200]}")
    cut = len(lines) - 12
    lines = lines[:6] + [f"    ... {cut} more documents ..."] + lines[-6:] if cut > 0 else lines
    rates = sorted(v.rates | v.rates_shared)
    return "\n".join([f"[{v.id}] {m['instrument_label']} | {cs} | {m['title']}",
                      f"    {dates}" + (f"; product: {m['product']}" if m.get("product") else "") +
                      (f"; duty rates in its documents: {', '.join(f'{r:g}%' for r in rates)}" if rates else ""),
                      *lines])


def user_text(r: dict, hits: list[official.Hit], as_of: datetime, order: dict[str, int]) -> str:
    views = sorted((h.view for h in hits), key=lambda v: order.get(v.id, 0))      # the record's order, not the rules'
    return "\n".join([f"# The report", "", report_text(r), "",
                      f"# Candidate measures: the official record as of {as_of.isoformat()[:16]} UTC, the measures "
                      "rules drew for this report, in the record's order (not ranked)", "",
                      "Each: [id] legal basis | countries | title; its dates; the titles of its documents, oldest "
                      "first. 'all partners' means it applies to imports from every country.", "",
                      "\n\n".join(measure_text(v) for v in views)])


def key_of(variant: str, system: str, user: str) -> str:
    """What an answer depends on: the model, its thinking level, the temperature and the text sent."""
    think = VARIANTS[variant]["thinking"]
    return hashlib.sha256(json.dumps([MODEL, think, 0.0, system, user]).encode()).hexdigest()[:24]


def read_cache() -> dict[str, dict]:
    """The latest answer per key (an answer cut off at the output cap is asked once more, and the second one kept)."""
    if not CACHE.exists():
        return {}
    out = {}
    for line in CACHE.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            out[rec["key"]] = rec
    return out


def _client():
    from google import genai
    from google.genai import types
    http = types.HttpOptions(timeout=90_000)
    project = os.environ.get("GOOGLE_CLOUD_PROJECT")
    if project:
        import google.auth
        creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"],
                                       quota_project_id=project)
        return genai.Client(vertexai=True, project=project, location=os.environ.get("GOOGLE_CLOUD_LOCATION", "global"),
                            credentials=creds, http_options=http), "vertex"
    return genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options=http), "gemini_api"


async def _ask(todo: list[dict], concurrency: int = 16) -> list[dict]:
    from google.genai import types
    from pydantic import BaseModel

    class Answer(BaseModel):
        measures: list[str]
        evidence: str

    client, backend = _client()
    off = [types.SafetySetting(category=c, threshold=types.HarmBlockThreshold.OFF)
           for c in (types.HarmCategory.HARM_CATEGORY_HARASSMENT, types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                     types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                     types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT)]
    sem = asyncio.Semaphore(concurrency)

    async def one(q: dict) -> dict:
        cfg = types.GenerateContentConfig(system_instruction=q["system"], temperature=0.0, max_output_tokens=MAX_OUT,
                                          response_mime_type="application/json", response_schema=Answer,
                                          thinking_config=types.ThinkingConfig(thinking_level=q["thinking"]),
                                          safety_settings=off)
        async with sem:
            for attempt in range(1, 7):
                try:
                    resp = await client.aio.models.generate_content(model=MODEL, contents=q["user"], config=cfg)
                    break
                except Exception as e:
                    code = getattr(e, "code", None)
                    if code in (400, 401, 403, 404) or attempt == 6:
                        raise
                    await asyncio.sleep(min(60.0, 2.0 ** attempt) * (0.5 + random.random()))
        u = resp.usage_metadata
        get = lambda k: int(getattr(u, k, None) or 0) if u else 0   # noqa: E731
        text = resp.text or ""
        try:
            ans = Answer.model_validate_json(text).model_dump()
            outcome = "ok"
        except Exception:
            ans, outcome = None, "invalid"
        return {"key": q["key"], "variant": q["variant"], "thinking": q["thinking"], "report": q["report"],
                "as_of": q["as_of"],
                "candidates": q["candidates"], "outcome": outcome, "answer": ans, "raw": None if ans else text[:2000],
                "finish_reason": str(getattr(resp.candidates[0], "finish_reason", "")) if resp.candidates else "",
                "usage": {"prompt": get("prompt_token_count"), "cached": get("cached_content_token_count"),
                          "output": get("candidates_token_count"), "thoughts": get("thoughts_token_count")},
                "model": MODEL, "model_version": getattr(resp, "model_version", None), "backend": backend,
                "answered_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    try:
        out = await asyncio.gather(*(one(q) for q in todo), return_exceptions=True)
    finally:
        aclose = getattr(client.aio, "aclose", None)
        if aclose:
            await aclose()
    return out


def ask(todo: list[dict]) -> None:
    """Ask what the cache does not hold, and append every answer to it. An answer that did not parse (cut off at the
    output cap, once in v1's 575) is asked once more."""
    have = read_cache()
    tries = Counter(json.loads(x)["key"] for x in CACHE.read_text(encoding="utf-8").splitlines() if x.strip()) \
        if CACHE.exists() else Counter()
    todo = list({q["key"]: q for q in todo
                 if q["key"] not in have or (have[q["key"]]["outcome"] != "ok" and tries[q["key"]] < 2)}.values())
    if not todo:
        return
    print(f"asking Gemini {len(todo)} calls ...", file=sys.stderr)
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    for i in range(0, len(todo), 200):
        got = asyncio.run(_ask(todo[i:i + 200]))
        errors = Counter()
        with CACHE.open("a", encoding="utf-8") as fh:
            for g in got:
                if isinstance(g, BaseException):
                    errors[f"{type(g).__name__}: {g}"[:200]] += 1
                    continue
                fh.write(json.dumps(g, ensure_ascii=False) + "\n")
        for msg, n in errors.most_common(3):
            print(f"  {n} calls failed: {msg}", file=sys.stderr)
        if errors and sum(errors.values()) == len(got):
            sys.exit("every call of a chunk failed; stopping")


# --- the readings -----------------------------------------------------------------------------------------------------

def plan(rows: list[dict], variant: str) -> tuple[list[dict], dict]:
    """Every call the readings need, and per storyline and reading what each report is asked with: {sid: {reading:
    {report id: key or None (an empty shortlist)}}}."""
    system = instructions(variant)
    todo, asked = [], {}
    for s in rows:
        data = le.record(set_=s["set"])
        order = {m["measure_id"]: i for i, m in enumerate(data["measures"])}
        own_c: dict[str, set] = {}
        per = asked.setdefault(s["storyline"], {})
        for reading in ("own", "then", "later"):
            got = per.setdefault(reading, {})
            at = None if reading == "own" else as_of_for(s, data, reading)
            for r in s["reports"]:
                if not official.about_us(r):
                    continue
                t = _t(r["crawl_time"])
                if at is not None and t > at:
                    continue
                when = t if reading == "own" else at
                hits = shortlist(r, data, when)
                ids = {h.view.id for h in hits}
                if reading == "own":
                    own_c[r["id"]] = ids
                elif not ids - own_c[r["id"]]:          # the record gained no candidate: the answer on arrival stands
                    got[r["id"]] = per["own"][r["id"]]
                    continue
                if not hits:
                    got[r["id"]] = None
                    continue
                user = user_text(r, hits, when, order)
                k = key_of(variant, system, user)
                got[r["id"]] = k
                todo.append({"key": k, "variant": variant, "thinking": VARIANTS[variant]["thinking"],
                             "report": r["id"], "as_of": when.isoformat(),
                             "candidates": sorted(ids), "system": system, "user": user})
    return todo, asked


def answer_of(rec: dict | None) -> set[str]:
    """The candidates an answer lists. An id copied with a slip (v1 once dropped a word of a long id) is the candidate
    with the same closing hash, or the one it matches almost letter for letter; any other id is dropped."""
    if not rec or rec["outcome"] != "ok":
        return set()
    cands, out = rec["candidates"], set()
    for m in rec["answer"]["measures"]:
        if m in cands:
            out.add(m)
            continue
        tail = [c for c in cands if len(m) > 9 and c.endswith(m[-9:])]
        near = [c for c in cands if difflib.SequenceMatcher(None, c, m).ratio() >= 0.95]
        pick = tail if len(tail) == 1 else near if len(near) == 1 else []
        out.update(pick)
    return out


def usd(u: dict) -> float:
    return ((u["prompt"] - u["cached"]) * PRICE["in"] + u["cached"] * PRICE["cached_in"]
            + (u["output"] + u["thoughts"]) * PRICE["out"]) / 1e6


def score(rows: list[dict], asked: dict, errors: bool = False) -> dict:
    cache = read_cache()
    labels = le.labels()
    out = {}
    for reading in ("own", "then", "later"):
        n = {"llm": Counter(), "rules": Counter()}
        w = {"llm": Counter(), "rules": Counter()}
        per_report = {"llm": Counter(), "rules": Counter()}
        wrong = []
        for s in rows:
            data = le.record(set_=s["set"])
            lab = labels[s["storyline"]]["reports"]
            got_r: dict[str, set] = {}
            for rid, k in asked[s["storyline"]][reading].items():
                got_r[rid] = answer_of(cache.get(k)) if k else set()
            reps = {r["id"]: r for r in s["reports"]}
            if reading == "own":
                want = set()
                rules = set()
                for rid in got_r:
                    t = _t(reps[rid]["crawl_time"])
                    want_r = {m for m in lab.get(rid) or [] if le.visible(data, m, t)}
                    rules_r = {h.view.id for h in official.link_report(reps[rid], data, t)}
                    want |= want_r
                    rules |= rules_r
                    for who, g in (("llm", got_r[rid]), ("rules", rules_r)):
                        per_report[who]["tp"] += len(g & want_r)
                        per_report[who]["fp"] += len(g - want_r)
                        per_report[who]["fn"] += len(want_r - g)
            else:
                at = as_of_for(s, data, reading)
                want = {m for m in le.gold(labels[s["storyline"]]) if le.visible(data, m, at)}
                rules = {x.measure_id for x in official.link(s["reports"], data, at)}
            llm = set().union(*got_r.values()) if got_r else set()
            wt = float(s.get("weight") or 1.0)
            for who, g in (("llm", llm), ("rules", rules)):
                for what, k in (("tp", len(g & want)), ("fp", len(g - want)), ("fn", len(want - g)), ("n", 1)):
                    n[who][what] += k
                    w[who][what] += wt * k
            if errors:
                wrong += [(s["set"], s["storyline"], "extra", m) for m in sorted(llm - want)]
                wrong += [(s["set"], s["storyline"], "missed", m) for m in sorted(want - llm)]
        res = {}
        for who in ("llm", "rules"):
            c = n[who]
            res[who] = {"storylines": c["n"], "pairs_labelled": c["tp"] + c["fn"], "pairs_linked": c["tp"] + c["fp"],
                        **le._prf(c["tp"], c["fp"], c["fn"])}
            if any(s.get("weight") for s in rows):
                cw = w[who]
                res[who]["weighted"] = le._prf(cw["tp"], cw["fp"], cw["fn"])
            if reading == "own":
                pr = per_report[who]
                res[who]["per_report"] = {"pairs_labelled": pr["tp"] + pr["fn"],
                                          **le._prf(pr["tp"], pr["fp"], pr["fn"])}
        if errors:
            res["errors"] = wrong
        out[reading] = res
    return out


def cost(rows: list[dict], asked: dict) -> dict:
    cache = read_cache()
    reports = sum(1 for s in rows for r in s["reports"] if official.about_us(r))
    own = {k for s in rows for k in asked[s["storyline"]]["own"].values() if k}
    every = {k for s in rows for rd in ("own", "then", "later") for k in asked[s["storyline"]][rd].values() if k}
    tot = lambda ks: Counter({f: sum((cache[k]["usage"][f] for k in ks if k in cache), 0)   # noqa: E731
                              for f in ("prompt", "cached", "output", "thoughts")})
    uo, ua = tot(own), tot(every)
    return {"reports": reports, "calls_on_arrival": len(own), "calls_relink": len(every - own),
            "usd_per_report_on_arrival": round(usd(uo) / reports, 5),
            "usd_per_call": round(usd(uo) / max(len(own), 1), 5),
            "usd_relink": round(usd(ua) - usd(uo), 4), "usd_all": round(usd(ua), 4),
            "tokens_per_call": {f: round(uo[f] / max(len(own), 1)) for f in uo},
            "invalid": sum(1 for k in every if k in cache and cache[k]["outcome"] != "ok"),
            "missing": sum(1 for k in every if k not in cache)}


def run(sets: list[str], variant: str, open_test: bool, errors: bool, dry: bool) -> None:
    """Ask what the readings need (cached), then score. The test sets are scored apart, once, for one variant: the
    openings are logged in OPENED and another variant is refused. A dry run only counts the calls (no labels)."""
    rows = rows_of(sets)
    todo, asked = plan(rows, variant)
    if dry:
        print(f"{len({q['key'] for q in todo})} calls needed, {len(read_cache())} answers cached")
        return
    if set(sets) & set(TEST_SETS):
        if set(sets) & set(TUNE_SETS):
            sys.exit("score the test sets apart from the tuning sets")
        if not open_test:
            sys.exit("test and test2 are scored once, with the variant fixed: pass --open-test")
        prev = le.read(OPENED) if OPENED.exists() else []
        if any(p["variant"] != variant for p in prev):
            sys.exit(f"the test sets were opened for {sorted({p['variant'] for p in prev})}; refusing another variant")
        with OPENED.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"variant": variant, "sets": sets, "model": MODEL, "floor": FLOOR, "top_k": TOP_K,
                                 "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}) + "\n")
    ask(todo)
    print(json.dumps({"sets": sets, "variant": variant, "model": MODEL, **VARIANTS[variant], "floor": FLOOR,
                      "top_k": TOP_K, "cost": cost(rows, asked), **score(rows, asked, errors)}, indent=1, default=str))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("what", choices=("shortlist", "missed", "run"))
    ap.add_argument("--set", default=",".join(TUNE_SETS))
    ap.add_argument("--variant", default="v1")
    ap.add_argument("--open-test", action="store_true")
    ap.add_argument("--errors", action="store_true")
    ap.add_argument("--dry", action="store_true", help="count the calls needed, ask none")
    a = ap.parse_args()
    sets = a.set.split(",")
    if a.what == "shortlist":
        shortlist_recall(sets, [("rules' threshold, no pruning", official.THRESHOLD, 50, {}),
                                ("rules as served, score >= 0", 0.0, 50, {}),
                                (f"relaxed, score >= {FLOOR:g}, top {TOP_K}", FLOOR, TOP_K, None),
                                ("relaxed, score >= 0, top 50", 0.0, 50, None)])
    elif a.what == "missed":
        missed(sets)
    else:
        run(sets, a.variant, a.open_test, a.errors, a.dry)


if __name__ == "__main__":
    main()
