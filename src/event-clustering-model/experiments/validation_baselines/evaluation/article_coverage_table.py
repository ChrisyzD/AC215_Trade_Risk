"""Article coverage table for the article-level report, from the dual-annotator agreement tables (no prediction, no score).

covered_pairs  = candidate pairs judged by BOTH annotators that involve a mention of the article (a pair counts for both of its articles);
disagreements  = of those, pairs on which exactly one annotator said SAME_EVENT (SAME versus not-SAME disagreement).

    python article_coverage_table.py --agreement <exports/validation-dual-v1/agreement> --out reports/article_coverage.csv
"""
import argparse
import csv
from collections import Counter
from pathlib import Path

import pandas as pd

from trade_risk_event_clustering_model import io


def main(agreement: Path, out: Path) -> dict:
    run, _ = io.current(Path(agreement))
    P = pd.read_parquet(run / "pair_agreement.parquet")
    P = P[P["both_judged"]]
    same = (P["relation_grok"] == "SAME_EVENT") != (P["relation_opus"] == "SAME_EVENT")
    covered, disagree = Counter(), Counter()
    for a, b, d in zip(P["article_a"], P["article_b"], same):
        for x in {a, b}:
            covered[x] += 1
            disagree[x] += int(d)
    M = pd.read_parquet(run / "mention_agreement.parquet")
    arts = sorted(set(M["article_id"]))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["article_id", "covered_pairs", "disagreements"])
        for x in arts:
            w.writerow([x, covered[x], disagree[x]])
    c = pd.Series([covered[x] for x in arts])
    return {"articles": len(arts), "covered_pairs_quantiles": {str(q): float(c.quantile(q)) for q in (0, .05, .1, .25, .5, .75, 1)},
            "articles_with_disagreement": int(sum(1 for x in arts if disagree[x] > 0))}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--agreement", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print(main(Path(a.agreement), Path(a.out)))
