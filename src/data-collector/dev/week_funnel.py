"""Experiment: one week of GKG through the funnel  clean -> loose rule -> Jev.

  1. clean        unescape titles, keep English, drop empty
  2. loose rule   any trade theme OR a broad trade word in the title (high recall, no market filter)
  3. dedupe       one row per normalised title across the whole week (n_copies = syndication count)
  4. Jev          4 questions per article (topic, affects_us_imports, instrument, stage)
  5. audit        Jev also judges a random sample of what the loose rule THREW AWAY,
                  to estimate how many relevant stories the coarse filter loses

Jev labels are saved in chunks, so an interrupted run resumes where it stopped.

Run from src/data-collector:
    set -a; source ../../.env; set +a
    uv run python dev/week_funnel.py --no-jev            # funnel counts only, no API calls (~2-4 min)
    uv run python dev/week_funnel.py                     # full run
    uv run python dev/week_funnel.py --start 20261012 --end 20261018

Output: data/dev/week/candidates.parquet, audit.parquet, jev_labels.parquet, relevant.csv
"""

import argparse
import asyncio
import math
import time
from pathlib import Path

import pandas as pd

from try_jev_all import QUESTIONS, clean_title, dedupe_key, looks_english
from try_jev_vs_rules import COLS, LOOSE_KW, STRONG, WEAK, has_theme, names

OUT = Path("data/dev/week")
AUDIT_RATE = 0.005   # share of rejected articles sent to Jev for the recall audit
CHUNK = 5000


def scan(start: str, end: str, seed: int) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Read every batch once; keep loose-rule candidates and a small random sample of the rest."""
    files = sorted(f for f in Path("data/clean/gkg").glob("*.parquet") if start <= f.stem[:8] <= end)
    keep, audit, n = [], [], {"batches": len(files), "all": 0, "english": 0, "loose": 0}
    t0 = time.perf_counter()
    for i, f in enumerate(files):
        df = pd.read_parquet(f, columns=COLS)
        n["all"] += len(df)
        df["title"] = df["title"].map(clean_title)
        df = df[df["title"].map(looks_english) & ~df["title"].str.match(r"(?i)https?://|www\.")]
        n["english"] += len(df)
        loose = has_theme(df["Themes"], STRONG | WEAK) | df["title"].str.contains(LOOSE_KW)
        n["loose"] += int(loose.sum())
        keep.append(df[loose])
        audit.append(df[~loose].sample(frac=AUDIT_RATE, random_state=seed + i))
        if (i + 1) % 96 == 0:
            print(f"  read {i + 1}/{len(files)} batches ({time.perf_counter() - t0:.0f}s)")
    return pd.concat(keep, ignore_index=True), pd.concat(audit, ignore_index=True), n


def dedupe(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["_key"] = df["title"].map(dedupe_key)
    df = df.sort_values("crawl_time", kind="stable")
    df["n_copies"] = df.groupby("_key")["_key"].transform("size")
    return df.drop_duplicates("_key", keep="first").drop(columns="_key").reset_index(drop=True)


def state(r) -> dict:
    return {"title": r["title"], "source": r["SourceCommonName"],
            "locations": names(r["Locations"], 8, loc=True), "organizations": names(r["Organizations"], 8)}


async def _judge(states: list[dict], concurrency: int) -> list:
    from typesafe_sdk import AsyncTypeSafeClient
    sem = asyncio.Semaphore(concurrency)
    async with AsyncTypeSafeClient() as client:
        async def one(s):
            async with sem:
                return await client.system_one(state=s, questions=QUESTIONS)
        return await asyncio.gather(*(one(s) for s in states), return_exceptions=True)


def to_row(gid: str, r) -> dict:
    if isinstance(r, Exception):
        return {"GKGRECORDID": gid, "error": type(r).__name__}
    a = r.answers
    return {"GKGRECORDID": gid, "topic": a["topic"].choice, "topic_conf": round(a["topic"].confidence, 2),
            "us_imports": round(a["affects_us_imports"].noul, 2), "instrument": a["instrument"].choice,
            "stage": a["stage"].choice, "error": None}


def judge_all(df: pd.DataFrame, path: Path, concurrency: int) -> pd.DataFrame:
    """Judge rows not yet in `path`, CHUNK at a time; failed rows are retried on the next run."""
    done = pd.read_parquet(path) if path.exists() else pd.DataFrame(columns=["GKGRECORDID", "error"])
    done = done[done["error"].isna()]
    todo = df[~df["GKGRECORDID"].isin(done["GKGRECORDID"])]
    print(f"Jev -> {path.name}: {len(done)} already judged, {len(todo)} to go")
    t0 = time.perf_counter()
    for i in range(0, len(todo), CHUNK):
        part = todo.iloc[i:i + CHUNK]
        res = asyncio.run(_judge([state(r) for _, r in part.iterrows()], concurrency))
        rows = pd.DataFrame([to_row(g, r) for g, r in zip(part["GKGRECORDID"], res)])
        done = pd.concat([done, rows], ignore_index=True)
        done.to_parquet(path, index=False)
        el = time.perf_counter() - t0
        bad = int(rows["error"].notna().sum())
        print(f"  {min(i + CHUNK, len(todo))}/{len(todo)}  {el:.0f}s" + (f"  FAILED {bad}/{len(part)}" if bad else ""))
    n_bad = int(done["error"].notna().sum())
    if n_bad:
        print(f"  !! {n_bad} rows failed: {done['error'].value_counts().to_dict()} (rerun to retry them)")
    return df.merge(done, on="GKGRECORDID", how="left")


def fix_labels(df: pd.DataFrame) -> int:
    """Force labels that contradict each other into a consistent state; return how many rows changed."""
    nt = df["topic"].eq("not_trade") & (df["instrument"].ne("none") | df["stage"].ne("not_applicable"))
    df.loc[nt, ["instrument", "stage"]] = ["none", "not_applicable"]
    no_measure = df["instrument"].eq("none") & df["stage"].notna() & df["stage"].ne("not_applicable")
    df.loc[no_measure, "stage"] = "not_applicable"
    return int(nt.sum() + no_measure.sum())


def binom_upper(k: int, n: int, alpha: float = 0.05) -> float:
    """One-sided exact (Clopper-Pearson) upper bound on a binomial rate; k=0 gives ~3/n."""
    if n == 0:
        return 1.0
    def cdf(p):
        return sum(math.comb(n, i) * p**i * (1 - p)**(n - i) for i in range(k + 1))
    lo, hi = k / n, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if cdf(mid) > alpha else (lo, mid)
    return hi


def is_relevant(df: pd.DataFrame, min_conf: float, min_us: float) -> pd.Series:
    return df["topic"].eq("tariff_policy") & df["topic_conf"].ge(min_conf) & df["us_imports"].ge(min_us)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--start", default="20261012")
    p.add_argument("--end", default="20261018")
    p.add_argument("--no-jev", action="store_true")
    p.add_argument("--concurrency", type=int, default=50)
    p.add_argument("--min-conf", type=float, default=0.8)
    p.add_argument("--min-us", type=float, default=0.5)
    p.add_argument("--seed", type=int, default=215)
    args = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    cand, audit, n = scan(args.start, args.end, args.seed)
    cand, audit = dedupe(cand), dedupe(audit)
    cand.drop(columns=["Themes"]).to_parquet(OUT / "candidates.parquet", index=False)
    audit.drop(columns=["Themes"]).to_parquet(OUT / "audit.parquet", index=False)

    print(f"\n== funnel {args.start}-{args.end} ==")
    print(f"batches            {n['batches']}")
    print(f"all rows           {n['all']:,}")
    print(f"english, non-empty {n['english']:,}")
    print(f"loose rule         {n['loose']:,}  ({n['loose'] / n['english']:.1%})")
    print(f"  after dedupe     {len(cand):,}   <- sent to Jev")
    print(f"audit sample       {len(audit):,}   (of {n['english'] - n['loose']:,} rejected, rate {AUDIT_RATE})")
    if args.no_jev:
        return

    cand = judge_all(cand, OUT / "jev_labels.parquet", args.concurrency)
    audit = judge_all(audit, OUT / "jev_audit.parquet", args.concurrency)
    for name, d in (("candidates", cand), ("audit", audit)):
        k = fix_labels(d)
        if k:
            print(f"fixed {k:,} contradictory labels in {name} (not_trade / instrument=none -> stage not_applicable)")
    odd = cand["stage"].eq("not_applicable") & cand["instrument"].ne("none") & cand["topic"].eq("tariff_policy")
    print(f"tariff_policy with a measure but stage=not_applicable: {int(odd.sum()):,} (left as is, worth a look)")
    cand["relevant"] = is_relevant(cand, args.min_conf, args.min_us)
    audit["relevant"] = is_relevant(audit, args.min_conf, args.min_us)

    print("\ntopic:", cand["topic"].value_counts().to_dict())
    print(f"tariff_policy {int(cand['topic'].eq('tariff_policy').sum()):,}   "
          f"relevant (conf>={args.min_conf}, us>={args.min_us}) {int(cand['relevant'].sum()):,}")

    # Compare in raw rows (before dedupe): audit and kept both weighted by n_copies.
    rejected = n["english"] - n["loose"]
    lost = int(audit["relevant"].sum())
    k = int(audit.loc[audit["relevant"], "n_copies"].sum())
    m = int(audit["n_copies"].sum())
    kept = int(cand.loc[cand["relevant"], "n_copies"].sum())
    est, upper = k / m * rejected, binom_upper(k, m) * rejected
    print(f"\n== recall audit: Jev on {len(audit):,} unique rejected titles ({m:,} rows) ==")
    print(f"tariff_policy {int(audit['topic'].eq('tariff_policy').sum())}, relevant {lost}")
    print(f"relevant rows lost by loose rule: est {est:,.0f}, 95% upper {upper:,.0f}   (kept {kept:,} relevant rows)")
    print(f"recall: est {kept / (kept + est):.1%}, 95% lower bound {kept / (kept + upper):.1%}")
    pd.set_option("display.width", 220)
    pd.set_option("display.max_colwidth", 90)
    view = ["title", "n_copies", "topic_conf", "us_imports", "instrument", "stage"]
    if lost:
        print(audit[audit["relevant"]][view].to_string())

    rel = cand[cand["relevant"]].copy()
    rel["day"] = pd.to_datetime(rel["crawl_time"], utc=True).dt.strftime("%m-%d")
    print("\nrelevant per day:", rel["day"].value_counts().sort_index().to_dict())
    print("\ninstrument x stage (relevant):")
    print(pd.crosstab(rel["instrument"], rel["stage"]).to_string())
    print("\n== top 30 relevant by syndication ==")
    print(rel.sort_values(["n_copies", "us_imports"], ascending=False).head(30)[["day", *view]].to_string())

    rel.drop(columns=["Locations", "Organizations"]).to_csv(OUT / "relevant.csv", index=False)
    print(f"\nsaved {OUT}/relevant.csv")


if __name__ == "__main__":
    main()
