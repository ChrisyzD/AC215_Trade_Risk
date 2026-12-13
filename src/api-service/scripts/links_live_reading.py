"""A blind reading of the stored links on the live feed (docs/official-verification/PLAN_LINKS.md, step 5): what the
linking job (trade_risk_api.v2.links) answered for the reports of its first days, read again by labellers who see
none of its answers.

    uv run python scripts/links_live_reading.py prepare --lines FILE_OR_DIR --reports FILE_OR_DIR --record DIR \\
        --sample SHEET --out WORKDIR [--none 40] [--no-candidate 20] [--batches 3] [--seed N]
    uv run python scripts/links_live_reading.py score WORKDIR [--show]

It is not the plan's weekly hand check: that is a person's (`links sample`, `links tally`). This is the same labelling
practice as the test sets (scripts/links_eval.py: Claude Code subagents in a clean context, under GUIDELINE.md as it
stands), pointed at what the job stored, so that the job has a first measurement on today's record and today's news.

Three groups of reports, one report a storyline, shuffled together so that a labeller cannot tell them apart:

A  the reports of the (report, measure) pairs `links sample` drew from the answers that link (SHEET, its own draw);
B  reports the model was asked about and linked to nothing, drawn here with the seed;
C  reports the shortlist gave no candidate, so that no call was made, drawn the same way.

`prepare` writes the labellers' package (guideline.md, instructions.md, measures.txt, in/bNN.txt) and key.json, which
the labellers never see: the groups, the pairs, each report's candidates and the job's answer.

The scoring rule, written before any label of the first round (2026-12-13) was read:

A  a pair is right when the labeller lists that measure for that report. The plan's bar for a hand check: at least 8
   in 10.
B  right when the labeller's list is empty; a missed link when the labeller lists a measure that was among the
   report's candidates; outside the shortlist when the labeller lists only measures the model was not shown.
C  right when the labeller's list is empty.
An id in `unsure` is counted as the lists have it, and the unsure marks are counted beside. `score` refuses to count
while an answer is missing or malformed.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import random
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from trade_risk_api.v2 import official

API = Path(__file__).resolve().parents[1]
NONE_REASONS = ("not_in_record", "not_yet_official", "no_specific_measure")

SINGLE = """
# One report at a time

Each storyline in your input holds exactly one report: decide for that report alone, on the evidence it carries.
The reports are from {days}, the last days before the record was built, so "within 90 days after the
report" means: in the record as it stands.
"""


def _links_eval():
    spec = importlib.util.spec_from_file_location("links_eval", API / "scripts" / "links_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rows(p: Path | str) -> list[dict]:
    """The JSON lines of a file, or of every .jsonl file of a folder in name order."""
    p = Path(p)
    files = sorted(p.glob("*.jsonl")) if p.is_dir() else [p]
    return [json.loads(x) for f in files for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]


def days_said(ids: list[str]) -> str:
    """The span of the reports' days in words: "7 to 13 December 2026" (a report id starts with its time)."""
    ds = sorted(date(int(k[:4]), int(k[4:6]), int(k[6:8])) for k in ids)
    a, b = ds[0], ds[-1]
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.day} to {b.day} {b:%B} {b.year}"
    return f"{a.isoformat()} to {b.isoformat()}"


def draw(lines: list[dict], sheet: list[dict], n_none: int, n_no_candidate: int, seed: int) -> dict:
    """The three groups from the job's lines (the latest answer per report) and the sheet of sampled pairs."""
    last = {}
    for x in lines:
        last[x["report"]] = x
    a = list(dict.fromkeys(r["report"] for r in sheet))
    rng = random.Random(seed)
    none_asked = sorted(k for k, x in last.items() if x["outcome"] == "ok" and not x.get("measures") and k not in a)
    no_cand = sorted(k for k, x in last.items() if x["outcome"] == "none")
    b = rng.sample(none_asked, min(n_none, len(none_asked)))
    c = rng.sample(no_cand, min(n_no_candidate, len(no_cand)))
    ids = a + b + c
    rng.shuffle(ids)
    return {"A": a, "B": b, "C": c, "order": ids, "pairs": [(r["report"], r["measure"]) for r in sheet],
            "candidates": {k: last[k].get("candidates") or [] for k in ids},
            "answers": {k: last[k].get("measures") or [] for k in ids},
            "pool": {"linked": sum(bool(x.get("measures")) for x in last.values()), "asked_none": len(none_asked),
                     "no_candidate": len(no_cand), "reports": len(last)}}


def prepare(args) -> None:
    le = _links_eval()
    data = official._load(Path(args.record))
    reports = {r["id"]: r for r in rows(args.reports)}                     # the latest row per id
    with Path(args.sample).open(encoding="utf-8", newline="") as fh:
        sheet = list(csv.DictReader(fh, delimiter="\t"))
    key = draw(rows(args.lines), sheet, args.none, args.no_candidate, args.seed)
    ids = key.pop("order")
    missing = [k for k in ids if k not in reports]
    if missing:
        raise SystemExit(f"no report row for {missing[:5]} ({len(missing)} in all)")
    key["record"] = {k: data.get(k) for k in ("built_at", "as_of", "code_version")}
    key["measure_ids"] = sorted(m["measure_id"] for m in data["measures"])     # as measures.txt writes them
    key["reports"] = {k: {"title": reports[k].get("title") or "", "summary": reports[k].get("summary") or ""}
                      for k in ids}
    key["seed"] = args.seed
    work = Path(args.out)
    (work / "in").mkdir(parents=True, exist_ok=True)
    (work / "out").mkdir(exist_ok=True)
    guide = (API / "tests" / "eval" / "links" / "GUIDELINE.md").read_text(encoding="utf-8")
    part = guide.split("<!-- labellers: from here -->")[1].split("<!-- labellers: to here -->")[0].strip()
    (work / "guideline.md").write_text(part + "\n", encoding="utf-8")
    (work / "instructions.md").write_text(le.INSTRUCTIONS + SINGLE.format(days=days_said(ids)), encoding="utf-8")
    (work / "measures.txt").write_text(le.measures_text(data), encoding="utf-8")
    plan = []
    for i in range(args.batches):
        part_ids = ids[i::args.batches]
        text = "\n\n".join(le.storyline_text({"storyline": f"live-{k}", "reports": [reports[k]]}) for k in part_ids)
        (work / "in" / f"b{i + 1:02d}.txt").write_text(text + "\n", encoding="utf-8")
        plan.append({"batch": f"b{i + 1:02d}", "storylines": [f"live-{k}" for k in part_ids],
                     "reports": len(part_ids)})
    (work / "batches.json").write_text(json.dumps({"batches": plan}, indent=1), encoding="utf-8")
    (work / "key.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
    print(f"A {len(key['A'])} reports of {len(key['pairs'])} pairs | B {len(key['B'])} of {key['pool']['asked_none']} "
          f"| C {len(key['C'])} of {key['pool']['no_candidate']} | {len(plan)} batches in {work}")
    print("key.json is the scorer's: keep it out of what a labeller is shown")


def answers(work: Path, key: dict, prefix: str = "live-") -> tuple[dict, list[str]]:
    """Each report's label from out/bNN.jsonl, and what is wrong with the answers (nothing is scored while it is not
    empty). A storyline is the report's id after `prefix`."""
    ids = set(key["measure_ids"])
    labels, problems = {}, []
    for b in json.loads((work / "batches.json").read_text(encoding="utf-8"))["batches"]:
        p = work / "out" / f"{b['batch']}.jsonl"
        got = {a["storyline"]: a for a in rows(p)} if p.exists() else {}
        for sid in b["storylines"]:
            a, rid = got.get(sid), sid.removeprefix(prefix)
            if a is None:
                problems.append(f"{b['batch']} {sid}: no answer")
                continue
            reps = a.get("reports") or {}
            listed = sorted({m for v in reps.values() for m in v})
            if set(reps) != {rid}:
                problems.append(f"{b['batch']} {sid}: report ids {sorted(reps)}")
            if set(listed) - ids:
                problems.append(f"{b['batch']} {sid}: unknown measure ids {sorted(set(listed) - ids)}")
            if not listed and a.get("none") not in NONE_REASONS:
                problems.append(f"{b['batch']} {sid}: empty and none={a.get('none')!r}")
            if listed and a.get("none") is not None:
                problems.append(f"{b['batch']} {sid}: measures and a none reason")
            labels[rid] = {"measures": listed, "none": a.get("none"), "unsure": a.get("unsure") or [],
                           "note": a.get("note") or ""}
    return labels, problems


def tally(key: dict, labels: dict) -> dict:
    """The counts of the rule in this module's docstring."""
    pairs = [tuple(p) for p in key["pairs"]]
    right = [p for p in pairs if p[1] in labels[p[0]]["measures"]]
    wrong = [p for p in pairs if p[1] not in labels[p[0]]["measures"]]
    more = [(r, m) for r in key["A"] for m in labels[r]["measures"] if m not in key["answers"][r]]
    a = {"pairs": len(pairs), "right": len(right), "wrong": len(wrong),
         "right_unsure": sum(p[1] in labels[p[0]]["unsure"] for p in right),
         "wrong_unsure": sum(p[1] in labels[p[0]]["unsure"] for p in wrong),
         "labeller_lists_more": len(more), "meets_the_bar": len(right) >= 0.8 * len(pairs)}
    b = Counter()
    for r in key["B"]:
        got = set(labels[r]["measures"])
        b["right" if not got else "missed" if got & set(key["candidates"][r]) else "outside"] += 1
    c = Counter("right" if not labels[r]["measures"] else "has_a_measure" for r in key["C"])

    def reasons(group):
        return dict(Counter(labels[r]["none"] for r in key[group] if not labels[r]["measures"]))
    return {"A": a,
            "B": {"reports": len(key["B"]), "right": b["right"], "missed": b["missed"], "outside": b["outside"],
                  "none_reasons": reasons("B")},
            "C": {"reports": len(key["C"]), "right": c["right"], "has_a_measure": c["has_a_measure"],
                  "none_reasons": reasons("C")}}


def score(args) -> None:
    work = Path(args.workdir)
    key = json.loads((work / "key.json").read_text(encoding="utf-8"))
    labels, problems = answers(work, key)
    print(f"answers: {len(labels)} | problems: {len(problems)}")
    for p in problems[:20]:
        print("  ", p)
    if problems:
        raise SystemExit(1)
    out = tally(key, labels)
    print(json.dumps(out, indent=1))
    (work / "score.json").write_text(json.dumps({"score": out, "labels": labels}, indent=1), encoding="utf-8")
    if not args.show:
        return

    def show(r, extra=""):
        x = key["reports"][r]
        print(f"   [{r}] {x['title'][:100]}\n        summary: {x['summary'][:220]}\n"
              f"        linker: {key['answers'][r]} | labeller: {labels[r]['measures']} unsure {labels[r]['unsure']} "
              f"none {labels[r]['none']}\n        note: {labels[r]['note'][:260]} {extra}")
    print("\nA, pairs the labeller does not list:")
    for r, m in key["pairs"]:
        if m not in labels[r]["measures"]:
            show(r, f"| pair measure: {m}")
    print("\nA, measures the labeller lists and the linker did not:")
    for r in key["A"]:
        for m in labels[r]["measures"]:
            if m not in key["answers"][r]:
                show(r, f"| more: {m}")
    print("\nB, linked to nothing by the model and not by the labeller:")
    for r in key["B"]:
        if labels[r]["measures"]:
            show(r, f"| candidates shown: {key['candidates'][r]}")
    print("\nC, no candidate and the labeller lists a measure:")
    for r in key["C"]:
        if labels[r]["measures"]:
            show(r)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--lines", required=True, help="the job's lines: <links>/lines or one of its files")
    p.add_argument("--reports", required=True, help="the reports the job remembers: <links>/reports or a file")
    p.add_argument("--record", required=True, help="the folder of the record the labellers are to see")
    p.add_argument("--sample", required=True, help="the sheet `python -m trade_risk_api.v2.links sample` wrote")
    p.add_argument("--out", required=True)
    p.add_argument("--none", type=int, default=40)
    p.add_argument("--no-candidate", type=int, default=20)
    p.add_argument("--batches", type=int, default=3)
    p.add_argument("--seed", type=int, default=20261213)
    p.set_defaults(func=prepare)
    s = sub.add_parser("score")
    s.add_argument("workdir")
    s.add_argument("--show", action="store_true", help="list every disagreement")
    s.set_defaults(func=score)
    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
