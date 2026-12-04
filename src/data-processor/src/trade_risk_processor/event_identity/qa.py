"""The human review packet of a published partition (validation by default): ten directed articles and ten blind random ones,
each with its mentions, proposed events, evidence and the annotators' opinions as X and Y (seeded per pair, names hidden).
It writes a Markdown packet and an answer sheet; it changes no label."""

import csv
import json
from collections import defaultdict
from pathlib import Path

import pandas as pd

from trade_risk_processor import runs
from trade_risk_processor.event_identity import cohort, mentions, reference
from trade_risk_processor.event_identity import config as cfg

QUESTIONS = ("description_supported", "evidence_attributed", "identity_follows_guideline", "wrongly_merged", "wrongly_split")
DIRECTED = {"disagreement": 3, "largest_event": 2, "cross_date": 2, "multi_event_article": 2, "contested_split": 1}


def select(A: pd.DataFrame, P: pd.DataFrame, n_random: int = 10) -> dict[str, list[str]]:
    """kind -> article ids; directed kinds first, then a seeded random draw over every other article of the partition."""
    art = dict(zip(A["mention_id"], A["article_id"]))
    ev = dict(zip(A["mention_id"], A["reference_event_id"]))
    days, size = A.groupby("reference_event_id")["day"].nunique(), A.groupby("reference_event_id").size()
    cont = P[P["decision"].eq("CONTESTED")]
    dis = cont.groupby(cont["mention_a"].map(art)).size().add(cont.groupby(cont["mention_b"].map(art)).size(), fill_value=0)
    split = [x for a, b in zip(cont["mention_a"], cont["mention_b"]) if ev[a] != ev[b] for x in (art[a], art[b])]
    big = [e for e in size.sort_values(ascending=False).index]
    x = [e for e in big if days[e] > 1]
    pick = lambda e: sorted(A.loc[A["reference_event_id"].eq(e), "article_id"], key=lambda a: cohort.order("qa", a))[0]  # noqa: E731
    pools = {"disagreement": sorted(dis.index, key=lambda a: (-dis[a], a)),
             "largest_event": [pick(e) for e in big], "cross_date": [pick(e) for e in x],
             "multi_event_article": sorted(A.groupby("article_id")["reference_event_id"].nunique().loc[lambda s: s > 1].index,
                                           key=lambda a: cohort.order("qa-multi", a)),
             "contested_split": sorted(set(split), key=lambda a: cohort.order("qa-split", a))}
    taken, out = set(), {}
    for k, n in DIRECTED.items():
        out[k] = [a for a in dict.fromkeys(pools[k]) if a not in taken][:n]
        taken |= set(out[k])
    rest = sorted(set(A["article_id"]) - taken, key=lambda a: cohort.order("qa-random", a))
    return out | {"random": rest[:n_random]}


def export(tag: str, part: str = "validation", root: Path | None = None) -> Path:
    if part == "test":
        raise SystemExit("the test reference stays sealed until the final scoring")
    root = Path(root or cfg.ROOT)
    d, m = runs.current(reference.out_dir(tag, root, part))
    runs.check(d, m)
    A, P = pd.read_parquet(d / "assignments.parquet"), pd.read_parquet(d / "pairs.parquet")
    M, _ = mentions.load(root)
    by = {x["id"]: x for x in M if x["id"] in set(A["mention_id"])}
    names = [c.removeprefix("vote_") for c in P.columns if c.startswith("vote_")]
    ev, st = dict(zip(A["mention_id"], A["reference_event_id"])), dict(zip(A["mention_id"], A["status"]))
    val, mem, in_art = dict(zip(A["mention_id"], A["validity"])), defaultdict(list), defaultdict(list)
    for r in A.itertuples():
        mem[r.reference_event_id].append(r.mention_id)
        in_art[r.article_id].append(r.mention_id)
    sel = select(A, P)
    order = sorted(((k, a) for k, v in sel.items() for a in v), key=lambda x: cohort.order("qa-order", x[1]))
    out = reference.home(tag, root) / f"qa_{part}_{m['run_id'][-6:]}"
    out.mkdir(parents=True, exist_ok=True)
    md = [f"# Human audit packet: {part}, reference {m['reference_version']}", "",
          "LLM-annotated silver reference. For each article answer the five questions in `answers.csv` (yes, no, unsure) with a note. "
          "Why an article is here is not shown. Opinions are X and Y in a random order per pair.", ""]
    rows = []
    for n, (k, a) in enumerate(order, 1):
        x0 = by[in_art[a][0]]
        md += [f"## {n}. {x0['title']}", f"{x0['source_name']}, first seen {x0['crawl_time'][:16]}", ""]
        rows.append({"no": n, "article_id": a, **{q: "" for q in QUESTIONS}, "note": ""})
        for i, mid in enumerate(sorted(in_art[a])):
            x = by[mid]
            md += [f"### {n}.{i + 1} {x['description']}", f"modality {x['modality']}; validity {val[mid]}; decided: {st[mid]}", ""]
            md += [f"> {p}" for p in x["evidence"][:3]] + [""]
            others = [o for o in mem[ev[mid]] if o != mid]
            md.append(f"**Same event ({len(others)} other mentions):**" if others else "**Alone in its event.**")
            md += [f"- {by[o]['description']} ({by[o]['source_name']}, {by[o]['crawl_time'][:10]})" for o in sorted(others)[:12]]
            near = P[(P["mention_a"].eq(mid) | P["mention_b"].eq(mid))]
            near = near[near["decision"].eq("CONTESTED") | near["relation"].eq("RELATED_EVENT")]
            near = near.assign(c=near["decision"].ne("CONTESTED")).sort_values("c", kind="stable").head(6)
            if len(near):
                md += ["", "**Contested or related, for comparison:**"]
            for r in near.itertuples():
                o = r.mention_b if r.mention_a == mid else r.mention_a
                where = "same event" if ev[o] == ev[mid] else "another event"
                md.append(f"- {by[o]['description']} ({by[o]['crawl_time'][:10]}) → placed in {where}")
                for lab, nm in zip("XY", sorted(names, key=lambda z: cohort.order(f"qa:{mid}:{o}", z))):
                    v, why = getattr(r, f"vote_{nm}"), getattr(r, f"reason_{nm}")
                    if isinstance(v, str):
                        md.append(f"  - {lab}: {v}: {why}")
            md.append("")
    (out / "packet.md").write_text("\n".join(md))
    with (out / "answers.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (out / "key.json").write_text(json.dumps({"selection": sel, "reference_run": m["run_id"]}, indent=1))
    return out
