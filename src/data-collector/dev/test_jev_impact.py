"""How good is Jev at the new labels? Two tests on the 1,034 trade-measure articles of the two gold weeks.

  cls   Jev answers impact (direct / indirect / none) and evidence (signal / decision / effect_report /
        commentary) for every article; scored against data/dev/gold_impact/impact_labels.jsonl
  link  the event-linking step of try_jev_events.py (embedding candidates + Jev "same event?") on the same
        articles, plus a pure-embedding baseline; scored later against the gold event map

    set -a; source ../../.env; set +a
    uv run python dev/test_jev_impact.py            # both
    uv run python dev/test_jev_impact.py --only cls
Output: data/dev/gold_impact/jev_cls.parquet, jev_link.parquet   (about 2,000 calls, 1-2 minutes)
"""

import argparse
import asyncio
import glob
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from typesafe_sdk import Choice

sys.path.insert(0, str(Path(__file__).parent))
from gold_jev_variants import run, slug  # noqa: E402

DIR = Path("data/dev/gold_impact")

Q = {
    "impact": Choice(
        instructions="This article is about a government trade measure. How does that measure reach importers "
                     "of goods INTO the United States?",
        criteria={
            "direct": "The measure itself changes the cost, legality or availability of goods entering the US: "
                      "US tariffs, duties, AD/CVD, quotas, import bans, de minimis or customs rules on imports "
                      "(imposed, raised, cut, delayed, waived or struck down); US trade deals or talks whose terms "
                      "cover goods entering the US; US sanctions or waivers that restrict or allow importing goods "
                      "such as Russian oil or diesel; another country's export restrictions on goods the US imports. "
                      "Reports on the effects of such a US measure (prices up because of US tariffs) are also direct.",
            "indirect": "The measure does not act on US imports but plausibly passes through via supply chains, "
                        "prices, trade diversion or negotiations: third-country tariffs or safeguards that divert "
                        "trade, retaliation against US exports, US export controls or export bans, leader summits "
                        "where trade is on the agenda without reported terms.",
            "none": "No plausible path to US importers, e.g. sanctions listing people or firms only, or a "
                    "measure between other countries on goods the US barely trades.",
        },
    ),
    "evidence": Choice(
        instructions="What kind of information does the article give about the measure?",
        criteria={
            "signal": "About the future: a threat, floated idea, proposal, investigation, negotiation, pending vote "
                      "or court case, approaching deadline.",
            "decision": "A new official fact about the measure's status: decided, signed, announced, suspended, "
                        "waived or struck down.",
            "effect_report": "The measure already applies and the article reports its effects or reactions to it "
                             "(prices, layoffs, trade flows, complaints).",
            "commentary": "Opinion or analysis that adds no new fact about the measure's status.",
        },
    ),
}


def items() -> pd.DataFrame:
    rows = [json.loads(l) for f in sorted(glob.glob(str(DIR / "batches/*.jsonl"))) for l in open(f)]
    df = pd.DataFrame(rows)
    g1 = pd.read_parquet("data/dev/gold/gold_week_20261012.parquet", columns=["id", "crawl_time"])
    g2 = pd.read_parquet("data/dev/gold2/sample.parquet", columns=["id", "crawl_time"])
    df = df.merge(pd.concat([g1, g2]), on="id", how="left")
    return df.sort_values("crawl_time", kind="stable").reset_index(drop=True)


def test_cls(df: pd.DataFrame, concurrency: int) -> None:
    states = [{"title": r.title, "source": r.source, "url_words": slug(r.url), "date": r.date,
               "locations": r.locations, "organizations": r.organizations} for r in df.itertuples()]
    t0 = time.perf_counter()
    res = asyncio.run(run(states, Q, concurrency))
    out = []
    for gid, r in zip(df["id"], res):
        if isinstance(r, Exception):
            out.append({"id": gid, "error": type(r).__name__})
            continue
        a = r.answers
        out.append({"id": gid, "error": None,
                    "jev_impact": a["impact"].choice, "impact_conf": round(a["impact"].confidence, 3),
                    **{f"p_{k}": round(v, 3) for k, v in a["impact"].probabilities.items()},
                    "jev_evidence": a["evidence"].choice, "evidence_conf": round(a["evidence"].confidence, 3)})
    out = pd.DataFrame(out)
    out.to_parquet(DIR / "jev_cls.parquet", index=False)
    print(f"cls: {len(out)} in {time.perf_counter() - t0:.0f}s, failed {int(out['error'].notna().sum())}")


def test_link(df: pd.DataFrame, concurrency: int) -> None:
    from try_jev_events import ask_same_event, decide, embed, find_candidates, union_find
    d = df.rename(columns={"source": "SourceCommonName"})
    vecs = embed(d["title"].tolist())
    cands = find_candidates(d, vecs)
    jev = asyncio.run(ask_same_event(d, cands, concurrency))
    rows = {"id": d["id"]}
    for p_none in (0.2, 0.3, 0.4, 0.5):
        dec = decide(cands, jev, auto_sim=0.9, max_p_none=p_none)
        links = [(i, int(j)) for i, j in enumerate(dec["link_to"]) if pd.notna(j)]
        rows[f"ev_jev_{p_none}"] = union_find(len(d), links)
    for sim in (0.75, 0.8, 0.85, 0.9):   # embedding-only baselines: link to the top candidate above `sim`
        links = [(i, cs[0][0]) for i, cs in enumerate(cands) if cs and cs[0][1] >= sim]
        rows[f"ev_emb_{sim}"] = union_find(len(d), links)
    pd.DataFrame(rows).to_parquet(DIR / "jev_link.parquet", index=False)
    print(f"link: saved {DIR}/jev_link.parquet")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--only", choices=["cls", "link"])
    p.add_argument("--concurrency", type=int, default=50)
    args = p.parse_args()
    df = items()
    print(f"{len(df)} articles")
    if args.only in (None, "cls"):
        test_cls(df, args.concurrency)
    if args.only in (None, "link"):
        test_link(df, args.concurrency)


if __name__ == "__main__":
    main()
