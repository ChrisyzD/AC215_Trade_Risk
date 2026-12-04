"""Score the storyline linker (trade_risk_api.v2.official.link) against blind reference labels: which official
measures each storyline about a US measure is about (step 2 of docs/official-verification/PLAN.md).

    uv run python scripts/links_eval.py [--set tune,dev|test|all] [--threshold X] [--sweep] [--errors]
    uv run python scripts/links_eval.py prepare WORKDIR            # a labelling round: the storylines not yet labelled
    uv run python scripts/links_eval.py prepare WORKDIR --revise   # ... or the labelled ones a new guideline may change
    uv run python scripts/links_eval.py ingest WORKDIR             # check the answers and write them to labels.jsonl
    uv run python scripts/links_eval.py check                      # a hand check: 20 storylines' labels to CHECK.md

The set (tests/eval/links/): storylines holding a policy report with US among the implementers, from stretches of
layer-3 stories (README.md there), whatever the linker says about them; the official record as built on 2026-12-02
(measures.json.gz); and labels per report, made blind by Claude Code subagents under GUIDELINE.md. A storyline's
label is the union of its reports'. Three sets: tune and dev are for developing the linker (dev was the first test
set and has been read); test is scored once the linker is fixed.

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

from trade_risk_api.v2 import official

EVAL = Path(__file__).resolve().parents[1] / "tests" / "eval" / "links"
NONE_REASONS = ("not_in_record", "not_yet_official", "no_specific_measure")
BATCH_REPORTS = 90        # reports per labelling batch; a larger storyline is a batch of its own


def read(p: Path) -> list[dict]:
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def record(path: Path | None = None) -> dict:
    p = path or EVAL / "measures.json.gz"
    opener = gzip.open if p.suffix == ".gz" else open
    with opener(p, "rt", encoding="utf-8") as fh:
        return official.prepare(json.load(fh))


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
    data = record()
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
    ids = {m["measure_id"] for m in record()["measures"]}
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
    data = record()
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


def score(set_: str, threshold: float | None, errors: bool, data: dict | None = None) -> dict:
    data = data or record()
    built = datetime.fromisoformat(data["as_of"])
    rows = {s["storyline"]: s for s in read(EVAL / "storylines.jsonl")}
    labels = {a["storyline"]: a for a in read(EVAL / "labels.jsonl")}     # noqa: F811 (the labels, by storyline)
    out = {}
    for reading in ("later", "then"):
        tp = fp = fn = 0
        verdict = Counter()
        wrong = []
        for sid, s in rows.items():
            if set_ != "all" and s["set"] not in set_.split(",") or sid not in labels:
                continue
            last = max(_t(r) for r in s["reports"])
            as_of = min(last + timedelta(days=90), built) if reading == "later" else last
            want = {m for m in gold(labels[sid]) if visible(data, m, as_of)}
            got = {x.measure_id for x in official.link(s["reports"], data, as_of, threshold=threshold)}
            tp += len(got & want)
            fp += len(got - want)
            fn += len(want - got)
            verdict[(bool(got), bool(want))] += 1
            if errors:
                wrong += [(sid, "extra", m) for m in sorted(got - want)] + [(sid, "missed", m) for m in sorted(want - got)]
        p = tp / (tp + fp) if tp + fp else 1.0
        r = tp / (tp + fn) if tp + fn else 1.0
        n = sum(verdict.values())
        out[reading] = {"storylines": n, "pairs_labelled": tp + fn, "pairs_linked": tp + fp, "tp": tp,
                        "precision": round(p, 3), "recall": round(r, 3),
                        "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0,
                        "news_only_right": round((verdict[(False, False)] + verdict[(True, True)]) / n, 3) if n else None,
                        "linked_but_none": verdict[(True, False)], "none_but_labelled": verdict[(False, True)]}
        if errors:
            out[reading]["errors"] = wrong
    return out


def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] == "prepare":
        prepare(Path(sys.argv[2]), revise="--revise" in sys.argv[3:])
        return
    if len(sys.argv) > 2 and sys.argv[1] == "ingest":
        ingest(Path(sys.argv[2]))
        return
    if len(sys.argv) > 1 and sys.argv[1] == "check":
        check_sheet()
        return
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--set", default="tune,dev", help="tune, dev, test, several with commas, or all")
    ap.add_argument("--threshold", type=float, default=None, help="default: official.THRESHOLD")
    ap.add_argument("--sweep", action="store_true", help="precision, recall and F1 over thresholds 2 to 9")
    ap.add_argument("--errors", action="store_true")
    a = ap.parse_args()
    if a.sweep:
        data = record()
        print("threshold  later: P     R     F1   |  then: P     R     F1")
        for i in range(15):
            th = 2.0 + 0.5 * i
            r = score(a.set, th, False, data)
            print(f"{th:8.1f}        {r['later']['precision']:.3f} {r['later']['recall']:.3f} {r['later']['f1']:.3f} |"
                  f"        {r['then']['precision']:.3f} {r['then']['recall']:.3f} {r['then']['f1']:.3f}")
        return
    res = score(a.set, a.threshold, a.errors)
    print(json.dumps({"set": a.set, "threshold": a.threshold if a.threshold is not None else official.THRESHOLD,
                      **res}, indent=1))


if __name__ == "__main__":
    main()
