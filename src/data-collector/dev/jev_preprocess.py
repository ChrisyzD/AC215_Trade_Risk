"""Final Jev preprocessing config, assembled from the gold-week experiments (still experimental: lives in dev/).

One Jev call per article answers six questions:
  topic, affects_us_imports, instrument, stage   relevance filter (v3 in gold_jev_variants.py)
  impact                                         direct / indirect / none        (v2 + secondary-tariff fix)
  evidence                                       signal / decision / effect_report / commentary (v2 + boundary fix)
An article is kept when topic = trade measure, topic confidence >= KEEP_CONF and affects_us_imports >= KEEP_US
(thresholds chosen on the tune half of week 10/12, F1 0.90 there, 0.75-0.79 on the unseen week 9/21).

Events: try_jev_events.py step 1 (embedding candidates + Jev "same event?"), linked when P(none) <= LINK_P_NONE
(article-level linking beat event-level linking in test_jev_impact_v2.py: B3 F1 0.80 vs 0.75).

    set -a; source ../../.env; set +a
    uv run python dev/jev_preprocess.py --eval          # re-score the final questions on the 1,034 impact-gold articles
    uv run python dev/jev_preprocess.py --week data/dev/gold3   # frozen run on a held-out week sample
Output: --eval  data/dev/gold_impact/jev_cls_final.parquet
        --week  <dir>/jev_final.parquet (labels + event id per article)
"""

import argparse
import asyncio
import sys
import time
from pathlib import Path

import pandas as pd
from typesafe_sdk import Choice

sys.path.insert(0, str(Path(__file__).parent))
from gold_jev_variants import Q_NEW, run, slug  # noqa: E402
from test_jev_impact_v2 import Q2  # noqa: E402

KEEP_CONF, KEEP_US = 0.25, 0.40
LINK_P_NONE, LINK_AUTO_SIM = 0.4, 0.9

_impact = dict(Q2["impact"].criteria)
_impact["direct"] += (" Also direct: US tariffs or secondary tariffs on goods from countries that buy Russian or "
                      "Iranian oil (e.g. threatened 100% tariffs on India or China), and waivers or delays of them; "
                      "US licences or waivers letting specific firms' goods be bought (e.g. a Lukoil waiver).")
_impact["indirect"] = _impact["indirect"].replace(
    "US sanctions on third-country shipping or buyers (shadow-fleet tankers, buyers of Iranian or Russian oil) that move world prices",
    "US sanctions on third-country shipping (shadow-fleet tankers, vessels, airlines) that put no tariff or ban on goods "
    "entering the US but move world prices")
_evidence = dict(Q2["evidence"].criteria)
_evidence["effect_report"] += (" Reactions of affected firms, farmers, consumers or markets to a measure that already "
                               "applies are effect_report, not commentary.")
_evidence["signal"] += " A government or official stating what it will do next is a signal."
_evidence["commentary"] = ("Opinion, analysis, explainers or interviews by commentators about a measure that is already "
                           "known, with no new step and no reported effect. Politicians criticising a measure without a "
                           "concrete step (no bill, letter or vote) is commentary.")

QUESTIONS = {
    **Q_NEW,
    "impact": Choice(instructions=Q2["impact"].instructions, criteria=_impact),
    "evidence": Choice(instructions=Q2["evidence"].instructions, criteria=_evidence),
}


def state(title, source, url, locations=(), organizations=(), date=None) -> dict:
    s = {"title": title, "source": source, "url_words": slug(url),
         "locations": list(locations), "organizations": list(organizations)}
    if date:
        s["date"] = date
    return s


def parse(r) -> dict:
    a = r.answers
    topic = a["topic"].choice
    keep = (topic == "trade_measure" and a["topic"].confidence >= KEEP_CONF
            and a["affects_us_imports"].noul >= KEEP_US)
    return {"topic": topic, "topic_conf": round(a["topic"].confidence, 3),
            "us_imports": round(a["affects_us_imports"].noul, 3), "keep": keep,
            "instrument": a["instrument"].choice, "stage": a["stage"].choice,
            "impact": a["impact"].choice, "impact_conf": round(a["impact"].confidence, 3),
            "evidence": a["evidence"].choice, "evidence_conf": round(a["evidence"].confidence, 3)}


def label(states: list[dict], concurrency: int = 50) -> list[dict]:
    res = asyncio.run(run(states, QUESTIONS, concurrency))
    return [{"error": type(r).__name__} if isinstance(r, Exception) else {"error": None, **parse(r)} for r in res]


def run_week(d: Path, concurrency: int) -> None:
    """Labels for every sampled article, then event linking among the articles Jev calls a trade measure."""
    from try_jev_events import ask_same_event, decide, embed, find_candidates, union_find
    from week2_sample import names
    S = pd.read_parquet(d / "sample.parquet").sort_values("crawl_time", kind="stable").reset_index(drop=True)
    t0 = time.perf_counter()
    lab = pd.DataFrame(label([state(r.title, r.SourceCommonName, r.DocumentIdentifier, names(r.Locations, loc=True),
                                    names(r.Organizations), str(r.crawl_time)[:10]) for r in S.itertuples()], concurrency))
    lab["id"] = S["id"].values
    print(f"labels: {len(lab)} in {time.perf_counter() - t0:.0f}s, failed {int(lab['error'].notna().sum())}, "
          f"kept {int(lab['keep'].sum())}")
    m = lab["topic"].eq("trade_measure").to_numpy()
    L = S[m].reset_index(drop=True)
    vecs = embed(L["title"].tolist())
    cands = find_candidates(L, vecs)
    jev = asyncio.run(ask_same_event(L, cands, concurrency))
    dec = decide(cands, jev, auto_sim=LINK_AUTO_SIM, max_p_none=LINK_P_NONE)
    ev = union_find(len(L), [(i, int(j)) for i, j in enumerate(dec["link_to"]) if pd.notna(j)])
    lab = lab.merge(pd.DataFrame({"id": L["id"], "event": [f"e{e}" for e in ev]}), on="id", how="left")
    lab.to_parquet(d / "jev_final.parquet", index=False)
    print(f"events: {len(set(ev))} among {len(L)} trade-measure articles -> {d}/jev_final.parquet")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--eval", action="store_true")
    p.add_argument("--week", help="folder with sample.parquet from week2_sample.py")
    p.add_argument("--concurrency", type=int, default=50)
    args = p.parse_args()
    if args.week:
        run_week(Path(args.week), args.concurrency)
        return
    if not args.eval:
        p.print_help()
        return
    from test_jev_impact import DIR, items
    df = items()
    t0 = time.perf_counter()
    out = label([state(r.title, r.source, r.url, r.locations, r.organizations, r.date) for r in df.itertuples()],
                args.concurrency)
    out = pd.DataFrame(out).assign(id=df["id"].values).rename(columns={"impact": "jev_impact", "evidence": "jev_evidence"})
    out.to_parquet(DIR / "jev_cls_final.parquet", index=False)
    print(f"final: {len(out)} in {time.perf_counter() - t0:.0f}s, failed {int(out['error'].notna().sum())}, "
          f"kept {int(out['keep'].sum())}")


if __name__ == "__main__":
    main()
