"""Frozen-dataset audit for event clustering (read-only). Prints and writes aggregate statistics only.

Test partition: aggregate counts only (no ids, texts, labels or scores are written or printed).

    PYTHONPATH=src/data-processor/src src/data-processor/.venv/bin/python \
        src/event-clustering-model/experiments/reference_audit/dataset_audit.py --root data/dev/events/identity_v2 --out OUT.json
"""
import argparse
import glob
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd


def cur(d):
    c = json.loads((Path(d) / "CURRENT.json").read_text())
    return Path(d) / "runs" / c["run_id"]


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()


def main(root, out):
    root = Path(root)
    M = pd.read_parquet(cur(root / "mentions") / "mentions.parquet")
    I = pd.read_parquet(glob.glob(str(cur(root / "inventory") / "inventory.parquet"))[0])
    kept = I[I.status == "kept"]
    res = {"partitions": {}, "event_type": {}, "leakage": {}}
    for p in ("train", "validation", "test"):
        m, k = M[M.partition == p], kept[kept.partition == p]
        per = m.groupby("article_id").size()
        tiers = k.set_index("article_id").tier
        mt = m.article_id.map(tiers)
        res["partitions"][p] = {
            "articles_kept": int(len(k)), "articles_with_mentions": int(m.article_id.nunique()),
            "articles_without_mentions": int(len(k) - m.article_id.nunique()), "mentions": int(len(m)),
            "articles_with_2plus_mentions": int((per > 1).sum()), "mentions_in_multi_mention_articles": int(per[per > 1].sum()),
            "max_mentions_per_article": int(per.max()), "mentions_by_article_tier": {t: int(v) for t, v in mt.value_counts().items()},
            "modality": {t: int(v) for t, v in m.modality.value_counts().items()},
            "articles_by_day": {t: int(v) for t, v in k.day.value_counts().items()}}
        res["event_type"][p] = {
            "policy_mentions": int(mt.isin(["A_core", "B_adjacent"]).sum()), "disruption_mentions": 0,
            "other_or_unknown_mentions": int((~mt.isin(["A_core", "B_adjacent"])).sum()),
            "articles_with_policy_and_disruption": 0,
            "basis": "no mention-level event-type field exists; every kept article is in tier A_core or B_adjacent "
                     "(policy-input-v1: layer-3 category policy), disruption articles are excluded upstream"}
    # integrity: id, article, url, text hash, title overlap between partitions
    parts = {p: set(M[M.partition == p].mention_id) for p in ("train", "validation", "test")}
    arts = {p: set(kept[kept.partition == p].article_id) for p in parts}
    res["leakage"]["mention_id_overlap"] = {f"{a}&{b}": len(parts[a] & parts[b]) for a, b in (("train", "validation"), ("train", "test"), ("validation", "test"))}
    res["leakage"]["article_id_overlap"] = {f"{a}&{b}": len(arts[a] & arts[b]) for a, b in (("train", "validation"), ("train", "test"), ("validation", "test"))}
    for col in ("url", "text_sha256"):
        sets = {p: set(kept[kept.partition == p][col].dropna()) for p in parts}
        res["leakage"][f"{col}_overlap"] = {f"{a}&{b}": len(sets[a] & sets[b]) for a, b in (("train", "validation"), ("train", "test"), ("validation", "test"))}
    tt = {p: {norm(t) for t in kept[kept.partition == p].title} for p in parts}
    res["leakage"]["normalized_title_overlap"] = {f"{a}&{b}": len(tt[a] & tt[b]) for a, b in (("train", "validation"), ("train", "test"), ("validation", "test"))}
    res["leakage"]["inventory_dup_status_counts"] = {k: int(v) for k, v in I.status.value_counts().items()}
    res["leakage"]["validation_articles_flagged_overlap_proxy_vs_test"] = int(kept[kept.partition == "validation"].validation_test_proxy.sum())
    res["leakage"]["temporal_order"] = {p: [str(kept[kept.partition == p].day.min()), str(kept[kept.partition == p].day.max())] for p in parts}
    # near-duplicate mention descriptions across partitions (word-bigram TF-IDF cosine); aggregates only
    from sklearn.feature_extraction.text import TfidfVectorizer
    v = TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True).fit(M.description)
    X = {p: v.transform(M[M.partition == p].description) for p in parts}
    near = {}
    for a, b in (("train", "validation"), ("train", "test"), ("validation", "test")):
        S = (X[a] @ X[b].T).toarray()
        near[f"{a}&{b}"] = {f"mentions_in_{b}_with_max_cosine_ge_{t}": int((S.max(0) >= t).sum()) for t in (0.6, 0.8, 0.9)} | {
            f"mentions_in_{a}_with_max_cosine_ge_{t}": int((S.max(1) >= t).sum()) for t in (0.8,)}
    res["leakage"]["mention_description_near_duplicates_cross_partition"] = near
    res["leakage"]["exact_description_overlap"] = {f"{a}&{b}": len({norm(x) for x in M[M.partition == a].description} & {norm(x) for x in M[M.partition == b].description}) for a, b in (("train", "validation"), ("train", "test"), ("validation", "test"))}
    Path(out).write_text(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print(json.dumps(main(a.root, a.out), indent=1))
