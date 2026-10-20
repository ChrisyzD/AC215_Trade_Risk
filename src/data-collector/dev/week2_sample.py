"""Out-of-time test week: build the deduped frame for one week, flag what each method keeps, and draw a
stratified sample for blind gold labeling. Nothing here calls Jev and nothing is tuned on this week.

Strata (by what the methods keep, never by Jev): R/N = our coarse rule (loose + extra words) yes/no,
H/h = haolin strict rule, C/c = cqiao theme filter; N_nonen = non-English titles. Weights = stratum size / sample size.

    uv run python dev/week2_sample.py --start 20260921 --end 20260927
Output: data/dev/gold2/frame.parquet, sample.parquet, batches/batch_XX.jsonl (50 items each, no method flags)
"""

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from gold_tune import EXTRA_KW  # noqa: E402
from try_jev_all import clean_title, dedupe_key, looks_english  # noqa: E402
from try_jev_vs_rules import EU_FIPS, LOOSE_KW, MARKET_RE, STRICT_KW, STRONG, WEAK, has_theme  # noqa: E402

CQIAO_THEMES = frozenset({"WB_698_TRADE", "ECON_TRADE_DISPUTE", "EPU_CATS_TRADE_POLICY",
                          "WB_775_TRADE_POLICY_AND_INTEGRATION", "WB_772_TRADE_FACILITATION_AND_LOGISTICS",
                          "WB_2601_TRADE_LINKAGES_SPILLOVERS_AND_CONNECTIVITY", "WB_2290_OIL_AND_GAS_EXPORT",
                          "WB_167_PORTS", "SANCTIONS"})
COLS = ["GKGRECORDID", "SourceCommonName", "DocumentIdentifier", "Themes", "V2Themes", "Locations",
        "Organizations", "title", "crawl_time"]
ALLOC = {"RHC": 250, "RHc": 120, "RhC": 400, "Rhc": 280, "C_only": 150, "N_rest": 250, "N_nonen": 50}
OUT = Path("data/dev/gold2")  # override with --out


def v2themes(s: pd.Series) -> pd.Series:
    return s.fillna("").map(lambda v: {t.split(",")[0] for t in v.split(";") if t})


def names(field, n=8, loc=False):
    if not isinstance(field, str):
        return []
    out = [(i.split("#")[1] if loc and "#" in i else i).strip() for i in field.split(";")]
    return list(dict.fromkeys(x for x in out if x))[:n]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--start", default="20260921")
    p.add_argument("--end", default="20260927")
    p.add_argument("--seed", type=int, default=921)
    p.add_argument("--out", default=str(OUT))
    p.add_argument("--prefix", default="w", help="id prefix, so ids never collide across weeks")
    args = p.parse_args()
    out_dir = Path(args.out)
    files = sorted(f for f in Path("data/clean/gkg").glob("*.parquet") if args.start <= f.stem[:8] <= args.end)
    print(f"{len(files)} batches")

    parts = []
    for f in files:
        df = pd.read_parquet(f, columns=COLS)
        df["title"] = df["title"].map(clean_title)
        df = df[df["title"] != ""]
        df["english"] = df["title"].map(looks_english)
        t = df["title"]
        df["ours_rule"] = df["english"] & (has_theme(df["Themes"], STRONG | WEAK) | t.str.contains(LOOSE_KW)
                                           | t.str.contains(EXTRA_KW))
        df["haolin"] = (has_theme(df["Themes"], STRONG) | t.str.contains(STRICT_KW)) \
            & df["Locations"].fillna("").str.contains(MARKET_RE)
        df["cqiao"] = v2themes(df["V2Themes"]).map(lambda s: bool(s & CQIAO_THEMES))
        parts.append(df.drop(columns=["Themes", "V2Themes"]))
    F = pd.concat(parts, ignore_index=True)
    n_rows = len(F)
    F["key"] = F["title"].map(dedupe_key)
    F = F.sort_values("crawl_time", kind="stable")
    agg = F.groupby("key").agg(n_copies=("key", "size"), ours_rule=("ours_rule", "any"),
                               haolin=("haolin", "any"), cqiao=("cqiao", "any"))
    F = F.drop_duplicates("key").drop(columns=["ours_rule", "haolin", "cqiao"]).merge(agg, on="key")

    def stratum(r):
        if not r.english:
            return "N_nonen"
        if r.ours_rule:
            return "R" + ("H" if r.haolin else "h") + ("C" if r.cqiao else "c")
        return "C_only" if r.cqiao else "N_rest"
    F["stratum"] = [stratum(r) for r in F.itertuples()]
    out_dir.mkdir(parents=True, exist_ok=True)
    F.to_parquet(out_dir / "frame.parquet", index=False)
    print(f"{n_rows:,} rows -> {len(F):,} unique titles")
    print(F["stratum"].value_counts().to_string())

    S = []
    for st, k in ALLOC.items():
        g = F[F.stratum == st]
        s = g.sample(n=min(k, len(g)), random_state=args.seed)
        s["weight"] = len(g) / max(len(s), 1)
        S.append(s)
    # haolin-only items outside our rule are rare; take them all so recall vs haolin is measurable
    hn = F[(F.stratum.isin(["C_only", "N_rest"])) & F.haolin & ~F.index.isin(pd.concat(S).index)]
    S = pd.concat(S + [hn.assign(weight=1.0, stratum="H_noRule")]).sample(frac=1, random_state=args.seed)
    S["id"] = [f"{args.prefix}{i:04d}" for i in range(1, len(S) + 1)]
    S.to_parquet(out_dir / "sample.parquet", index=False)
    print(f"sample {len(S)}  (weights sum {S.weight.sum():,.0f})")

    bdir = out_dir / "batches"
    bdir.mkdir(exist_ok=True)
    rows = [{"id": r.id, "title": r.title, "source": r.SourceCommonName, "url": r.DocumentIdentifier,
             "locations": names(r.Locations, loc=True), "organizations": names(r.Organizations),
             "date": str(r.crawl_time)[:10]} for r in S.itertuples()]
    for b in range(0, len(rows), 50):
        with open(bdir / f"batch_{b // 50:02d}.jsonl", "w") as f:
            f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in rows[b:b + 50])
    print(f"{(len(rows) + 49) // 50} batches in {bdir}")


if __name__ == "__main__":
    main()
