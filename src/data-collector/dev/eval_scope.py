"""Score a jev_v2_scope.py run against a v2-scope gold week (trade news for everyone; nothing is tuned here).

Gold = the stratified week sample (week_YYYYMMDD.csv: weight, which methods keep each article) joined with the v2
labels (scope_week_YYYYMMDD.jsonl, see GUIDELINES_v2_scope.md). `weight` = stratum size / sample size, so the scores
estimate the whole week. Relevant = category is policy or disruption.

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
from jev_v2_scope import KEEP_EFFECT, KEEP_P_REL, disruption_kw  # noqa: E402

GOLD = Path(__file__).parent / "gold"


def score(d: pd.DataFrame, keep: str, y: str):
    w, k, t = d["weight"], d[keep].astype(float), d[y].astype(float)
    tp, fp, fn = (w * k * t).sum(), (w * k * (1 - t)).sum(), (w * (1 - k) * t).sum()
    p = tp / (tp + fp) if tp + fp else np.nan
    r = tp / (tp + fn) if tp + fn else np.nan
    return p, r, (2 * p * r / (p + r) if p + r else np.nan), tp + fp


def bootstrap_f1(d: pd.DataFrame, keep: str, n: int = 500):
    rng = np.random.default_rng(0)
    groups = [g for _, g in d.groupby("stratum")]
    f = [score(pd.concat([g.iloc[rng.integers(0, len(g), len(g))] for g in groups]), keep, "rel")[2] for _ in range(n)]
    return np.nanpercentile(f, [2.5, 97.5])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", required=True, help="e.g. 20260928")
    ap.add_argument("--jev", required=True)
    args = ap.parse_args()

    G = pd.read_csv(GOLD / f"week_{args.week}.csv")
    L = pd.DataFrame([json.loads(x) for x in open(GOLD / f"scope_week_{args.week}.jsonl")])
    X = G.merge(L[["id", "category", "products", "affected_side"]], on="id", how="left")
    J = pd.read_parquet(args.jev)
    X = X.merge(J.rename(columns={c: "j_" + c for c in J.columns if c != "id"}), on="id", how="left")

    X["rel"], X["pol"], X["dis"] = X.category.ne("none"), X.category.eq("policy"), X.category.eq("disruption")
    X["coarse"] = X.m_ours_rule | X.m_cqiao | pd.Series([disruption_kw(t, u) for t, u in zip(X.title, X.url)], index=X.index)
    jev_keep = (1 - X.j_p_none >= KEEP_P_REL) & (X.j_trade_effect >= KEEP_EFFECT)   # same rule as j_keep
    X["ours"] = X.coarse & jev_keep.fillna(False)
    print(f"{len(X)} gold items; estimated relevant stories in the week: policy {(X.weight * X.pol).sum():,.0f}, "
          f"disruption {(X.weight * X.dis).sum():,.0f}")

    print("\nrelevant = policy or disruption (population-weighted)")
    for name, k in (("coarse rule", "coarse"), ("coarse rule + Jev", "ours"),
                    ("haolin strict rule", "m_haolin"), ("cqiao theme filter", "m_cqiao")):
        p, r, f, kept = score(X, k, "rel")
        lo, hi = bootstrap_f1(X, k)
        rp, rd = score(X, k, "pol")[1], score(X, k, "dis")[1]
        print(f"  {name:20s} kept {kept:8,.0f}  P {p:.2f}  R {r:.2f}  F1 {f:.2f} [{lo:.2f}-{hi:.2f}]  "
              f"recall: policy {rp:.2f}, disruption {rd:.2f}")

    T = X[X.ours & X.rel]
    cat = (T.j_category == T.category).mean()
    sec = np.mean([s in list(p) if len(p) else s == "other" for s, p in zip(T.j_sector, T.products)])
    side = (T.j_affected == T.affected_side).mean()
    print(f"\ntags on the {len(T)} relevant articles we keep: category {cat:.2f}, sector in gold products {sec:.2f}, "
          f"affected side {side:.2f}")
    print("\nunweighted, sample only: P %.2f  R %.2f" % ((X.ours & X.rel).sum() / X.ours.sum(),
                                                         (X.ours & X.rel).sum() / X.rel.sum()))


if __name__ == "__main__":
    main()
