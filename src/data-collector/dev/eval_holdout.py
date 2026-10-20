"""Score a frozen jev_preprocess.py run against a blind gold week (nothing is tuned here).

The gold sample is stratified by what each method keeps; `weight` = stratum size / sample size, so the
relevance scores below estimate the whole week, not just the sample. 95% intervals: stratified bootstrap.

Run from src/data-collector:
    uv run python dev/jev_preprocess.py --week data/dev/gold3          # produces jev_final.parquet
    uv run python dev/eval_holdout.py --gold dev/gold/week_20260928.csv \
        --jev data/dev/gold3/jev_final.parquet --events dev/gold/event_map_20260928.jsonl
"""

import argparse
import json

import numpy as np
import pandas as pd


def score(d: pd.DataFrame, keep: str, y: str = "relevant"):
    w, k, t = d["weight"], d[keep].astype(float), d[y].astype(float)
    tp, fp, fn = (w * k * t).sum(), (w * k * (1 - t)).sum(), (w * (1 - k) * t).sum()
    p = tp / (tp + fp) if tp + fp else np.nan
    r = tp / (tp + fn) if tp + fn else np.nan
    return p, r, 2 * p * r / (p + r) if p + r else np.nan, tp + fp


def bootstrap(d: pd.DataFrame, keep: str, n: int = 500):
    rng = np.random.default_rng(0)
    groups = [g for _, g in d.groupby("stratum")]
    runs = [score(pd.concat([g.iloc[rng.integers(0, len(g), len(g))] for g in groups]), keep)[:3] for _ in range(n)]
    return np.nanpercentile(np.array(runs), [2.5, 97.5], axis=0)


def kappa(a: pd.Series, b: pd.Series):
    a, b = a.astype(str), b.astype(str)
    po = (a == b).mean()
    pe = sum((a == c).mean() * (b == c).mean() for c in set(a) | set(b))
    return po, (po - pe) / (1 - pe)


def bcubed(gold: np.ndarray, pred: np.ndarray):
    p = r = 0.0
    for i in range(len(gold)):
        same_p, same_g = pred == pred[i], gold == gold[i]
        p += (same_p & same_g).sum() / same_p.sum()
        r += (same_p & same_g).sum() / same_g.sum()
    p, r = p / len(gold), r / len(gold)
    return p, r, 2 * p * r / (p + r)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", required=True)
    ap.add_argument("--jev", required=True)
    ap.add_argument("--events", help="measure_name -> event_id map, for the linking score")
    args = ap.parse_args()

    G = pd.read_csv(args.gold)
    J = pd.read_parquet(args.jev).add_prefix("j_").rename(columns={"j_id": "id"})
    X = G.merge(J, on="id", how="left")
    X["m_ours_jev"] = X["m_ours_rule"] & X["j_keep"].fillna(False).astype(bool)
    print(f"{len(X)} gold items, estimated relevant stories in the week: {(X.weight * X.relevant).sum():,.0f}")

    print("\nrelevance (population-weighted, 95% bootstrap interval)")
    for name, k in (("coarse rule", "m_ours_rule"), ("coarse rule + Jev", "m_ours_jev"),
                    ("haolin strict rule", "m_haolin"), ("cqiao theme filter", "m_cqiao")):
        p, r, f, kept = score(X, k)
        c = bootstrap(X, k)
        print(f"  {name:20s} kept {kept:8,.0f}  P {p:.2f} [{c[0,0]:.2f}-{c[1,0]:.2f}]  "
              f"R {r:.2f} [{c[0,1]:.2f}-{c[1,1]:.2f}]  F1 {f:.2f} [{c[0,2]:.2f}-{c[1,2]:.2f}]")

    T = X[X.trade_measure & X.j_stage.notna()]
    print(f"\nlabels on gold trade-measure articles (n={len(T)}, unweighted)")
    for f in ("impact", "evidence", "stage"):
        if f in T and T[f].notna().all():
            po, k = kappa(T[f], T[f"j_{f}"])
            print(f"  {f:9s} accuracy {po:.2f}  kappa {k:.2f}")

    if args.events and "measure_name" in X:
        M = pd.DataFrame([json.loads(l) for l in open(args.events)])
        E = X[X.trade_measure].merge(M, on="measure_name")
        E = E[E.j_event.notna() & ~E.event_id.str.startswith("generic_")]
        p, r, f = bcubed(E.event_id.to_numpy(), E.j_event.to_numpy())
        print(f"\nevent linking (n={len(E)}, {E.event_id.nunique()} gold events)  B3 P {p:.2f}  R {r:.2f}  F1 {f:.2f}")


if __name__ == "__main__":
    main()
