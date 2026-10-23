"""Gold weeks: the stratified samples and their v2-scope labels, kept in src/data-collector/dev/gold/.

week_<date>.csv           1,500 sampled articles: stratum, weight (= stratum size / sample size), title, source,
                          url, crawl_time, and which existing filter keeps each one (m_ours_rule, m_cqiao, ...)
scope_week_<date>.jsonl   labels per GUIDELINES_v2_scope.md: trade_relevant, category, products, confidence
inputs_<date>.parquet     optional, made by `jev-lab build-inputs`: GKG Locations / Organizations per article

Relevant = category is policy or disruption.
"""

import json
from pathlib import Path

import pandas as pd

from trade_risk_processor.jev_lab.inputs import disruption_kw, names

TUNE_WEEK, TEST_WEEK = "20260921", "20260928"


def load(gold_dir: Path, week: str) -> pd.DataFrame:
    sample = gold_dir / f"week_{week}.csv"
    labels = gold_dir / f"scope_week_{week}.jsonl"
    if not sample.exists() or not labels.exists():
        raise SystemExit(f"gold week {week} not found in {gold_dir} (need {sample.name} and {labels.name})")
    G = pd.read_csv(sample, usecols=["id", "stratum", "weight", "title", "source", "url", "crawl_time",
                                     "m_ours_rule", "m_cqiao"])
    L = pd.DataFrame([json.loads(x) for x in open(labels)])[["id", "category", "products", "confidence"]]
    X = G.merge(L.rename(columns={"confidence": "label_confidence"}), on="id", how="left", validate="1:1")
    X["rel"] = X["category"].isin(["policy", "disruption"])
    kw = pd.Series([disruption_kw(t, u) for t, u in zip(X["title"], X["url"])], index=X.index)
    X["coarse"] = X["m_ours_rule"].astype(bool) | X["m_cqiao"].astype(bool) | kw
    extra = gold_dir / f"inputs_{week}.parquet"
    if extra.exists():
        X = X.merge(pd.read_parquet(extra), on="id", how="left")
    for c in ("locations", "organizations"):
        if c not in X:
            X[c] = None
    return X


def build_inputs(gold_dir: Path, week: str, clean_dir: Path) -> Path:
    """Add GKG Locations / Organizations to a gold week by matching URLs in the collector's clean Parquet.

    The frozen v2_scope result used them; without this file Jev sees title, source, URL words and date only.
    clean_dir must hold that week's batches (collect --backfill YYYYMMDD000000 YYYYMMDD+6 234500).
    """
    G = pd.read_csv(gold_dir / f"week_{week}.csv", usecols=["id", "url"])
    want = set(G["url"])
    start = pd.Timestamp(week)
    days = {(start + pd.Timedelta(days=i)).strftime("%Y%m%d") for i in range(7)}
    files = sorted(f for f in clean_dir.glob("*.parquet") if f.stem[:8] in days)
    if not files:
        raise SystemExit(f"no clean batches for the week of {week} in {clean_dir}")
    parts = []
    for f in files:
        df = pd.read_parquet(f, columns=["DocumentIdentifier", "Locations", "Organizations"])
        parts.append(df[df["DocumentIdentifier"].isin(want)])
    M = pd.concat(parts).drop_duplicates("DocumentIdentifier")
    M = M.assign(locations=M["Locations"].map(lambda v: names(v, loc=True)),
                 organizations=M["Organizations"].map(names))
    out = G.merge(M, left_on="url", right_on="DocumentIdentifier", how="left")[["id", "locations", "organizations"]]
    path = gold_dir / f"inputs_{week}.parquet"
    out.to_parquet(path, index=False)
    print(f"{out['locations'].notna().sum()} of {len(out)} articles matched -> {path}")
    return path
