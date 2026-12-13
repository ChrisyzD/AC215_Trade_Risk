"""A blind reading of the report links that a change of the official record's rules moves, with the linker as it is.
Written for the countries the rules read (2026-12-13; docs/official-verification/KNOWN_ISSUES.md, issue 3).

    uv run python scripts/links_change_reading.py prepare --before DIR --after DIR --diff DIR --stories FILE \\
        --out WORKDIR --key FILE [--batches 5] [--seed N]
    uv run python scripts/links_change_reading.py score WORKDIR --key FILE [--show]

`scripts/links_diff.py` linked every report of the story files against both records, each as of the end of its own
day, and wrote the links that go and come to DIR (--diff). `prepare` draws reports with a changed link, stratified by
what changed (STRATA: a report falls in the first stratum that fits; the sizes were fixed before any label was read),
one report a storyline, shuffled together. It writes the labellers' package to WORKDIR (guideline.md, instructions.md,
measures.txt of the record after the change, in/bNN.txt, batches.json) and the key, which no labeller sees, to --key
outside WORKDIR: each report's stratum and links under both records, and when each measure was first public.
Labellers are Claude Code subagents in a clean context under GUIDELINE.md as it stands (scripts/links_eval.py's
practice); they are told nothing of the change or of what the linker did.

The scoring rule, written before any label of the first round (2026-12-13) was read. For each sampled report, its links
under each record (official.link_report as of the end of the report's own day, as links_diff.py counts them) against
the labeller's list, restricted to the measures public by then (as links_eval.change does). A link that comes is better
if the labeller lists it and worse if not; a link that goes is better if the labeller does not list it and worse if it
does. A report weighs its stratum's reports over the reports drawn from it. The change is served if

  1. weighted better exceeds weighted worse, and
  2. the weighted precision of the sampled reports' links does not fall.

Reported beside: the unweighted counts, recall, each stratum, the unsure marks, and the measures a labeller listed that
were not public by the report's day (no linker could give them that day). `score` refuses to count while an answer is
missing or malformed.

Also written before any label was read: if the rule fails on the whole, each of the two changes is judged alone by the
same two conditions on its own strata: the export-control destinations on `export_control`, the lists of economies on
the four other strata. A change that fails is kept out of what the linker reads (the record keeps it for matching a
user's lanes), and the diff is run again.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

from trade_risk_api import config
from trade_risk_api.v2 import official

config.LINKS_DIR = None      # the rule linker on two records: never a store of answers (v2/link_store.py)

API = Path(__file__).resolve().parents[1]
PREFIX = "chg-"
FORCED_LABOR, EXCESS_CAPACITY = "s301-ustr-2026-0265", "s301-ustr-2026-0067"

# name, what puts a report in it (its changes: a set of ("+" or "-", measure id)), reports to draw (None: every one)
STRATA = (
    ("export_control", lambda ch: any(m.startswith("export_control") for _, m in ch), 30),
    ("forced_labor_gone", lambda ch: ("-", FORCED_LABOR) in ch, 20),
    ("excess_capacity", lambda ch: any(m == EXCESS_CAPACITY for _, m in ch), 30),
    ("forced_labor_come", lambda ch: ch == {("+", FORCED_LABOR)}, 60),
    ("other", lambda ch: True, None),
)

SINGLE = """
# One report at a time

Each storyline in your input holds exactly one report: decide for that report alone, on the evidence it carries.
"""


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, API / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


LIVE = _script("links_live_reading")


def changes(gone: list[dict], come: list[dict]) -> dict[str, set[tuple[str, str]]]:
    """Each report's changed links, from links_diff.py's two files."""
    out: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for sign, xs in (("-", gone), ("+", come)):
        for x in xs:
            out[x["report"]].add((sign, x["measure"]))
    return dict(out)


def stratum(ch: set[tuple[str, str]]) -> str:
    return next(name for name, fits, _ in STRATA if fits(ch))


def draw(ch: dict[str, set[tuple[str, str]]], seed: int) -> dict:
    """The reports drawn from each stratum, and the order the labellers read them in."""
    rng = random.Random(seed)
    pools: dict[str, list[str]] = defaultdict(list)
    for r in sorted(ch):
        pools[stratum(ch[r])].append(r)
    picked, strata = {}, {}
    for name, _, n in STRATA:
        pool = pools.get(name, [])
        got = pool if n is None or n >= len(pool) else rng.sample(pool, n)
        strata[name] = {"reports": len(pool), "drawn": len(got)}
        picked.update(dict.fromkeys(got, name))
    order = sorted(picked)
    rng.shuffle(order)
    return {"stratum": picked, "strata": strata, "order": order}


def end_of_day(t: str) -> datetime:
    d = official.ts(t)
    return datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=UTC)


def first_public(data: dict) -> dict[str, str]:
    """When each measure was first public: the earliest document on its timeline (official.view is None before)."""
    out = {}
    for m in data["measures"]:
        ts = [t for e in m.get("timeline") or [] if e.get("source") != "derived" and (t := official.ts(e.get("at")))]
        if ts:
            out[m["measure_id"]] = min(ts).isoformat()
    return out


def links(reports: list[dict], before: dict, after: dict) -> dict[str, dict[str, list[str]]]:
    """Each report's links under both records, as of the end of its own day (as links_diff.diff counts them)."""
    out, day = {}, None
    for r in sorted(reports, key=lambda r: str(r["crawl_time"])):
        as_of = end_of_day(str(r["crawl_time"]))
        if as_of.date() != day:
            day = as_of.date()
            before.pop("_links", None)
            after.pop("_links", None)
        out[r["id"]] = {name: sorted({h.view.id for h in official.link_report(r, data, as_of)})
                        for name, data in (("before", before), ("after", after))}
    return out


def prepare(args) -> None:
    work, key_path = Path(args.out).resolve(), Path(args.key).resolve()
    if key_path.is_relative_to(work):
        raise SystemExit("--key must be outside WORKDIR: a labeller must not be able to come upon it")
    le = LIVE._links_eval()
    before, after = official._load(Path(args.before)), official._load(Path(args.after))
    if before is None or after is None or before.get("as_of") != after.get("as_of"):
        raise SystemExit("two records as of the same time are needed")
    diff = Path(args.diff)
    ch = changes(LIVE.rows(diff / "links_gone.jsonl"), LIVE.rows(diff / "links_come.jsonl"))
    key = draw(ch, args.seed)
    ids = key.pop("order")
    reports = {}
    for p in args.stories:
        for r in LIVE.rows(p):
            if r["id"] in key["stratum"]:
                reports.setdefault(r["id"], r)
    if missing := [k for k in ids if k not in reports]:
        raise SystemExit(f"no report row for {missing[:5]} ({len(missing)} in all)")
    key["links"] = links([reports[k] for k in ids], before, after)
    for k in ids:      # the diff and this linking must agree, or the records or the linker are not the diff's
        got = key["links"][k]
        now = {("-", m) for m in set(got["before"]) - set(got["after"])} | \
              {("+", m) for m in set(got["after"]) - set(got["before"])}
        if now != ch[k]:
            raise SystemExit(f"{k}: the links changed by {sorted(now)}, the diff says {sorted(ch[k])}")
    key["first_public"] = first_public(after)
    key["measure_ids"] = sorted(m["measure_id"] for m in after["measures"])        # as measures.txt writes them
    key["records"] = {name: {k: data.get(k) for k in ("built_at", "as_of", "code_version")} | {"path": str(p)}
                      for name, data, p in (("before", before, args.before), ("after", after, args.after))}
    key["reports"] = {k: {"title": reports[k].get("title") or "", "crawl_time": str(reports[k]["crawl_time"]),
                          "summary": reports[k].get("summary") or ""} for k in ids}
    key["seed"] = args.seed
    (work / "in").mkdir(parents=True, exist_ok=True)
    (work / "out").mkdir(exist_ok=True)
    guide = (API / "tests" / "eval" / "links" / "GUIDELINE.md").read_text(encoding="utf-8")
    part = guide.split("<!-- labellers: from here -->")[1].split("<!-- labellers: to here -->")[0].strip()
    (work / "guideline.md").write_text(part + "\n", encoding="utf-8")
    (work / "instructions.md").write_text(le.INSTRUCTIONS + SINGLE, encoding="utf-8")
    (work / "measures.txt").write_text(le.measures_text(after), encoding="utf-8")
    plan = []
    for i in range(args.batches):
        part_ids = ids[i::args.batches]
        text = "\n\n".join(le.storyline_text({"storyline": f"{PREFIX}{k}", "reports": [reports[k]]}) for k in part_ids)
        (work / "in" / f"b{i + 1:02d}.txt").write_text(text + "\n", encoding="utf-8")
        plan.append({"batch": f"b{i + 1:02d}", "storylines": [f"{PREFIX}{k}" for k in part_ids],
                     "reports": len(part_ids)})
    (work / "batches.json").write_text(json.dumps({"batches": plan}, indent=1), encoding="utf-8")
    key_path.write_text(json.dumps(key, indent=1), encoding="utf-8")
    print(json.dumps(key["strata"], indent=1))
    print(f"{len(ids)} reports in {len(plan)} batches in {work}; the key in {key_path}")


def _prf(tp: float, fp: float, fn: float) -> dict:
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    return {"precision": round(p, 3), "recall": round(r, 3)}


def _block(n: Counter) -> dict:
    out = {name: {"links": round(n[name, "tp"] + n[name, "fp"], 1), "right": round(n[name, "tp"], 1),
                  "wrong": round(n[name, "fp"], 1), "missed": round(n[name, "fn"], 1),
                  **_prf(n[name, "tp"], n[name, "fp"], n[name, "fn"])} for name in ("before", "after")}
    out["come"] = {"right_added": round(n["come", "right"], 1), "wrong_added": round(n["come", "wrong"], 1),
                   "unsure": round(n["come", "unsure"], 1)}
    out["gone"] = {"wrong_removed": round(n["gone", "wrong"], 1), "right_removed": round(n["gone", "right"], 1),
                   "unsure": round(n["gone", "unsure"], 1)}
    out["better"] = round(n["come", "right"] + n["gone", "wrong"], 1)
    out["worse"] = round(n["gone", "right"] + n["come", "wrong"], 1)
    out["listed_not_yet_public"] = round(n["later"], 1)
    return out


def tally(key: dict, labels: dict) -> dict:
    """The counts of the rule in this module's docstring."""
    weighted, unweighted = Counter(), Counter()
    by: dict[str, Counter] = defaultdict(Counter)
    public = {m: datetime.fromisoformat(t) for m, t in key["first_public"].items()}
    for r, s in key["stratum"].items():
        lab = labels[r]
        as_of = end_of_day(key["reports"][r]["crawl_time"])
        listed = set(lab["measures"])
        want = {m for m in listed if m in public and public[m] <= as_of}
        unsure = set(lab["unsure"])
        got = {name: set(key["links"][r][name]) for name in ("before", "after")}
        w = key["strata"][s]["reports"] / key["strata"][s]["drawn"]
        for n, k in ((weighted, w), (unweighted, 1), (by[s], 1)):
            n["reports"] += k
            n["later"] += k * len(listed - want)
            for name, g in got.items():
                n[name, "tp"] += k * len(g & want)
                n[name, "fp"] += k * len(g - want)
                n[name, "fn"] += k * len(want - g)
            for what, ms in (("gone", got["before"] - got["after"]), ("come", got["after"] - got["before"])):
                for m in ms:
                    n[what, "right" if m in want else "wrong"] += k
                    n[what, "unsure"] += k * (m in unsure)
    out = {"reports": len(key["stratum"]), "weighted": _block(weighted), "unweighted": _block(unweighted),
           "strata": {s: {**key["strata"][s], **_block(by[s])} for s in key["strata"] if by[s]["reports"]}}
    w = out["weighted"]
    out["rule"] = {"1. weighted better exceeds weighted worse": w["better"] > w["worse"],
                   "2. weighted precision does not fall": w["after"]["precision"] >= w["before"]["precision"]}
    out["served"] = all(out["rule"].values())
    return out


def score(args) -> None:
    work = Path(args.workdir)
    key = json.loads(Path(args.key).read_text(encoding="utf-8"))
    labels, problems = LIVE.answers(work, key, prefix=PREFIX)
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
    for r, s in sorted(key["stratum"].items(), key=lambda x: (x[1], x[0])):
        got, lab = key["links"][r], labels[r]
        for what, ms in (("gone", set(got["before"]) - set(got["after"])), ("come", set(got["after"]) - set(got["before"]))):
            for m in sorted(ms):
                verdict = "better" if (m in lab["measures"]) == (what == "come") else "WORSE"
                print(f"{s:18} {verdict:6} {what} {m} | [{r}] {key['reports'][r]['title'][:90]}\n"
                      f"{'':18} labeller {lab['measures']} unsure {lab['unsure']} none {lab['none']} | "
                      f"{lab['note'][:200]}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--before", required=True, help="the folder of the record before the change")
    p.add_argument("--after", required=True, help="the folder of the record after it (the labellers see this one)")
    p.add_argument("--diff", required=True, help="the folder links_diff.py wrote for the two records")
    p.add_argument("--stories", required=True, nargs="+", help="the story files links_diff.py read")
    p.add_argument("--out", required=True)
    p.add_argument("--key", required=True, help="where the key is written: outside --out")
    p.add_argument("--batches", type=int, default=5)
    p.add_argument("--seed", type=int, default=20261213)
    p.set_defaults(func=prepare)
    s = sub.add_parser("score")
    s.add_argument("workdir")
    s.add_argument("--key", required=True)
    s.add_argument("--show", action="store_true", help="list every changed link with its label")
    s.set_defaults(func=score)
    args = ap.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
