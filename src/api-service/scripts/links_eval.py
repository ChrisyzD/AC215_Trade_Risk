"""Score the storyline linker (trade_risk_api.v2.official.link) against blind reference labels: which official
measures each storyline about a US measure is about (step 2 of docs/official-verification/PLAN.md).

    uv run python scripts/links_eval.py [--set tune,dev|test|test2|all] [--threshold X] [--sweep] [--errors] [--strata]
    uv run python scripts/links_eval.py sample STORIES RECORD      # draw the second round's storylines (done once)
    uv run python scripts/links_eval.py sample3 STORIES BEFORE AFTER DIFF    # the third round's reports (done once)
    uv run python scripts/links_eval.py change                     # the third round: links before and after, once
    uv run python scripts/links_eval.py prepare WORKDIR            # a labelling round: the storylines not yet labelled
    uv run python scripts/links_eval.py prepare WORKDIR --revise   # ... or the labelled ones a new guideline may change
    uv run python scripts/links_eval.py ingest WORKDIR             # check the answers and write them to labels.jsonl
    uv run python scripts/links_eval.py check                      # a hand check: 20 storylines' labels to CHECK.md

The set (tests/eval/links/): storylines holding a policy report with US among the implementers, from stretches of
layer-3 stories (README.md there); the official record as the labellers saw it (RECORDS: measures.json.gz, built
2026-12-02, for the first round; measures_20261205.json.gz for the second); and labels per report, made blind by
Claude Code subagents under GUIDELINE.md. A storyline's label is the union of its reports'. Five sets: tune, dev and
test are the first round, all read by now and so development data; dev2 and test2 are the second round (`sample`),
drawn from the backfill's fitting weeks by what the linker did with each storyline, for the rule on links that name
no law and no legal basis (PLAN_V2.md step 6). test2 is scored once the rule is fixed; its storylines carry the
weight of their stratum, and the weighted figures estimate the whole pool. test3 is the third round (`sample3`,
2026-12-12): every report whose links change when the record's duty rates are read by the tightened rule
(docs/official-verification/KNOWN_ISSUES.md, issue 1), labelled against the record built with that rule and scored
once over report links, before and after (`change`).

Two readings, both at the storyline level, over (storyline, measure) pairs:
- later: the linker run as of the storyline's last report plus 90 days (capped at the record's build time), against
  every labelled measure. This is how settlement uses it (step 3): has an official document appeared since?
- then: the linker run as of the storyline's last report, against the labelled measures that had a document by then.
  This is the card's reading on the day.
Each with precision, recall and F1 over pairs; how often the storyline's news-only verdict (no link) is right; and,
with --errors, the pairs it got wrong.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from trade_risk_api import config
from trade_risk_api.v2 import official

# This script, and those that load it (links_explore, links_llm, verify_eval), measure the rule linker: official.link
# must not read a store of answers a developer's .env points to (v2/link_store.py)
config.LINKS_DIR = None

EVAL = Path(__file__).resolve().parents[1] / "tests" / "eval" / "links"
RECORDS = {"dev2": "measures_20261205.json.gz", "test2": "measures_20261205.json.gz",     # others: measures.json.gz
           "test3": "measures_20261210_rates.json.gz"}
BEFORE = {"test3": "measures_20261210.json.gz"}       # the same build before the change the third round measures
NONE_REASONS = ("not_in_record", "not_yet_official", "no_specific_measure")
BATCH_REPORTS = 90        # reports per labelling batch; a larger storyline is a batch of its own


def read(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


_RECORDS: dict[Path, dict] = {}


def record(path: Path | None = None, set_: str | None = None) -> dict:
    """The record a set's labellers saw (the first round's when no set is named), read once."""
    p = path or EVAL / RECORDS.get(set_ or "", "measures.json.gz")
    if p not in _RECORDS:
        opener = gzip.open if p.suffix == ".gz" else open
        with opener(p, "rt", encoding="utf-8") as fh:
            _RECORDS[p] = official.prepare(json.load(fh))
    return _RECORDS[p]


def _t(r: dict) -> datetime:
    return datetime.fromisoformat(str(r["crawl_time"]).replace(" ", "T").replace("Z", "+00:00"))


# --- the labellers' workdir -------------------------------------------------------------------------------------------

INSTRUCTIONS = """# Task

Label the storylines in your input file with the official measures each report is about, following guideline.md.
The official record is in measures.txt.

Read every report yourself and decide. Do not write or run code, and do not use keyword lists or any other mechanical
rule. Do not look anything up on the web, and do not open any file other than guideline.md, measures.txt, this file and
your input file. Searching measures.txt for a word (a product, a country, a legal basis) is fine.

Write your answer to the output file named in your task, one JSON line per storyline of your input, in input order,
as guideline.md shows. List every report id of a storyline, each with its list, even when the list is empty. Use
measure ids exactly as measures.txt writes them, without the brackets.
"""


def _day(s: str | None) -> str:
    return (s or "")[:10] or "-"


def measures_text(data: dict) -> str:
    """The record as a labeller reads it: one block per measure, the latest first; an AD/CVD case on one line."""
    out = [f"# The official record of US trade measures, as built {data.get('as_of', '')[:16]} UTC",
           "", "Each measure: [id] legal basis | countries | title; its dates; the titles of its documents, oldest "
           "first. 'all partners' means it applies to imports from every country.", ""]
    adcvd: list[str] = []
    for m in data["measures"]:
        cs = ", ".join(m["countries"]) or ("all partners" if m["all_partners"] else "-")
        dates = (f"first document {_day(m['first_seen_at'])}; decided {_day(m.get('passed_at'))}; "
                 f"effective {_day(m.get('effective_at'))}; ended {_day(m.get('ended_at'))}; stage now {m['stage']}"
                 f"{' (ended)' if m['status'] == 'ended' else ''}")
        if m["instrument"] == "adcvd":
            adcvd.append(f"[{m['measure_id']}] {cs} | {m['title']} | {dates}")
            continue
        docs = [e for e in m["timeline"] if e["source"] != "derived"]
        seen, lines = set(), []
        for e in docs:
            key = e["title"].lower()[:90]
            if key in seen:
                continue
            seen.add(key)
            lines.append(f"    {e['date']} {e['source_label']}: {e['title'][:200]}")
        cut = len(lines) - 12
        lines = lines[:6] + [f"    ... {cut} more documents ..."] + lines[-6:] if cut > 0 else lines
        rates = sorted({*(m.get("rates") or []), *(m.get("rates_shared") or [])})
        out += [f"[{m['measure_id']}] {m['instrument_label']} | {cs} | {m['title']}",
                f"    {dates}" + (f"; product: {m['product']}" if m.get("product") else "") +
                (f"; duty rates in its documents: {', '.join(f'{r:g}%' for r in rates)}" if rates else ""), *lines, ""]
    return "\n".join(out + ["", "# Antidumping and countervailing duty cases (one per product, country and kind)", "",
                            *adcvd, ""])


def storyline_text(s: dict, previous: dict | None = None) -> str:
    """A storyline as a labeller reads it. `previous`: its earlier label, shown report by report in a revision."""
    reps = s["reports"]
    out = [f"=== STORYLINE {s['storyline']} ({len(reps)} reports, {_day(str(reps[0]['crawl_time']))} to "
           f"{_day(str(reps[-1]['crawl_time']))}; last report {str(reps[-1]['crawl_time'])[:16]} UTC)"]
    for r in reps:
        out.append(f"[{r['id']}] {str(r['crawl_time'])[:16]} | {r['source']} | {r['title']}")
        out.append(f"    url: {r['url']}")
        if r.get("summary"):
            out.append(f"    summary: {r['summary']}")
        if r.get("category") == "policy":
            f = [("by", ", ".join(r.get("implementers") or [])), ("on", ", ".join(r.get("affected") or [])),
                 ("kind", r.get("instrument")), ("stage", r.get("stage")), ("goods", r.get("products")),
                 ("HS", ", ".join(r.get("hs_codes") or [])), ("date", r.get("effective_date")),
                 ("measure", r.get("measure_name"))]
            out.append("    model's reading: " + "; ".join(f"{k} {v}" for k, v in f if v))
        else:
            out.append(f"    model's reading: {r.get('category')} ({r.get('label')})")
        if previous is not None:
            out.append("    previous label: " + (", ".join(previous["reports"].get(r["id"]) or []) or "none"))
    if previous is not None and previous.get("note"):
        out.append(f"previous labeller's note: {previous['note']}")
    return "\n".join(out)


def batches(rows: list[dict]) -> list[list[dict]]:
    """Storylines in batches of about BATCH_REPORTS reports, the sets apart."""
    out: list[list[dict]] = []
    for part in dict.fromkeys(s["set"] for s in rows):
        cur, n = [], 0
        for s in (s for s in rows if s["set"] == part):
            k = len(s["reports"])
            if cur and n + k > BATCH_REPORTS:
                out.append(cur)
                cur, n = [], 0
            cur.append(s)
            n += k
        if cur:
            out.append(cur)
    return out


REVISE = """
# This is a revision

The storylines in your input were labelled before, under an earlier and looser guideline. Each report shows its
previous label. Label them again under guideline.md as it now stands: keep a previous link only if the report itself
carries the evidence the guideline asks for; drop a link that rested on timing or context; add a link only where the
report itself carries that evidence. Decide report by report; the previous label is a starting point, not an answer.
"""


def labels() -> dict[str, dict]:
    p = EVAL / "labels.jsonl"
    return {a["storyline"]: a for a in read(p)} if p.exists() else {}


def to_revise(a: dict) -> bool:
    """A label a stricter guideline may change: it links something, it was unsure, or it found no single measure."""
    return bool(gold(a) or a["unsure"] or a["none"] == "no_specific_measure")


def prepare(workdir: Path, revise: bool = False) -> None:
    """A labelling round's workdir: the storylines not yet labelled, or (revise) the labelled ones to label again."""
    have = labels()
    rows = [s for s in read(EVAL / "storylines.jsonl")
            if (s["storyline"] in have and to_revise(have[s["storyline"]]) if revise else s["storyline"] not in have)]
    files = {RECORDS.get(s["set"], "measures.json.gz") for s in rows}
    if len(files) > 1:
        sys.exit(f"the storylines to label were drawn against different records: {sorted(files)}")
    data = record(set_=rows[0]["set"] if rows else None)
    guide = (EVAL / "GUIDELINE.md").read_text(encoding="utf-8")
    part = guide.split("<!-- labellers: from here -->")[1].split("<!-- labellers: to here -->")[0].strip()
    (workdir / "in").mkdir(parents=True, exist_ok=True)
    (workdir / "out").mkdir(exist_ok=True)
    (workdir / "guideline.md").write_text(part + "\n", encoding="utf-8")
    (workdir / "instructions.md").write_text(INSTRUCTIONS + (REVISE if revise else ""), encoding="utf-8")
    (workdir / "measures.txt").write_text(measures_text(data), encoding="utf-8")
    plan = []
    for i, b in enumerate(batches(rows), 1):
        name = f"{'r' if revise else 'b'}{i:02d}"
        text = "\n\n".join(storyline_text(s, have[s["storyline"]] if revise else None) for s in b)
        (workdir / "in" / f"{name}.txt").write_text(text + "\n", encoding="utf-8")
        plan.append({"batch": name, "set": b[0]["set"], "storylines": [s["storyline"] for s in b],
                     "reports": sum(len(s["reports"]) for s in b)})
    (workdir / "batches.json").write_text(json.dumps({"revise": revise, "batches": plan}, indent=1), encoding="utf-8")
    for p in plan:
        print(f"{p['batch']}  {p['set']:4}  {len(p['storylines']):3} storylines  {p['reports']:4} reports")


def check(answer: dict, s: dict, ids: set[str]) -> list[str]:
    """What is wrong with one labeller line, if anything."""
    bad = []
    want = {r["id"] for r in s["reports"]}
    got = answer.get("reports") or {}
    if set(got) != want:
        bad.append(f"report ids differ: missing {sorted(want - set(got))[:3]}, extra {sorted(set(got) - want)[:3]}")
    unknown = sorted({m for v in got.values() for m in v} - ids)
    if unknown:
        bad.append(f"unknown measure ids {unknown[:3]}")
    empty = not any(got.values())
    if empty and answer.get("none") not in NONE_REASONS:
        bad.append(f"no measure and no reason: none={answer.get('none')!r}")
    if not empty and answer.get("none") is not None:
        bad.append("measures listed and a none reason given")
    return bad


def ingest(workdir: Path) -> None:
    """Check a round's answers and write them to labels.jsonl: new storylines are added; a revision replaces the
    labels it covers, after the labels as they were are kept in labels_v<n>.jsonl. Nothing is written unless every
    answer passes."""
    rows = {s["storyline"]: s for s in read(EVAL / "storylines.jsonl")}
    plan = json.loads((workdir / "batches.json").read_text())
    revise = plan["revise"]
    have = labels()
    out, problems = {}, []
    for b in plan["batches"]:
        p = workdir / "out" / f"{b['batch']}.jsonl"
        got = {a["storyline"]: a for a in read(p)} if p.exists() else {}
        for sid in b["storylines"]:
            a = got.get(sid)
            if a is None:
                problems.append(f"{b['batch']} {sid}: no answer")
                continue
            if (sid in have) != revise:
                problems.append(f"{b['batch']} {sid}: {'not labelled before' if revise else 'already labelled'}")
            ids = {m["measure_id"] for m in record(set_=rows[sid]["set"])["measures"]}
            for msg in check(a, rows[sid], ids):
                problems.append(f"{b['batch']} {sid}: {msg}")
            out[sid] = {"storyline": sid, "batch": b["batch"], "reports": a.get("reports") or {},
                        "none": a.get("none"), "unsure": a.get("unsure") or [], "note": a.get("note") or ""}
    if problems:
        print("\n".join(problems))
        sys.exit(f"{len(problems)} problems; nothing written")
    target = EVAL / "labels.jsonl"
    if revise:
        n = 1 + len(list(EVAL.glob("labels_v*.jsonl")))
        (EVAL / f"labels_v{n}.jsonl").write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
    merged = {**have, **out}
    with target.open("w", encoding="utf-8") as fh:
        for sid in rows:                      # the order of storylines.jsonl
            if sid in merged:
                fh.write(json.dumps(merged[sid], ensure_ascii=False) + "\n")
    print(f"{'revised' if revise else 'added'} {len(out)} storylines' labels in {target} ({len(merged)} in all)")


CHECK_N = 20


def check_sheet(n: int = CHECK_N, seed: int = 20261202) -> None:
    """The plan's hand check: n storylines' labels for a person to read and mark (tests/eval/links/CHECK.md). The ones
    the labeller marked unsure come first, then storylines with a measure and storylines with none, drawn at random."""
    import random
    rows = {s["storyline"]: s for s in read(EVAL / "storylines.jsonl")}
    labels = read(EVAL / "labels.jsonl")
    rnd = random.Random(seed)
    unsure = [a for a in labels if a["unsure"]]
    linked = [a for a in labels if gold(a) and not a["unsure"]]
    bare = [a for a in labels if not gold(a) and not a["unsure"]]
    for xs in (unsure, linked, bare):
        rnd.shuffle(xs)
    pick = unsure[:n // 2]
    rest = n - len(pick)
    pick += linked[:rest // 2] + bare[:rest - rest // 2]
    pick = pick[:n]
    out = ["# Hand check of the linking labels", "",
           f"{len(pick)} storylines of `labels.jsonl`, for a person to check against the record (PLAN.md step 2): the "
           "labeller's unsure ones first, then some with a measure and some with none, drawn at random (seed "
           f"{seed}). For each, write **agree** or **disagree** and, if you disagree, what the label should be.", ""]
    for i, a in enumerate(pick, 1):
        s = rows[a["storyline"]]
        data = record(set_=s["set"])
        title = lambda m: (data["by_id"].get(m) or {}).get("title", "?")
        out += [f"## {i}. {a['storyline']} ({s['dataset']}, {len(s['reports'])} reports)", ""]
        for r in s["reports"][:12]:
            ms = a["reports"].get(r["id"]) or []
            out.append(f"- {str(r['crawl_time'])[:16]} [{r['title']}]({r['url']})" +
                       (f" → {'; '.join(f'`{m}` {title(m)[:90]}' for m in ms)}" if ms else ""))
        if len(s["reports"]) > 12:
            more = [m for r in s["reports"][12:] for m in a["reports"].get(r["id"]) or []]
            out.append(f"- ... {len(s['reports']) - 12} more reports, {len(more)} links among them")
        out += ["", f"Label: {', '.join(f'`{m}`' for m in sorted(gold(a))) or 'none (' + str(a['none']) + ')'}",
                f"Unsure: {', '.join(f'`{m}`' for m in a['unsure']) or '-'}", f"Labeller's note: {a['note'] or '-'}", "",
                "Verdict: ", ""]
    (EVAL / "CHECK.md").write_text("\n".join(out), encoding="utf-8")
    print(f"wrote {EVAL / 'CHECK.md'}: {len(pick)} storylines")


# --- scoring ----------------------------------------------------------------------------------------------------------

def gold(label: dict) -> set[str]:
    return {m for v in label["reports"].values() for m in v}


def visible(data: dict, mid: str, as_of: datetime) -> bool:
    m = data["by_id"].get(mid)
    return bool(m) and official.view(m, as_of) is not None


def _prf(tp: float, fp: float, fn: float) -> dict:
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0}


def score(set_: str, threshold: float | None, errors: bool, strata: bool = False) -> dict:
    """Both readings over the labelled storylines of the named sets, each against the record its labellers saw. Where
    storylines carry a weight (test2: how many of the pool one drawn storyline stands for), `weighted` gives the same
    figures with each storyline's pairs counted that many times; `strata` adds the plain figures per stratum."""
    rows = {s["storyline"]: s for s in read(EVAL / "storylines.jsonl")}
    labels = {a["storyline"]: a for a in read(EVAL / "labels.jsonl")}     # noqa: F811 (the labels, by storyline)
    out = {}
    for reading in ("later", "then"):
        n = Counter()                         # (stratum, what) -> count; stratum None is everything
        wn = Counter()                        # the same, weighted
        wrong = []
        for sid, s in rows.items():
            if set_ != "all" and s["set"] not in set_.split(",") or sid not in labels:
                continue
            data = record(set_=s["set"])
            built = datetime.fromisoformat(data["as_of"])
            last = max(_t(r) for r in s["reports"])
            as_of = min(last + timedelta(days=90), built) if reading == "later" else last
            want = {m for m in gold(labels[sid]) if visible(data, m, as_of)}
            got = {x.measure_id for x in official.link(s["reports"], data, as_of, threshold=threshold)}
            w = float(s.get("weight") or 1.0)
            for part in (None, s.get("stratum")) if strata and s.get("stratum") else (None,):
                for what, k in (("tp", len(got & want)), ("fp", len(got - want)), ("fn", len(want - got)), ("n", 1),
                                ("right", int(bool(got) == bool(want))), ("linked_but_none", int(bool(got) and not want)),
                                ("none_but_labelled", int(bool(want) and not got))):
                    n[part, what] += k
                    wn[part, what] += w * k
            if errors:
                wrong += [(sid, "extra", m) for m in sorted(got - want)] + [(sid, "missed", m) for m in sorted(want - got)]

        def figures(c: Counter, part: str | None) -> dict:
            tp, fp, fn, k = c[part, "tp"], c[part, "fp"], c[part, "fn"], c[part, "n"]
            return {"storylines": round(k, 1), "pairs_labelled": round(tp + fn, 1), "pairs_linked": round(tp + fp, 1),
                    "tp": round(tp, 1), **_prf(tp, fp, fn),
                    "news_only_right": round(c[part, "right"] / k, 3) if k else None,
                    "linked_but_none": round(c[part, "linked_but_none"], 1),
                    "none_but_labelled": round(c[part, "none_but_labelled"], 1)}

        out[reading] = figures(n, None)
        if wn[None, "n"] != n[None, "n"]:
            out[reading]["weighted"] = figures(wn, None)
        if strata:
            out[reading]["strata"] = {part: figures(n, part) for part in dict.fromkeys(k[0] for k in n) if part}
        if errors:
            out[reading]["errors"] = wrong
    return out


# --- the second round's storylines (PLAN_V2.md step 6) -----------------------------------------------------------------

UNTIL = "2026-08-02"       # the backfill's fitting weeks end here; the news model's sealed test period starts after
SEED = 20261205
REPORT_FIELDS = ("id", "crawl_time", "available_at", "title", "source", "url", "category", "label", "summary", "sectors",
                 "countries", "implementers", "affected", "instrument", "direction", "stage", "products", "hs_codes",
                 "effective_date", "measure_name", "announced_rate", "disruption_type", "place", "chokepoint")
# how many storylines of each stratum go to each set; a stratum is what the linker did with the storyline before
# the rule changed: no link; every link names a law or a legal basis; a link names neither but shares an HS heading
# or a word of the measure's documents beyond the goods; a link rests on a country, goods' words, a rate or a date
DRAW = {"test2": {"unlinked": 15, "named": 15, "supported": 10, "weak": 20}, "dev2": {"weak": 20}}


def stratum(hits: list) -> str:
    def named(h) -> bool:
        return bool(h.x.get("law") or h.x.get("basis_named"))

    def supported(h) -> bool:
        return any(h.x.get(k) for k in ("hs", "hs_shared", "words_own", "words_other", "words_summary"))

    if not hits:
        return "unlinked"
    if any(not named(h) and not supported(h) for h in hits):
        return "weak"
    return "named" if all(named(h) for h in hits) else "supported"


def sample(stories: Path, record_path: Path) -> None:
    """Draw the second round's storylines and add them to storylines.jsonl, with the record to label them against.

    The pool: the backfill's fitting weeks (stories seen by UNTIL; later ones are dropped on read), each week's
    stories grouped as the product groups its feed at the end of that Sunday (replay.feed over 7 days, then
    storylines.build), keeping the storylines of at most 100 reports that hold a report about a US measure. Each is
    put in a stratum by the links the linker gives it as of its last report plus 90 days, with the weak-link rule off
    (the linker as it was before step 6), and DRAW storylines of each stratum are drawn at random (SEED). A test2
    storyline's weight is how many of the pool it stands for. Run once, on 2026-12-05; the rows it wrote are the set."""
    import random
    from datetime import date

    from trade_risk_api.v2 import forecast, replay, storylines

    until = date.fromisoformat(UNTIL)
    rows = [r for r in forecast._jsonl(stories) if "meta" not in r and replay.day_of(r) <= until]
    days = replay.by_day(rows)
    opener = gzip.open if record_path.suffix == ".gz" else open
    with opener(record_path, "rb") as fh:
        raw = fh.read()
    data = official.prepare(json.loads(raw))
    built = datetime.fromisoformat(data["as_of"])
    name = f"measures_{built:%Y%m%d}.json.gz"
    if set(RECORDS.values()) != {name}:
        sys.exit(f"RECORDS names {sorted(set(RECORDS.values()))}, this record is {name}")
    have = {s["storyline"] for s in read(EVAL / "storylines.jsonl")}
    if any(s["set"] in DRAW for s in read(EVAL / "storylines.jsonl")):
        sys.exit("the second round's storylines are already in storylines.jsonl")
    was = dict(official.OPT)
    official.OPT["weak"] = False
    pool: dict[str, list[dict]] = {}
    sunday = min(days) + timedelta(days=6 - min(days).weekday())
    while sunday <= until:
        lines = storylines.build(replay.feed(days, sunday, 7))
        for i, evs in enumerate(lines.lines):
            reps = sorted((m for j in evs for m in lines.events[j].members), key=lambda m: (str(m["crawl_time"]), m["id"]))
            if len(reps) > 100 or not any(official.about_us(r) for r in reps):
                continue
            as_of = min(max(_t(r) for r in reps) + timedelta(days=90), built)
            hits = [h for r in reps for h in official.link_report(r, data, as_of)]
            sid = lines.summary(i)["id"]
            if sid in have:
                continue
            pool.setdefault(stratum(hits), []).append(
                {"storyline": sid, "dataset": f"backfill-week-{sunday:%Y%m%d}",
                 "reports": [{k: r.get(k) for k in REPORT_FIELDS} for r in reps]})
        sunday += timedelta(days=7)
    official.OPT.clear()
    official.OPT.update(was)
    rnd = random.Random(SEED)
    out = []
    for part in sorted(pool):
        xs = sorted(pool[part], key=lambda s: s["storyline"])
        rnd.shuffle(xs)
        at = 0
        for set_, want in DRAW.items():
            k = want.get(part, 0)
            for s in xs[at:at + k]:
                out.append({"storyline": s["storyline"], "dataset": s["dataset"], "set": set_, "stratum": part,
                            **({"weight": round(len(xs) / k, 3)} if set_ == "test2" else {}), "reports": s["reports"]})
            at += k
        print(f"{part:10} pool {len(xs):4} storylines, {sum(len(s['reports']) for s in xs):5} reports; drawn {at}")
    rnd.shuffle(out)
    out.sort(key=lambda s: list(DRAW).index(s["set"]))           # the sets apart, the strata mixed within each
    with (EVAL / "storylines.jsonl").open("a", encoding="utf-8") as fh:
        for s in out:
            fh.write(json.dumps(s, ensure_ascii=False, default=str) + "\n")
    with gzip.GzipFile(EVAL / name, "wb", mtime=0) as fh:        # the record as built, byte for byte
        fh.write(raw)
    for set_ in DRAW:
        got = [s for s in out if s["set"] == set_]
        print(f"{set_}: {len(got)} storylines, {sum(len(s['reports']) for s in got)} reports")


# --- the third round: what a change of the record does to the links (KNOWN_ISSUES.md, issue 1) -------------------------

UNTIL3 = "2026-09-06"      # the backfill's last day. Step 6's test period (from 2026-08-03) was opened on 2026-12-09
PART3 = 30                 # reports in one part of a storyline, as a labeller reads it


def sample3(stories: Path, before: Path, after: Path, diff_dir: Path) -> None:
    """Draw the third round's reports and add them to storylines.jsonl, with the two records they are scored against.

    The change: the same build of the official record before and after a change of what its rules read (the duty
    rates), the linker untouched. `scripts/links_diff.py` linked every backfilled report against both, each as of the
    end of its own day, and wrote the links that go and come to `diff_dir`. The set is every report with a changed
    link that no earlier set holds: a census, with no draw and no weights. The plan asked for whole storylines of at
    most 100 reports; 259 of the 271 changed links sit in weekly storylines of 192 to 2,320 reports, so the unit is
    the report. A labeller reads them in parts of at most PART3 reports of one weekly storyline (grouped as the
    product groups its feed at the end of that Sunday), in time order, and is told nothing of what the linker did.
    Run once, on 2026-12-12; the rows it wrote are the set."""
    from datetime import date

    from trade_risk_api.v2 import forecast, replay, storylines

    changed = {x["report"] for name in ("links_gone.jsonl", "links_come.jsonl") for x in read(diff_dir / name)}
    until = date.fromisoformat(UNTIL3)
    rows = [r for r in forecast._jsonl(stories) if "meta" not in r and replay.day_of(r) <= until]
    days = replay.by_day(rows)
    have = read(EVAL / "storylines.jsonl")
    if any(s["set"] == "test3" for s in have):
        sys.exit("the third round's reports are already in storylines.jsonl")
    labelled = {r["id"] for s in have for r in s["reports"]}
    raw = {}
    for name, path in ((BEFORE["test3"], before), (RECORDS["test3"], after)):
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rb") as fh:
            raw[name] = fh.read()
    a, b = (json.loads(x) for x in raw.values())
    if [m["measure_id"] for m in a["measures"]] != [m["measure_id"] for m in b["measures"]] or a["as_of"] != b["as_of"]:
        sys.exit("the two records are not the same build: other measures, or as of another time")
    out, seen = [], set()
    sunday = min(days) + timedelta(days=6 - min(days).weekday())
    while sunday <= until:
        lines = storylines.build(replay.feed(days, sunday, 7))
        for i, evs in enumerate(lines.lines):
            reps = sorted((m for j in evs for m in lines.events[j].members), key=lambda m: (str(m["crawl_time"]), m["id"]))
            mine = [r for r in reps if r["id"] in changed and r["id"] not in labelled and r["id"] not in seen]
            seen |= {r["id"] for r in mine}
            sid = lines.summary(i)["id"]
            for k in range(0, len(mine), PART3):
                out.append({"storyline": f"{sid}~{k // PART3 + 1}", "dataset": f"backfill-week-{sunday:%Y%m%d}",
                            "set": "test3", "of": sid, "of_reports": len(reps),
                            "reports": [{f: r.get(f) for f in REPORT_FIELDS} for r in mine[k:k + PART3]]})
        sunday += timedelta(days=7)
    with (EVAL / "storylines.jsonl").open("a", encoding="utf-8") as fh:
        for s in out:
            fh.write(json.dumps(s, ensure_ascii=False, default=str) + "\n")
    for name, data in raw.items():
        with gzip.GzipFile(EVAL / name, "wb", mtime=0) as fh:        # the records as built, byte for byte
            fh.write(data)
    print(f"test3: {len(seen)} reports with a changed link in {len(out)} parts of {len({s['of'] for s in out})} weekly "
          f"storylines; {len(changed & labelled)} more are in an earlier set and left out; "
          f"{len(changed - labelled - seen)} not found in the stories")


def change(set_: str = "test3", errors: bool = False) -> dict:
    """The third round's score: the links of each labelled report under the record before the change and after it,
    each as of the end of the report's own day (as links_diff.py counted them), against its label.

    Over report links, before and after: right, wrong, missed, precision and recall. The links that changed: those
    gone that the label does not hold (wrong ones removed) and that it holds (right ones removed), and the same for
    those that came. The rule, fixed on 2026-12-12 before the labels were read: the change is served if right links
    added plus wrong links removed exceed right links removed plus wrong links added, and precision does not fall."""
    rows = [s for s in read(EVAL / "storylines.jsonl") if s["set"] == set_]
    labelled = labels()
    after, before = record(set_=set_), record(EVAL / BEFORE[set_])
    n = Counter()
    listed = []
    for s in rows:
        a = labelled.get(s["storyline"])
        if a is None:
            continue
        unsure = set(a.get("unsure") or [])
        for r in s["reports"]:
            t = _t(r)
            as_of = datetime(t.year, t.month, t.day, 23, 59, 59, tzinfo=t.tzinfo)
            want = {m for m in a["reports"].get(r["id"]) or [] if visible(after, m, as_of)}
            got = {name: {h.view.id for h in official.link_report(r, data, as_of)}
                   for name, data in (("before", before), ("after", after))}
            n["reports"] += 1
            for name, g in got.items():
                n[name, "tp"] += len(g & want)
                n[name, "fp"] += len(g - want)
                n[name, "fn"] += len(want - g)
            for what, ms in (("gone", got["before"] - got["after"]), ("come", got["after"] - got["before"])):
                for m in sorted(ms):
                    right = m in want
                    n[what, "right" if right else "wrong"] += 1
                    n[what, "unsure"] += m in unsure
                    listed.append({"report": r["id"], "title": r.get("title"), "measure": m, "link": what,
                                   "label": "right" if right else "wrong", "unsure": m in unsure})
    better = n["come", "right"] + n["gone", "wrong"]
    worse = n["gone", "right"] + n["come", "wrong"]
    out = {"set": set_, "reports": n["reports"],
           **{name: {"links": n[name, "tp"] + n[name, "fp"], "right": n[name, "tp"], "wrong": n[name, "fp"],
                     "missed": n[name, "fn"], **_prf(n[name, "tp"], n[name, "fp"], n[name, "fn"])}
              for name in ("before", "after")},
           "gone": {"wrong_removed": n["gone", "wrong"], "right_removed": n["gone", "right"], "unsure": n["gone", "unsure"]},
           "come": {"right_added": n["come", "right"], "wrong_added": n["come", "wrong"], "unsure": n["come", "unsure"]},
           "better": better, "worse": worse}
    out["rule"] = {"1. right added plus wrong removed exceed right removed plus wrong added": better > worse,
                   "2. precision does not fall": out["after"]["precision"] >= out["before"]["precision"]}
    out["served"] = all(out["rule"].values())
    if errors:
        out["links"] = listed
    return out


def main() -> None:
    if len(sys.argv) > 5 and sys.argv[1] == "sample3":
        sample3(*(Path(x) for x in sys.argv[2:6]))
        return
    if len(sys.argv) > 1 and sys.argv[1] == "change":
        print(json.dumps(change(errors="--errors" in sys.argv[2:]), indent=1, ensure_ascii=False))
        return
    if len(sys.argv) > 2 and sys.argv[1] == "prepare":
        prepare(Path(sys.argv[2]), revise="--revise" in sys.argv[3:])
        return
    if len(sys.argv) > 3 and sys.argv[1] == "sample":
        sample(Path(sys.argv[2]), Path(sys.argv[3]))
        return
    if len(sys.argv) > 2 and sys.argv[1] == "ingest":
        ingest(Path(sys.argv[2]))
        return
    if len(sys.argv) > 1 and sys.argv[1] == "check":
        check_sheet()
        return
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--set", default="tune,dev", help="tune, dev, test, dev2, test2, test3, several with commas, or "
                    "all (test3 is scored by `change`; here it is read as storylines, against the record after)")
    ap.add_argument("--threshold", type=float, default=None, help="default: official.THRESHOLD")
    ap.add_argument("--sweep", action="store_true", help="precision, recall and F1 over thresholds 2 to 9")
    ap.add_argument("--errors", action="store_true")
    ap.add_argument("--strata", action="store_true", help="also per stratum (the second round's sets)")
    a = ap.parse_args()
    if a.sweep:
        print("threshold  later: P     R     F1   |  then: P     R     F1")
        for i in range(15):
            th = 2.0 + 0.5 * i
            r = score(a.set, th, False)
            print(f"{th:8.1f}        {r['later']['precision']:.3f} {r['later']['recall']:.3f} {r['later']['f1']:.3f} |"
                  f"        {r['then']['precision']:.3f} {r['then']['recall']:.3f} {r['then']['f1']:.3f}")
        return
    res = score(a.set, a.threshold, a.errors, a.strata)
    print(json.dumps({"set": a.set, "threshold": a.threshold if a.threshold is not None else official.THRESHOLD,
                      **res}, indent=1))


if __name__ == "__main__":
    main()
