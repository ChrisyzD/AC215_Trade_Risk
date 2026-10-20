"""Tune the preprocessing on the gold week without fitting to the numbers we report.

Gold is split 50/50 inside every stratum (fixed by hashing the id): thresholds and keywords are chosen on
`tune`, scores are reported on `test`. Weights stay the sampling weights, so P/R/F1 estimate the whole week.

    uv run python dev/gold_tune.py                       # current Jev labels in the gold file
    uv run python dev/gold_tune.py --labels data/dev/gold/jev_v2.parquet   # a rerun from gold_jev_variants.py
"""

import argparse
import hashlib
import re

import numpy as np
import pandas as pd

GOLD = "dev/gold/week_20261012.csv"

# Extra coarse-rule words: things the gold week showed the loose rule misses (deal / waiver phrasing)
EXTRA_KW = re.compile(
    r"(?i)\b(?:(?:oil|diesel|gas|lng|energy|fuel|grain|steel|chip|mineral)s? deals?|"
    r"waivers?|embargo(?:es)?|section (?:122|201|232|301)|de minimis|"
    r"export controls?|rare earths?|trade (?:truce|negotiat\w+|envoy|representative))\b"
)


def split(df: pd.DataFrame) -> pd.Series:
    h = df["id"].map(lambda s: int(hashlib.md5(s.encode()).hexdigest(), 16) % 2)
    return np.where(h == 0, "tune", "test")


def score(d: pd.DataFrame, keep: pd.Series, y: str = "relevant") -> dict:
    w, k, t = d["weight"], keep.astype(float), d[y].astype(float)
    tp, fp, fn = (w * k * t).sum(), (w * k * (1 - t)).sum(), (w * (1 - k) * t).sum()
    p = tp / (tp + fp) if tp + fp else np.nan
    r = tp / (tp + fn) if tp + fn else np.nan
    return {"kept": tp + fp, "P": p, "R": r, "F1": 2 * p * r / (p + r) if p + r else np.nan}


def jev_keep(d, rule, conf, us, topic_col="topic", conf_col="topic_conf", us_col="us_imports"):
    return rule & d[topic_col].eq("tariff_policy") & d[conf_col].ge(conf) & d[us_col].ge(us)


def fmt(s: dict) -> str:
    return f"kept {s['kept']:6.0f}  P {s['P']:.2f}  R {s['R']:.2f}  F1 {s['F1']:.2f}"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--no-rule", action="store_true", help="score Jev on every item, no coarse rule in front")
    p.add_argument("--labels", help="parquet with id + topic, topic_conf, us_imports (+ stage) from a Jev rerun")
    args = p.parse_args()

    G = pd.read_csv(GOLD)
    G["half"] = split(G)
    G["weight"] = G["weight"] * 2           # each half stands for the whole week
    if args.labels:
        L = pd.read_parquet(args.labels)
        G = G.drop(columns=[c for c in L.columns if c != "id" and c in G.columns]).merge(L, on="id", how="left")
        print(f"labels from {args.labels}: {L['topic'].notna().sum()} judged")
    T, S = G[G.half == "tune"], G[G.half == "test"]
    print(f"tune {len(T)}  test {len(S)}   est. relevant in week: tune {(T.weight*T.relevant).sum():.0f}  test {(S.weight*S.relevant).sum():.0f}")

    # --- 1. coarse rule recall, old vs old+extra ---------------------------------------------------
    print("\n== coarse rule ==")
    for name, d in (("tune", T), ("test", S)):
        old = d["m_ours_rule"]
        new = old | d["title"].str.contains(EXTRA_KW)
        for lab, k in (("loose", old), ("loose+extra", new)):
            s = score(d, k)
            print(f"  {name:4s} {lab:12s} {fmt(s)}")
    added = G[~G["m_ours_rule"] & G["title"].str.contains(EXTRA_KW)]
    print(f"  extra words add {len(added)} sampled items ({added.relevant.sum()} relevant), "
          f"~{(added.weight / 2).sum():,.0f} candidates/week")
    if len(added):
        print(added[["stratum", "relevant", "title"]].head(25).to_string(index=False))

    # --- 2. Jev thresholds: grid on tune, report on test -------------------------------------------
    has = G["topic"].notna()
    print(f"\n== Jev thresholds (labels on {int(has.sum())} of {len(G)} items) ==")
    grid = [(c, u) for c in np.arange(0.0, 0.95, 0.05) for u in np.arange(0.2, 0.85, 0.05)]
    rule_t = T["m_ours_rule"] if not args.labels else T["m_ours_rule"] | T["title"].str.contains(EXTRA_KW)
    rule_s = S["m_ours_rule"] if not args.labels else S["m_ours_rule"] | S["title"].str.contains(EXTRA_KW)
    if args.no_rule:
        rule_t, rule_s = T["id"].notna(), S["id"].notna()
    res = sorted(((score(T, jev_keep(T, rule_t, c, u))["F1"], c, u) for c, u in grid), reverse=True)
    best_f1, c, u = res[0]
    print(f"  best on tune: conf>={c:.2f} us>={u:.2f} (tune F1 {best_f1:.2f}); top 5:",
          [(round(a, 3), round(b, 2), round(e, 2)) for a, b, e in res[:5]])
    for lab, (cc, uu) in (("current 0.80/0.50", (0.8, 0.5)), (f"tuned {c:.2f}/{u:.2f}", (c, u))):
        print(f"  test {lab:20s} {fmt(score(S, jev_keep(S, rule_s, cc, uu)))}")

    # recall-leaning operating point: best precision subject to recall >= 0.9 on tune
    hi = [(score(T, jev_keep(T, rule_t, c2, u2)), c2, u2) for c2, u2 in grid]
    hi = [(s["P"], c2, u2) for s, c2, u2 in hi if s["R"] >= 0.9]
    if hi:
        _, c2, u2 = max(hi)
        print(f"  test recall>=0.9 point {c2:.2f}/{u2:.2f}: {fmt(score(S, jev_keep(S, rule_s, c2, u2)))}")

    # --- 3. field accuracy where gold and Jev both say it is a measure -----------------------------
    if "jev_stage" in G and "stage" in G:
        both = S[S["topic"].eq("tariff_policy") & S["trade_measure"]]
        for f, g in (("jev_stage", "stage"), ("jev_instrument", "instrument")):
            if f in both:
                acc = (both.weight * both[f].eq(both[g])).sum() / both.weight.sum()
                print(f"  test {f} accuracy (both say measure): {acc:.2f}")


if __name__ == "__main__":
    main()
