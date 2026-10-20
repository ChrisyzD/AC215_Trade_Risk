"""Score layers 1 (coarse rule) and 2 (Jev) of the news filter against a v2-scope gold week. Nothing is tuned here.

Gold = the stratified week sample (week_YYYYMMDD.csv: weight, which methods keep each article) joined with the v2
labels (scope_week_YYYYMMDD.jsonl, see GUIDELINES_v2_scope.md). `weight` = stratum size / sample size, so weighted
numbers estimate the whole week; unweighted numbers count the 1,500 sampled articles. Relevant = policy or disruption.

Both layers are judged on recall (do they lose relevant stories?) and on how much they cut. Precision is the job of the
next layer (LLM) and is shown only for reference.

Run from src/data-collector:
    uv run python dev/eval_scope.py --week 20260928 --jev data/dev/gold3/jev_v2scope.parquet
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from jev_v2_scope import KEEP_MIN, disruption_kw  # noqa: E402

GOLD = Path(__file__).parent / "gold"


def recall(d: pd.DataFrame, keep: pd.Series, weighted: bool = True) -> float:
    w = d["weight"] if weighted else 1.0
    return float((w * (keep & d.rel)).sum() / (w * d.rel).sum())


def bootstrap_recall(d: pd.DataFrame, col: str, n: int = 500):
    rng = np.random.default_rng(0)
    groups = [g for _, g in d.groupby("stratum")]
    r = []
    for _ in range(n):
        b = pd.concat([g.iloc[rng.integers(0, len(g), len(g))] for g in groups])
        r.append(recall(b, b[col]))
    return np.nanpercentile(r, [2.5, 97.5])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", required=True, help="e.g. 20260928")
    ap.add_argument("--jev", required=True)
    args = ap.parse_args()

    G = pd.read_csv(GOLD / f"week_{args.week}.csv")
    L = pd.DataFrame([json.loads(x) for x in open(GOLD / f"scope_week_{args.week}.jsonl")])
    X = G.merge(L[["id", "category", "products"]], on="id", how="left")
    J = pd.read_parquet(args.jev)
    X = X.merge(J.rename(columns={c: "j_" + c for c in J.columns if c != "id"}), on="id", how="left")
    X["rel"] = X.category.ne("none")
    kw = pd.Series([disruption_kw(t, u) for t, u in zip(X.title, X.url)], index=X.index)
    X["coarse"] = X.m_ours_rule | X.m_cqiao | kw
    p_rel = 1 - X.j_p_none                     # same keep rule as jev_v2_scope.parse (older runs lack j_keep)
    X["jev"] = X.coarse & ((p_rel >= KEEP_MIN) | (X.j_trade_effect >= KEEP_MIN)).fillna(False)

    W = X.weight
    print(f"week {args.week}: {len(X)} gold articles, ~{W.sum():,.0f} unique English articles in the week, "
          f"~{(W * X.rel).sum():,.0f} relevant (policy {(W * X.category.eq('policy')).sum():,.0f}, "
          f"disruption {(W * X.category.eq('disruption')).sum():,.0f})\n")

    print(f"  {'layer':26s}{'kept/week':>11s}{'recall':>9s}{'95% CI':>14s}{'unweighted':>12s}{'precision':>11s}")
    for name, col in (("1 coarse rule", "coarse"), ("1+2 coarse rule + Jev", "jev"),
                      ("baseline: strict keywords", "m_haolin"), ("baseline: GDELT themes", "m_cqiao")):
        k = X[col].astype(bool)
        lo, hi = bootstrap_recall(X, col)
        prec = (W * (k & X.rel)).sum() / (W * k).sum()
        print(f"  {name:26s}{(W * k).sum():11,.0f}{recall(X, k):9.2f}   [{lo:.2f}-{hi:.2f}]"
              f"{recall(X, k, False):12.2f}{prec:11.2f}")

    C = X[X.coarse]
    print(f"\nlayer 2 alone (Jev, threshold {KEEP_MIN}): keeps {(C.weight * C.jev).sum() / C.weight.sum():.0%} of the "
          f"coarse candidates; recall among them {recall(C, C.jev):.2f} weighted, {recall(C, C.jev, False):.2f} unweighted")
    for c in ("policy", "disruption"):
        S = C[C.category.eq(c)]
        print(f"  {c:10s} n={len(S):3d}  recall {S.jev.mean():.2f} (unweighted)")
    lost = C[C.rel & ~C.jev]
    if len(lost):
        print("  lost by Jev:", " | ".join(lost.title.str[:70]))

    T = X[X.jev & X.rel]
    sec = np.mean([s in list(p) if len(p) else s == "other" for s, p in zip(T.j_sector, T.products)])
    print(f"\ntags on the {len(T)} relevant kept articles: category {(T.j_category == T.category).mean():.2f}, "
          f"sector in gold products {sec:.2f}")


if __name__ == "__main__":
    main()
