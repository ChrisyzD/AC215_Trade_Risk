"""A blind reading of the news the first page lists under a measure, by what a row of that news is. Written when the
event pipeline's grouping reached the app (2026-12-13, PR #47): tests/eval/links/README.md, the last section.

    uv run python scripts/events_reading.py prepare --snapshot DIR --out WORKDIR --key FILE \\
        [--slots 60] [--mates 60] [--batches 5] [--seed N]
    uv run python scripts/events_reading.py score WORKDIR --key FILE [--show]
    uv run python scripts/events_reading.py census --snapshot DIR --out WORKDIR2 --key FILE2 --labelled WORKDIR \\
        [--batches 4] [--seed N]
    uv run python scripts/events_reading.py score WORKDIR2 --key FILE2 --labelled WORKDIR [--show]
    uv run python scripts/events_reading.py recount --snapshot DIR --links DIR2 --census WORKDIR2 [--json FILE]

DIR is a copy of the serving bucket taken at one moment: `live/` (the feed), `grouping/` (the event pipeline's
grouping), `official/` (the record) and `links/` (the stored links). Everything is computed on it by the API's own
code; no model is called.

Three ways to list the news under a measure, on the same feed, record and links (a report links to a measure by
official.link, each report on its own evidence; `prepare` reads the rule links alone, `census` the stored answers of
the linking job where there is one, as the app does: see "The census" below):

before  every storyline of the archived rule grouping (baselines/rules_v2.py, served until PR #47) with a report that
        links to the measure, the most reported first; a row lists the storyline's three newest reports.
now     the same over the storylines of the event grouping (v2/storylines.py, served since PR #47).
tried   the cards' unit (user_measures.about and news_under, as built): the events with a report that links, the
        most linked reports first; a row lists the three newest of its reports that link.

Each way shows five rows a measure at most (user_measures.LINES). A slot is one report listed under one measure.
`prepare` draws `--slots` slots from each way at random (every slot if there are fewer), and `--mates` pairs of a
fourth kind, which no way lists today:

mates   a report that does not link to the measure itself and is a primary member of an event that `tried` lists
        under it (any of its rows): what the page would add if an event's other reports counted as news about the
        measure.

The drawn reports are shuffled together, one report a storyline, and labelled by Claude Code subagents in a clean
context under GUIDELINE.md as it stands (scripts/links_eval.py's practice): each lists the measures of the whole
record its report is about. A labeller is told nothing of the ways, the slots or the linker. `prepare` writes the
labellers' package to WORKDIR (guideline.md, instructions.md, measures.txt, in/bNN.txt, batches.json) and the key,
which no labeller sees, to --key outside WORKDIR.

The scoring rule, written before any label was read (2026-12-13). A slot is right when the labeller lists its
measure for its report, or another antidumping or countervailing case on the same product (the page lists those
cases as one row); a measure id the record keeps as an alias counts as the measure. An id in `unsure` is counted as
the lists have it, and the unsure marks are counted beside.

1. `tried` is kept if its share of right slots is higher than both `before`'s and `now`'s.
2. `mates` decides nothing now. At 0.80 right or more (the bar of a hand check in PLAN_LINKS.md), counting an event's
   other reports as news about its measure is worth building, on labels of its own; below it they stay a count beside
   the row (`group_reports`), as built.

Reported beside, with no label needed: for each way, the measures with news, the rows, the largest group listed and
how many measures list it, and the middle size of a measure's first row; and with the labels, how many slots hold a
report that links to the measure itself (`links_itself`: the others are listed for their group) and how many of
those are right. `score` refuses to count while an answer is missing or malformed.

The census, added after the draw was scored and before any of its labels was read (2026-12-13). `prepare` loads
scripts/links_eval.py for its texts, and that module switches the stored links off (config.LINKS_DIR = None: it
measures the rules). So the draw compared the three ways on the rule links alone: what the app served before PR #47
(`before`) and after it (`now`), and the new rows without the stored links, which reach the app with the same
branch. That was not meant, and it is said here, not mended in the draw: `prepare` now switches them off in so many
words. `census` reads the links as the branch serves them (the stored answer where there is one, else the rules)
and takes every slot of the three ways, no draw; the reports the draw's labellers did not read go to labellers of
the same kind, in a package of the same form, and `score --labelled` counts both rounds' labels together. A label
says which measures a report is about and knows nothing of ways or links, so the draw's labels hold for it.

3. `tried` is kept only if its share of right slots is above both others' on the census as well. If it is not, the
   row change is withdrawn, whatever the draw said.

No `mates` in the census: the draw answered that.

`recount`, added after both rounds were scored (2026-12-13): the census's feed and record under a later state of the
stored links (DIR2, a copy of the bucket's `links/`), once the linking job had answered more reports. It lists the
`tried` way's slots again and counts them against the labels already read: right, wrong, and apart the slots whose
report no labeller read (a link the census never listed). It decides nothing and no rule rests on it; the labels were
read before it was thought of.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

API = Path(__file__).resolve().parents[1]
PREFIX = "evt-"
WAYS = ("before", "now", "tried")


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, API / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def serve(snapshot: Path) -> None:
    """Point the API's modules at the snapshot. Before they are imported: they read these once."""
    os.environ.update({"API_LIVE_DIR": str(snapshot / "live"), "API_OFFICIAL_DIR": str(snapshot / "official"),
                       "API_LINKS_DIR": str(snapshot / "links"),
                       "API_EVENT_MEMBERSHIP_PATH": str(snapshot / "grouping"), "API_NEWS_UNIT": "event"})


def _by_time(reps) -> list[dict]:
    return sorted(reps, key=lambda m: str(m["crawl_time"]))


def storyline_rows(L, data: dict, as_of, official, lines: int, latest: int) -> dict[str, list[dict]]:
    """Measure id -> its rows as the page listed them by storyline (user_measures before this change): every
    storyline with a report that links, the most reported first; a row is told by all the storyline's reports."""
    under: dict[str, list[dict]] = defaultdict(list)
    for li, evs in enumerate(L.lines):
        reps = _by_time(m for e in evs for m in L.events[e].members)
        if any(official.about_us(r) for r in reps):
            for k in official.link(reps, data, as_of):
                under[k.measure_id].append({"group": L.summary(li)["id"], "size": len(reps), "linked": len(k.reports),
                                            "listed": [r["id"] for r in reversed(reps[-latest:])]})
    return {m: sorted(rows, key=lambda x: (-x["size"], x["group"]))[:lines] for m, rows in under.items()}


def event_rows(st, data: dict, as_of, um) -> tuple[dict[str, list[dict]], dict[str, list[str]]]:
    """Measure id -> its rows as built (user_measures), and measure id -> the reports of its events that do not link
    themselves (`mates`)."""
    linked = um.about(st, data, as_of)
    rows, mates = {}, {}
    for mid, found in linked.items():
        by = {g.id: (g, {r["id"] for r in reps}) for g, reps in found}
        rows[mid] = [{"group": x["storyline"], "size": x["group_reports"], "linked": x["reports"],
                      "listed": [r["id"] for r in x["latest"]]} for x in um.news_under(linked, [mid])[:um.LINES]]
        mates[mid] = sorted(r["id"] for g, ids in by.values() for r in g.reports if r["id"] not in ids)
    return rows, mates


def describe(under: dict[str, list[dict]]) -> dict:
    """What a way lists, with no label: how much, and how large its groups are."""
    rows = [x for v in under.values() for x in v]
    first = [v[0] for v in under.values() if v]
    big = max(rows, key=lambda x: x["size"])
    return {"measures_with_news": len(under), "rows_listed": len(rows), "slots": sum(len(x["listed"]) for x in rows),
            "largest_group": big["size"],
            "measures_listing_the_largest_group": sum(any(x["group"] == big["group"] for x in v) for v in under.values()),
            "first_row_median_reports": statistics.median(x["size"] for x in first),
            "first_row_median_reports_that_link": statistics.median(x["linked"] for x in first)}


def _load(snap: Path, stored: bool, links: Path | None = None):
    """The snapshot's feed, record and time, and the three ways on them. `stored`: with the linking job's stored
    answers (as the app links), or the rule links alone. `links`: another folder of stored links than the snapshot's."""
    serve(snap)
    from trade_risk_api import config
    from trade_risk_api.baselines import rules_v2
    from trade_risk_api.v2 import link_store, official, routes, user_measures

    live, le = _script("links_live_reading"), _script("links_eval")      # links_eval sets config.LINKS_DIR = None
    config.LINKS_DIR = str(links or snap / "links") if stored else None
    if stored and not link_store.STORE.on():
        raise SystemExit("the snapshot holds no stored links")
    st = routes.story_store()
    data = official.RECORD.get()
    if not st.rows or not data or st.lines.grouping.get("method") == "none":
        raise SystemExit("the snapshot needs a feed, a record and an event grouping")
    as_of = user_measures.clock(st, data)
    under = {"before": storyline_rows(rules_v2.build(st.rows), data, as_of, official, user_measures.LINES,
                                      user_measures.LATEST),
             "now": storyline_rows(st.lines, data, as_of, official, user_measures.LINES, user_measures.LATEST)}
    under["tried"], mates = event_rows(st, data, as_of, user_measures)
    return st, data, as_of, under, mates, (official, user_measures, live, le)


def _key(snap: Path, st, data: dict, as_of, under: dict, pools: dict, drawn: dict, ids: list[str], links: str,
         mods, seed: int) -> dict:
    official, user_measures, _, _ = mods
    reports = {r["id"]: r for r in st.rows}
    seen = sorted({r for pairs in drawn.values() for _, r in pairs})
    return {"snapshot": snap.name, "as_of": as_of.isoformat(), "seed": seed, "links": links,
            "record": {k: data.get(k) for k in ("built_at", "as_of", "code_version")},
            "grouping": {k: st.lines.grouping.get(k) for k in ("method", "relations", "largest_event", "storylines")}
            | {"revision": (st.lines.grouping.get("membership") or {}).get("revision")},
            "ways": {w: describe(under[w]) for w in WAYS}, "pool": {w: len(p) for w, p in pools.items()},
            "drawn": {w: [list(p) for p in pairs] for w, pairs in drawn.items()}, "order": ids,
            "own_links": {k: sorted(x.measure_id for x in official.link([reports[k]], data, as_of)) for k in seen},
            "measure_ids": sorted(m["measure_id"] for m in data["measures"]),
            "aliases": {a: m["measure_id"] for m in data["measures"] for a in m.get("aliases") or []},
            "product": {m["measure_id"]: user_measures.product_key(m) for m in data["measures"]
                        if user_measures.product_key(m)},
            "reports": {k: {"title": reports[k].get("title") or "", "crawl_time": str(reports[k]["crawl_time"]),
                            "summary": reports[k].get("summary") or "", "category": reports[k].get("category"),
                            "about_us": official.about_us(reports[k])} for k in seen}}


def _package(work: Path, st, data: dict, ids: list[str], batches: int, mods) -> list[dict]:
    """The labellers' package: the guideline as it stands, the instructions, the record's measures, the reports."""
    _, _, live, le = mods
    reports = {r["id"]: r for r in st.rows}
    (work / "in").mkdir(parents=True, exist_ok=True)
    (work / "out").mkdir(exist_ok=True)
    guide = (API / "tests" / "eval" / "links" / "GUIDELINE.md").read_text(encoding="utf-8")
    part = guide.split("<!-- labellers: from here -->")[1].split("<!-- labellers: to here -->")[0].strip()
    (work / "guideline.md").write_text(part + "\n", encoding="utf-8")
    (work / "instructions.md").write_text(le.INSTRUCTIONS + live.SINGLE.format(days=live.days_said(ids)),
                                          encoding="utf-8")
    (work / "measures.txt").write_text(le.measures_text(data), encoding="utf-8")
    plan = []
    for i in range(batches):
        part_ids = ids[i::batches]
        text = "\n\n".join(le.storyline_text({"storyline": f"{PREFIX}{k}", "reports": [reports[k]]}) for k in part_ids)
        (work / "in" / f"b{i + 1:02d}.txt").write_text(text + "\n", encoding="utf-8")
        plan.append({"batch": f"b{i + 1:02d}", "storylines": [f"{PREFIX}{k}" for k in part_ids],
                     "reports": len(part_ids)})
    (work / "batches.json").write_text(json.dumps({"batches": plan}, indent=1), encoding="utf-8")
    return plan


def _apart(work: Path, key_path: Path) -> None:
    if key_path.is_relative_to(work):
        raise SystemExit("--key must be outside WORKDIR: a labeller must not be able to come upon it")


def prepare(args) -> None:
    """The draw, on the rule links alone (this module's docstring, "The census")."""
    work, key_path, snap = Path(args.out).resolve(), Path(args.key).resolve(), Path(args.snapshot).resolve()
    _apart(work, key_path)
    st, data, as_of, under, mates, mods = _load(snap, stored=False)
    rng = random.Random(args.seed)
    pools = {w: sorted({(m, r) for m, rows in under[w].items() for x in rows for r in x["listed"]}) for w in WAYS}
    pools["mates"] = sorted((m, r) for m, ids in mates.items() for r in ids)
    drawn = {w: sorted(rng.sample(pool, min(args.mates if w == "mates" else args.slots, len(pool))))
             for w, pool in pools.items()}
    ids = sorted({r for pairs in drawn.values() for _, r in pairs})
    rng.shuffle(ids)
    key = _key(snap, st, data, as_of, under, pools, drawn, ids, "rules", mods, args.seed)
    plan = _package(work, st, data, ids, args.batches, mods)
    key_path.write_text(json.dumps(key, indent=1), encoding="utf-8")
    print(json.dumps({"ways": key["ways"], "pool": key["pool"], "drawn": {w: len(p) for w, p in drawn.items()}},
                     indent=1))
    print(f"{len(ids)} reports in {len(plan)} batches in {work}; the key in {key_path}")


def census(args) -> None:
    """Every slot of the three ways with the links as the branch serves them; the reports no labeller has read go
    into a second package."""
    work, key_path, snap = Path(args.out).resolve(), Path(args.key).resolve(), Path(args.snapshot).resolve()
    _apart(work, key_path)
    have = set(json.loads((Path(args.labelled) / "score.json").read_text(encoding="utf-8"))["labels"])
    st, data, as_of, under, _, mods = _load(snap, stored=True)
    pools = {w: sorted({(m, r) for m, rows in under[w].items() for x in rows for r in x["listed"]}) for w in WAYS}
    drawn = dict(pools) | {"mates": []}
    ids = sorted({r for pairs in drawn.values() for _, r in pairs} - have)
    random.Random(args.seed).shuffle(ids)
    key = _key(snap, st, data, as_of, under, pools, drawn, ids, "stored, else rules", mods, args.seed)
    plan = _package(work, st, data, ids, args.batches, mods)
    key_path.write_text(json.dumps(key, indent=1), encoding="utf-8")
    slots = {w: len(p) for w, p in pools.items()}
    print(json.dumps({"ways": key["ways"], "slots": slots,
                      "slots_already_labelled": {w: sum(r in have for _, r in p) for w, p in pools.items()}}, indent=1))
    print(f"{len(ids)} reports to label in {len(plan)} batches in {work}; the key in {key_path}")


def right(key: dict, labels: dict, measure: str, report: str) -> bool:
    """The rule of this module's docstring: the labeller lists the measure for the report, or a case on its product."""
    listed = {key["aliases"].get(m, m) for m in labels[report]["measures"]}
    product = key["product"].get(measure)
    return measure in listed or bool(product) and any(key["product"].get(m) == product for m in listed)


def tally(key: dict, labels: dict) -> dict:
    out = {}
    for way, pairs in key["drawn"].items():
        n = Counter()
        for m, r in pairs:
            ok = right(key, labels, m, r)
            n["right" if ok else "wrong"] += 1
            n["right_unsure" if ok else "wrong_unsure"] += m in labels[r]["unsure"]
            n["wrong_no_measure_at_all"] += not ok and not labels[r]["measures"]
            n["wrong_not_a_us_policy_report"] += not ok and not key["reports"][r]["about_us"]
            own = m in key["own_links"][r]          # the report links to the measure itself, not only its group
            n["links_itself"] += own
            n["links_itself_right"] += own and ok
        out[way] = {"slots": len(pairs), "right": n["right"], "wrong": n["wrong"],
                    "share_right": round(n["right"] / len(pairs), 3) if pairs else None,
                    "right_unsure": n["right_unsure"], "wrong_unsure": n["wrong_unsure"],
                    "wrong_with_no_measure_at_all": n["wrong_no_measure_at_all"],
                    "wrong_not_a_us_policy_report": n["wrong_not_a_us_policy_report"],
                    "links_itself": n["links_itself"], "links_itself_right": n["links_itself_right"],
                    "reports": len({r for _, r in pairs}), "measures": len({m for m, _ in pairs})}
    share = {w: out[w]["share_right"] for w in WAYS}
    out["rule"] = {"tried_above_before": share["tried"] > share["before"], "tried_above_now": share["tried"] > share["now"],
                   "kept": share["tried"] > share["before"] and share["tried"] > share["now"],
                   "mates_meet_the_bar": out["mates"]["share_right"] is not None and out["mates"]["share_right"] >= 0.8}
    return out


def score(args) -> None:
    work, key = Path(args.workdir), json.loads(Path(args.key).read_text(encoding="utf-8"))
    labels, problems = _script("links_live_reading").answers(work, key, PREFIX)
    if args.labelled:                # the census: the draw's labels stand for the reports its labellers read
        before = json.loads((Path(args.labelled) / "score.json").read_text(encoding="utf-8"))["labels"]
        problems += [f"{k}: labelled in both rounds" for k in sorted(set(before) & set(labels))]
        labels = before | labels
    problems += [f"{r}: no label" for r in sorted({r for p in key["drawn"].values() for _, r in p} - set(labels))]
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
    for way, pairs in key["drawn"].items():
        print(f"\n{way}: slots the labeller does not give the measure")
        for m, r in pairs:
            if not right(key, labels, m, r):
                x = key["reports"][r]
                print(f"   [{r}] {x['title'][:100]}\n        under: {m} | own links: {key['own_links'][r]}\n"
                      f"        labeller: {labels[r]['measures']} unsure {labels[r]['unsure']} none {labels[r]['none']}"
                      f"\n        note: {labels[r]['note'][:240]}")


def relisted(key: dict, labels: dict, listed: list, by: dict) -> dict:
    """What the census's labels say of the slots listed under a later state of the stored links: `listed` the slots,
    `by` who made each one's link ("model": a stored answer; "rules"). A slot whose report no labeller read is counted
    apart, never as right or wrong; and of the census's own slots, how many are still listed."""
    now = {tuple(p) for p in listed}
    read = {p for p in now if p[1] in labels}
    ok = {p for p in read if right(key, labels, *p)}
    then = {tuple(p) for p in key["drawn"]["tried"]}
    was = {p for p in then if right(key, labels, *p)}
    return {"slots": len(now), "measures": len({m for m, _ in now}), "by": dict(Counter(by[p] for p in sorted(now))),
            "labelled": len(read), "right": len(ok), "wrong": len(read - ok), "not_labelled": len(now - read),
            "share_right_of_labelled": round(len(ok) / len(read), 3) if read else None,
            "census": {"slots": len(then), "right": len(was), "right_still_listed": len(was & now),
                       "right_gone": len(was - now), "wrong_still_listed": len((then - was) & now),
                       "wrong_gone": len(then - was - now)}}


def recount(args) -> None:
    cen, links = Path(args.census), Path(args.links).resolve()
    key = json.loads((cen / "key.json").read_text(encoding="utf-8"))
    labels = json.loads((cen / "score.json").read_text(encoding="utf-8"))["labels"]
    st, data, as_of, under, _, mods = _load(Path(args.snapshot).resolve(), stored=True, links=links)
    official, rows = mods[0], {r["id"]: r for r in st.rows}
    listed = sorted({(m, r) for m, found in under["tried"].items() for x in found for r in x["listed"]})
    by = {(m, r): next((k.by for k in official.link([rows[r]], data, as_of) if k.measure_id == m), "?")
          for m, r in listed}
    out = {"as_of": as_of.isoformat(), "record_built_at": data.get("built_at"),
           "link_lines": sum(len(f.read_text(encoding="utf-8").splitlines()) for f in (links / "lines").glob("*.jsonl")),
           **relisted(key, labels, listed, by)}
    print(json.dumps(out, indent=1))
    if args.json:
        slots = [{"measure": m, "report": r, "by": by[(m, r)], "labelled": r in labels,
                  "right": right(key, labels, m, r) if r in labels else None} for m, r in listed]
        Path(args.json).write_text(json.dumps({"recount": out, "slots": slots}, indent=1), encoding="utf-8")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--snapshot", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--slots", type=int, default=60)
    p.add_argument("--mates", type=int, default=60)
    p.add_argument("--batches", type=int, default=5)
    p.add_argument("--seed", type=int, default=20261213)
    p.set_defaults(fn=prepare)
    s = sub.add_parser("score")
    s.add_argument("workdir")
    s.add_argument("--key", required=True)
    s.add_argument("--labelled", help="the draw's WORKDIR, when scoring the census")
    s.add_argument("--show", action="store_true")
    s.set_defaults(fn=score)
    c = sub.add_parser("census")
    c.add_argument("--snapshot", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--key", required=True)
    c.add_argument("--labelled", required=True, help="the draw's WORKDIR, scored")
    c.add_argument("--batches", type=int, default=4)
    c.add_argument("--seed", type=int, default=20261213)
    c.set_defaults(fn=census)
    r = sub.add_parser("recount")
    r.add_argument("--snapshot", required=True)
    r.add_argument("--links", required=True, help="a later copy of the stored links (the folder holding lines/)")
    r.add_argument("--census", required=True, help="the census's WORKDIR, scored (key.json, score.json)")
    r.add_argument("--json", help="write the count and every slot here")
    r.set_defaults(fn=recount)
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main(sys.argv[1:])
