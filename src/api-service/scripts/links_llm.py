"""One experiment (2026-12-05): rules shortlist candidate measures for a report, then a Gemini call decides which of
them the report is about, with the labellers' part of tests/eval/links/GUIDELINE.md as its instructions. Scored on
tests/eval/links against the rule linker (official.link).

Since 2026-12-12 the linker itself lives in the package, where the linking job runs it (trade_risk_api.v2.links,
docs/official-verification/PLAN_LINKS.md): the adapter, the report and the candidates as text, and the reading of an
answer are imported from there, and the shortlist is verify.shortlist's. This script is the experiment around them:
the variants, the readings and the scores. Its cached answers are found under the same keys as before.

    uv run python scripts/links_llm.py shortlist [--set tune,dev,dev2]       # the shortlist's recall, no calls
    uv run python scripts/links_llm.py run --set tune,dev,dev2 [--variant v1] # ask (cached), then score
    uv run python scripts/links_llm.py run --set test,test2 --variant v1 --open-test   # once, the variant fixed
    uv run python scripts/links_llm.py store --set test,test2 --open-test [--paid]     # the built job, replayed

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
import hashlib
import importlib.util
import json
import os
import random
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from trade_risk_api.v2 import links, official, verify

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

def shortlist(r: dict, data: dict, as_of: datetime, floor: float = FLOOR, k: int = TOP_K,
              relax: dict | None = None) -> list[official.Hit]:
    """The candidate measures for one report as of as_of, best first: verify.shortlist's, with the floor, the size
    and the rules switched off open to the variants shortlist_recall compares. The switches go to official.score
    for the call alone; official.OPT is not touched."""
    if not official.about_us(r) or _t(r["crawl_time"]) > as_of:
        return []
    idx = official._index(data, as_of)
    rep = official._report(r)
    opt = {**official.OPT, **(RELAX if relax is None else relax)}
    hits = [h for v in idx.views if (h := official.score(rep, v, idx, opt)) is not None and h.score >= floor]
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


ADAPTER = links.ADAPTER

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


report_text = links.report_text        # the report as the labellers read it (links_eval.storyline_text, one report)
measure_text = verify.measure_line     # one candidate as the record stood at its view's time
user_text = links.user_text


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
    return set(links.named(rec["answer"]["measures"], rec["candidates"]))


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


# --- the built job, replayed (trade_risk_api.v2.links; docs/official-verification/PLAN_LINKS.md) ----------------------

class _Saving:
    """Gemini, with every answer appended to the cache in the experiment's form, so a rerun asks nothing."""

    def __init__(self, path: Path) -> None:
        import threading

        self.inner, self.path, self.lock, self.calls, self.usd = links.Gemini(), path, threading.Lock(), 0, 0.0

    def __call__(self, system: str, user: str):
        got = self.inner(system, user)
        rec = {"key": links.key_of(system, user), "variant": "v1", "outcome": got.outcome,
               "answer": {"measures": got.measures, "evidence": got.evidence} if got.outcome == "ok" else None,
               "raw": got.raw, "usage": got.usage, "model": MODEL, "model_version": got.model_version,
               "backend": "vertex", "why": "store-replay",
               "answered_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        with self.lock:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            self.calls += 1
            self.usd += got.usd
        return got


def store(sets: list[str], open_test: bool, paid: bool, out: Path, cache: Path) -> None:
    """The linking job as it would have run live over a labelled set, then its store read through official.link (the
    served path) and scored beside the rules.

    A run at each report's arrival and at each time the record gains a measure (a live job runs every hour), and one
    at the "later" time. First asks are the experiment's (same text, so its cache answers); a re-ask is new text: with
    --paid Gemini answers it and the answer is added to `cache`, without it the report keeps its earlier answer and
    the count of what was left unasked is printed. Readings: "then" (each storyline as of its last report) and
    "later" (that plus 90 days, capped at the record's build: how a settlement reads links)."""
    import shutil
    import tempfile

    from trade_risk_api import config
    from trade_risk_api.v2 import link_store

    if set(sets) & set(TEST_SETS):
        if not open_test:
            sys.exit("test and test2 are read again here: pass --open-test (logged)")
        with OPENED.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"variant": "v1", "sets": sets, "model": MODEL, "floor": FLOOR, "top_k": TOP_K,
                                 "what": "store replay of trade_risk_api.v2.links" + (", paid" if paid else ""),
                                 "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}) + "\n")
    labels = le.labels()
    was = (config.LINKS_DIR, config.LINKS_CHECK_S)
    config.LINKS_CHECK_S = 0.0
    result = {}
    for set_ in sets:
        rows, data = rows_of((set_,)), le.record(set_=set_)
        folder = out / set_
        shutil.rmtree(folder, ignore_errors=True)
        reps = sorted({r["id"]: r for s in rows for r in s["reports"]}.values(), key=lambda r: _t(r["crawl_time"]))
        inner = _Saving(cache) if paid else None
        ask = links.Cached(cache, inner)
        times = sorted({_t(r["crawl_time"]) for r in reps})
        later = max(as_of_for(s, data, "later") for s in rows)
        born = {official.ts(m["timeline"][0]["at"]) for m in data["measures"] if m.get("timeline")}
        runs = sorted({*times, later, *(t + timedelta(minutes=1) for t in born if times[0] <= t < later)})
        tot = Counter()
        for at in runs:
            got = links.run([r for r in reps if _t(r["crawl_time"]) == at], data, at, folder, ask,
                            day_usd=3.0, max_calls=10 ** 9)
            tot.update({k: v for k, v in got.items() if k in ("linked", "about_none", "no_candidate", "invalid",
                                                              "failed", "waiting")})
        lines = link_store.read_all(folder)
        again = [x for x in lines if x["why"] == "record"]
        unasked = len(links.plan(links.remembered(folder, times[0].date()), lines, data, later))
        info = {"reports": len(reps), "runs": len(runs), "lines": dict(tot), "answers_from_cache": ask.hits,
                "calls_now": getattr(inner, "calls", 0), "usd_now": round(getattr(inner, "usd", 0.0), 4),
                "re_asks": len(again), "reports_re_asked": len({x["report"] for x in again}),
                "re_asks_left_unasked": unasked}
        for reading in ("then", "later"):
            res = {}
            for who in ("store", "rules"):
                config.LINKS_DIR = str(folder) if who == "store" else None
                link_store.STORE.reset()
                c, w = Counter(), Counter()
                for s in rows:
                    at = as_of_for(s, data, reading)
                    want = {m for m in le.gold(labels[s["storyline"]]) if le.visible(data, m, at)}
                    got = {k.measure_id for k in official.link(s["reports"], data, at)}
                    wt = float(s.get("weight") or 1.0)
                    for k, v in (("tp", len(got & want)), ("fp", len(got - want)), ("fn", len(want - got))):
                        c[k] += v
                        w[k] += wt * v
                res[who] = {"pairs_labelled": c["tp"] + c["fn"], "pairs_linked": c["tp"] + c["fp"],
                            **le._prf(c["tp"], c["fp"], c["fn"]), "weighted": le._prf(w["tp"], w["fp"], w["fn"])}
            info[reading] = res
        result[set_] = info
    config.LINKS_DIR, config.LINKS_CHECK_S = was
    link_store.STORE.reset()
    if out.name.startswith("links-store-") and out.parent == Path(tempfile.gettempdir()):
        shutil.rmtree(out, ignore_errors=True)
    print(json.dumps(result, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("what", choices=("shortlist", "missed", "run", "store"))
    ap.add_argument("--paid", action="store_true", help="store: ask Gemini for the re-asks the cache lacks")
    ap.add_argument("--out", help="store: where the replayed stores are written (default: a temporary folder)")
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
    elif a.what == "store":
        import tempfile

        out = Path(a.out) if a.out else Path(tempfile.mkdtemp(prefix="links-store-"))
        store(sets, a.open_test, a.paid, out, CACHE)
    else:
        run(sets, a.variant, a.open_test, a.errors, a.dry)


if __name__ == "__main__":
    main()
