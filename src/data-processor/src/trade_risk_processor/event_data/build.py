"""Build the event dataset from the committed gold files and write it as one immutable run (runs.py).

Joins, all on identifiers the files carry:
  impact_labels.jsonl id            -> week_<d>.csv id    (one week file per label; ids are w... and g... by week)
  impact_labels.jsonl measure_name  -> event_map_20261012_20260921.jsonl measure_name   (unique in the map)
  event_map_20260928.jsonl measure_name                   (read only to flag events the two maps group differently)
jev_lab.gold.load is not used: it needs scope_week_<d>.jsonl, which week 20261012 does not have, and it drops gid
(the GKGRECORDID) and n_copies. Titles go through layer 1's own clean_title and dedupe_key.

Nothing is inferred: text, publication time and GKG metadata stay null, and the weak labels stay in their own table.
"""

import hashlib
import logging
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from trade_risk_processor import config as proc
from trade_risk_processor import runs
from trade_risk_processor.event_data import config, schema
from trade_risk_processor.layer1_eval.rules import clean_title, dedupe_key

log = logging.getLogger(__name__)

WEEK_COLUMNS = ("id", "gid", "title", "url", "source", "crawl_time", "n_copies", "stratum", "weight")
REQUIRED_WEEK = ("id", "title", "url", "source", "crawl_time", "stratum", "weight")
LABEL_COLUMNS = ("id", "impact", "evidence", "measure_name", "confidence", "note")
MAP_COLUMNS = ("measure_name", "event_id", "event_title")
TS = "datetime64[us, UTC]"


def article_id(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]


def _order(key: str) -> str:
    """A seeded, stable sort key: the same order on every rebuild, unrelated to ids or file order."""
    return hashlib.sha256(f"{config.SEED}:{key}".encode()).hexdigest()


# ---------------------------------------------------------------- inputs


def read_inputs(gold_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """The gold week rows (WEEK_COLUMNS + week_start, source_file), the labels, the event map and the earlier map."""
    missing = [f for f in config.input_files() if not (gold_dir / f).exists()]
    if missing:
        raise SystemExit(f"gold files missing in {gold_dir}: {', '.join(missing)}")
    parts = []
    for w in config.WEEKS:
        f = config.week_file(w)
        G = pd.read_csv(gold_dir / f, dtype=str, keep_default_na=False, na_values=[""])
        for c in WEEK_COLUMNS:
            if c not in G:
                G[c] = None          # gid (GKGRECORDID) exists only in week_20261012.csv
        parts.append(G[list(WEEK_COLUMNS)].assign(week_start=w, source_file=f))
    weeks = pd.concat(parts, ignore_index=True)

    def jsonl(name: str, cols: tuple) -> pd.DataFrame:
        df = pd.read_json(gold_dir / name, lines=True, dtype=False)
        absent = [c for c in cols if c not in df]
        if absent:
            raise SystemExit(f"{name} has no column(s) {absent}")
        return df[list(cols)]

    return (weeks, jsonl(config.LABELS, LABEL_COLUMNS), jsonl(config.EVENT_MAP, MAP_COLUMNS),
            jsonl(config.ALT_EVENT_MAP, MAP_COLUMNS))


def validate(weeks: pd.DataFrame, labels: pd.DataFrame, emap: pd.DataFrame) -> None:
    """Refuses inputs whose identifiers do not join one to one."""
    p = []
    for c in REQUIRED_WEEK:
        if n := int(weeks[c].isna().sum()):
            p.append(f"{n} gold week rows without {c}")
    if (d := weeks.loc[weeks["id"].duplicated(), "id"]).size:
        p.append(f"gold ids repeated across or within week files: {d.head(5).tolist()}")
    for c in ("id", "measure_name", "impact", "evidence", "confidence"):
        if n := int(labels[c].isna().sum()):
            p.append(f"{n} labels without {c}")
    if (d := labels.loc[labels["id"].duplicated(), "id"]).size:
        p.append(f"label ids repeated: {d.head(5).tolist()}")
    if (d := labels.loc[~labels["id"].isin(weeks["id"]), "id"]).size:
        p.append(f"{d.size} label ids in no gold week file: {d.head(5).tolist()}")
    if (d := emap.loc[emap["measure_name"].duplicated(), "measure_name"]).size:
        p.append(f"measure names repeated in {config.EVENT_MAP}: {d.head(5).tolist()}")
    if (d := labels.loc[~labels["measure_name"].isin(emap["measure_name"]), "measure_name"]).size:
        p.append(f"{d.size} labels whose measure_name is not in {config.EVENT_MAP}: {d.head(5).tolist()}")
    if (t := emap.groupby("event_id")["event_title"].nunique()).gt(1).any():
        p.append(f"event ids with several titles: {t[t > 1].index[:5].tolist()}")
    lab = weeks[weeks["id"].isin(labels["id"])]
    if (d := lab.loc[lab["url"].duplicated(), "url"]).size:
        p.append(f"{d.size} labelled articles share a URL with another: {d.head(3).tolist()}")
    ct = pd.to_datetime(lab["crawl_time"], utc=True, errors="coerce")
    start = pd.to_datetime(lab["week_start"], utc=True)
    if (bad := ct.isna() | (ct < start) | (ct >= start + pd.Timedelta(days=7))).any():
        p.append(f"{int(bad.sum())} labelled articles with a crawl_time missing or outside their gold week")
    if p:
        raise SystemExit("event dataset inputs refused: " + "; ".join(p))


def map_conflicts(emap: pd.DataFrame, alt: pd.DataFrame) -> tuple[set[str], dict[str, str]]:
    """Events of emap that the earlier map groups differently, and each shared measure name's event id there.

    On the measure names both maps hold: two names together in one map and apart in the other, or a name generic in
    one map and specific in the other. A rename (the same names under another id) is not a conflict."""
    S = emap.merge(alt[["measure_name", "event_id"]].rename(columns={"event_id": "alt"}), on="measure_name")
    bad: set[str] = set()
    for _, g in S.groupby("alt"):
        if g["event_id"].nunique() > 1:
            bad.update(g["event_id"])
    for e, g in S.groupby("event_id"):
        if g["alt"].nunique() > 1:
            bad.add(e)
    gp = config.GENERIC_PREFIX
    bad.update(S.loc[S["event_id"].str.startswith(gp) != S["alt"].str.startswith(gp), "event_id"])
    return bad, dict(zip(S["measure_name"], S["alt"]))


# ---------------------------------------------------------------- tables


def assemble(weeks: pd.DataFrame, labels: pd.DataFrame, emap: pd.DataFrame,
             alt: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """articles and weak_labels, one row per labelled article each, in (week, crawl_time, id) order."""
    L = labels.merge(weeks, on="id", how="left", validate="1:1").merge(emap, on="measure_name", how="left",
                                                                         validate="m:1")
    L["crawl_time"] = pd.to_datetime(L["crawl_time"], utc=True).astype(TS)
    L = L.sort_values(["week_start", "crawl_time", "id"], kind="stable").reset_index(drop=True)
    L["article_id"] = L["url"].map(article_id)
    if (d := L.loc[L["article_id"].duplicated(), "article_id"]).size:
        raise SystemExit(f"article_id collision: {d.head(3).tolist()}")
    n = len(L)
    null = pd.Series([None] * n, dtype=object)
    A = pd.DataFrame({
        "article_id": L["article_id"], "dataset_version": config.VERSION, "source_file": L["source_file"],
        "source_record_id": L["id"], "gkg_record_id": L["gid"], "week_start": L["week_start"],
        "title": L["title"], "url": L["url"], "source_name": L["source"], "crawl_time": L["crawl_time"],
        "pub_time": pd.Series(pd.NaT, index=L.index, dtype=TS),
        "n_copies": pd.to_numeric(L["n_copies"]).astype("Int32"), "sample_stratum": L["stratum"],
        "sample_weight": pd.to_numeric(L["weight"]), "text": null, "text_source": null,
        "extraction_status": "not_attempted", "html_http_status": pd.Series(pd.NA, index=L.index, dtype="Int16"),
        "html_fetched_at": pd.Series(pd.NaT, index=L.index, dtype=TS), "extractor": null,
        "gkg_join_status": "not_joined", "locations": null, "country_codes": null, "persons": null,
        "organizations": null, "themes": null})

    conflict, alt_of = map_conflicts(emap, alt)
    W = pd.DataFrame({
        "article_id": L["article_id"], "source_record_id": L["id"], "label_set": config.LABEL_SET,
        "label_files": f"{config.LABELS}|{config.EVENT_MAP}", "guideline": config.GUIDELINE,
        "annotator_type": config.ANNOTATOR_TYPE, "measure_name": L["measure_name"], "weak_event_id": L["event_id"],
        "weak_event_title": L["event_title"],
        "event_kind": np.where(L["event_id"].str.startswith(config.GENERIC_PREFIX), "generic_topic",
                               "specific_claimed"),
        "impact": L["impact"], "evidence": L["evidence"], "impact_confidence": L["confidence"],
        "label_note": L["note"], "alt_map_event_id": L["measure_name"].map(alt_of),
        "map_conflict": L["event_id"].isin(conflict),
        "event_n_articles": L.groupby("event_id")["id"].transform("size").astype("int32"),
        "event_n_measure_names": L.groupby("event_id")["measure_name"].transform("nunique").astype("int32")})
    return A, W


def similar_pairs(keys: list[str], low: float) -> list[tuple[int, int, float]]:
    """Index pairs whose dedupe keys are identical, or whose word sets have Jaccard >= low (both titles at least
    NEAR_DUP_MIN_TOKENS words). Quadratic: fine for a few thousand titles."""
    toks = [frozenset(k.split()) for k in keys]
    out = []
    for i in range(len(keys)):
        a = toks[i]
        for j in range(i + 1, len(keys)):
            if keys[i] == keys[j]:
                out.append((i, j, 1.0))
                continue
            b = toks[j]
            if len(a) < config.NEAR_DUP_MIN_TOKENS or len(b) < config.NEAR_DUP_MIN_TOKENS:
                continue
            jac = len(a & b) / len(a | b)
            if jac >= low:
                out.append((i, j, jac))
    return out


def components(n: int, edges) -> np.ndarray:
    """Union-find: the root index of each element's connected component (its smallest index)."""
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, j in edges:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[max(ri, rj)] = min(ri, rj)
    return np.array([find(i) for i in range(n)])


def size_bucket(n: int) -> str:
    for label, lo, hi in config.SIZE_BUCKETS:
        if n >= lo and (hi is None or n <= hi):
            return label
    raise ValueError(n)


def largest_remainder(n: int, fractions: np.ndarray) -> np.ndarray:
    """Integer counts summing to n, proportional to fractions; leftover units to the largest remainders, ties to the
    first partition in config order."""
    raw = n * fractions / fractions.sum()
    counts = np.floor(raw).astype(int)
    for k in sorted(range(len(raw)), key=lambda k: (-(raw[k] - counts[k]), k))[: n - counts.sum()]:
        counts[k] += 1
    return counts


def assign_splits(U: pd.DataFrame) -> pd.Series:
    """U: one row per unit with n_articles, size_bucket, reason, order. Quarantined units keep QUARANTINE. Within
    each other size bucket, units in seeded order are dealt to partitions in proportion to config.SPLITS; in the
    largest bucket each unit, biggest first, goes to the partition furthest below its share of the bucket's articles."""
    names = list(config.SPLITS)
    frac = np.array(list(config.SPLITS.values()), dtype=float)
    split = pd.Series(config.QUARANTINE, index=U.index, dtype=object)
    top = config.SIZE_BUCKETS[-1][0]
    for label, g in U[U["reason"] == "assigned"].groupby("size_bucket"):
        if label == top:
            target, got = frac / frac.sum() * g["n_articles"].sum(), np.zeros(len(names))
            for i in g.sort_values(["n_articles", "order"], ascending=[False, True]).index:
                k = int(np.argmax(target - got))
                split[i] = names[k]
                got[k] += g.at[i, "n_articles"]
        else:
            idx = g.sort_values("order").index
            split[idx] = np.repeat(names, largest_remainder(len(g), frac))
    return split


def split_table(A: pd.DataFrame, W: pd.DataFrame) -> tuple[pd.DataFrame, list[tuple[int, int, float]]]:
    """The derived split fields of every article, and the similar title pairs (Jaccard >= SAME_TOPIC_JACCARD)."""
    keys = [dedupe_key(clean_title(t)) for t in A["title"]]
    pairs = similar_pairs(keys, config.SAME_TOPIC_JACCARD)
    dup = [(i, j) for i, j, s in pairs if s >= config.NEAR_DUP_JACCARD]
    link = [(i, j) for i, j, s in pairs if s >= config.UNIT_LINK_JACCARD]
    ids = A["article_id"].to_numpy()
    dup_root = components(len(A), dup)
    ev = W["weak_event_id"].to_numpy()
    same_event = [(idx[0], k) for idx in pd.Series(range(len(A))).groupby(ev).groups.values() for k in idx[1:]]
    unit_root = components(len(A), link + same_event)
    S = pd.DataFrame({"article_id": ids, "dedupe_key": keys,
                      "near_dup_group": pd.Series(ids).groupby(dup_root).transform("min").to_numpy(),
                      "split_unit": pd.Series(ids).groupby(unit_root).transform("min").to_numpy()})
    S["unit_n_articles"] = S.groupby("split_unit")["article_id"].transform("size").astype("int32")
    S["unit_n_events"] = pd.Series(ev).groupby(S["split_unit"].to_numpy()).transform("nunique").to_numpy().astype(
        "int32")
    S["size_bucket"] = S["unit_n_articles"].map(size_bucket)
    gen = (W["event_kind"] == "generic_topic").groupby(S["split_unit"]).transform("any")
    conf = W["map_conflict"].groupby(S["split_unit"]).transform("any")
    S["split_reason"] = np.where(gen, "generic_topic", np.where(conf, "map_conflict", "assigned"))
    U = S.drop_duplicates("split_unit").set_index("split_unit")[["unit_n_articles", "size_bucket", "split_reason"]]
    U = U.rename(columns={"unit_n_articles": "n_articles", "split_reason": "reason"})
    U["order"] = [_order(u) for u in U.index]
    S["split"] = S["split_unit"].map(assign_splits(U))
    S["in_pilot"], S["pilot_reasons"] = False, None
    return S, pairs


def pick_pilot(A: pd.DataFrame, W: pd.DataFrame, S: pd.DataFrame,
               pairs: list[tuple[int, int, float]]) -> dict[str, list[str]]:
    """article_id -> reasons, from dev and quarantine only (config.PILOT)."""
    P, cfg = {}, config.PILOT
    D = pd.concat([A[["article_id"]], W[["weak_event_id", "event_kind", "map_conflict", "event_n_articles"]],
                   S[["split"]]], axis=1)
    pool = D[D["split"].isin(["dev", config.QUARANTINE])]

    def add(ids, reason):
        for a in ids:
            P.setdefault(a, []).append(reason)

    def events(mask) -> list[str]:
        return sorted(pool.loc[mask, "weak_event_id"].unique(), key=_order)

    def members(e: str, k: int) -> list[str]:
        return sorted(pool.loc[pool["weak_event_id"] == e, "article_id"], key=_order)[:k]

    dev = pool["split"] == "dev"
    n = pool["event_n_articles"]
    for e in events(dev & n.between(2, 20))[: cfg["multi_events"]]:
        add(members(e, cfg["per_event"]), "multi_article_event")
    for e in events(dev & (n > 20))[: cfg["large_events"]]:
        add(members(e, cfg["per_event"]), "large_event")
    for e in events(dev & (n == 1))[: cfg["singletons"]]:
        add(members(e, 1), "singleton_event")
    for e in events(pool["map_conflict"] & (pool["event_kind"] != "generic_topic"))[: cfg["conflict_events"]]:
        add(members(e, cfg["per_conflict_event"]), "map_conflict")
    for e in events(pool["event_kind"] == "generic_topic")[: cfg["generic_events"]]:
        add(members(e, 1), "generic_topic")
    inpool = set(pool["article_id"])
    ids, ev = A["article_id"].to_numpy(), W["weak_event_id"].to_numpy()
    cand = sorted(((s, _order(ids[i] + ids[j]), i, j) for i, j, s in pairs
                   if s < config.NEAR_DUP_JACCARD and ev[i] != ev[j] and ids[i] in inpool and ids[j] in inpool),
                  key=lambda x: (-x[0], x[1]))
    used: set[frozenset] = set()
    for _, _, i, j in cand:
        if len(used) == cfg["same_topic_pairs"]:
            break
        if (key := frozenset((ev[i], ev[j]))) not in used:
            used.add(key)
            add([ids[i], ids[j]], "similar_title_other_event")
    return P


# ---------------------------------------------------------------- review sheets


def pilot_review(A: pd.DataFrame, W: pd.DataFrame, S: pd.DataFrame) -> pd.DataFrame:
    X = pd.concat([A, W.drop(columns=["article_id", "source_record_id"]), S[["split", "pilot_reasons", "in_pilot"]]],
                  axis=1)
    X = X[X["in_pilot"]].sort_values(["weak_event_id", "crawl_time", "article_id"])
    cols = ["article_id", "source_record_id", "gkg_record_id", "pilot_reasons", "split", "week_start", "crawl_time",
            "source_name", "title", "url", "weak_event_id", "weak_event_title", "measure_name", "event_kind",
            "map_conflict", "alt_map_event_id", "event_n_articles", "impact", "evidence", "impact_confidence",
            "label_note"]
    return X[cols].assign(review_event_label_ok="", review_suggested_event="", review_notes="")


def event_review(A: pd.DataFrame, W: pd.DataFrame, S: pd.DataFrame) -> pd.DataFrame:
    """One row per event to review, from the readable partitions only: every quarantined event, every event whose
    split unit holds another event (similar titles, different weak events), every event merging
    REVIEW_MIN_MEASURE_NAMES or more measure names, and a seeded sample of the rest."""
    X = pd.concat([A[["article_id", "title", "crawl_time", "week_start"]], W.drop(columns="article_id"),
                   S[["split", "split_reason", "unit_n_events"]]], axis=1)
    X = X[X["split"].isin(config.READABLE)]
    rows = []
    for e, g in X.groupby("weak_event_id"):
        names = g["measure_name"].value_counts()
        rows.append({
            "weak_event_id": e, "weak_event_title": g["weak_event_title"].iat[0], "split": g["split"].iat[0],
            "split_reason": g["split_reason"].iat[0], "event_kind": g["event_kind"].iat[0],
            "map_conflict": bool(g["map_conflict"].any()), "unit_n_events": int(g["unit_n_events"].max()),
            "n_articles": len(g), "n_measure_names": len(names),
            "measure_names": "; ".join(f"{k} ({v})" for k, v in names.items()),
            "alt_map_event_ids": "; ".join(sorted(g["alt_map_event_id"].dropna().unique())),
            "impact": "; ".join(f"{k} {v}" for k, v in g["impact"].value_counts().items()),
            "evidence": "; ".join(f"{k} {v}" for k, v in g["evidence"].value_counts().items()),
            "weeks": "; ".join(sorted(g["week_start"].unique())),
            "first_crawl": g["crawl_time"].min(), "last_crawl": g["crawl_time"].max(),
            "example_titles": " || ".join(g.assign(o=g["article_id"].map(_order)).sort_values("o")["title"]
                                          .head(config.REVIEW_TITLES))})
    R = pd.DataFrame(rows)
    quarantined = R["split"] == config.QUARANTINE
    shared = ~quarantined & (R["unit_n_events"] > 1)
    merged = ~quarantined & ~shared & (R["n_measure_names"] >= config.REVIEW_MIN_MEASURE_NAMES)
    rest = R[~quarantined & ~shared & ~merged]
    sample = rest.assign(o=rest["weak_event_id"].map(_order)).sort_values("o").head(config.REVIEW_SAMPLE).index
    R["review_selected_because"] = np.select(
        [quarantined, shared, merged, R.index.isin(sample)],
        ["quarantine:" + R["split_reason"], "unit_with_other_events", "many_measure_names", "random_sample"], "")
    R = R[R["review_selected_because"] != ""]
    order = {"quarantine": 0, "unit_with_other_events": 1, "many_measure_names": 2, "random_sample": 3}
    R = R.assign(o=R["review_selected_because"].str.split(":").str[0].map(order)).sort_values(
        ["o", "n_articles", "weak_event_id"], ascending=[True, False, True]).drop(columns="o")
    return R.assign(review_single_event="", review_topic_not_event="", review_notes="").reset_index(drop=True)


# ---------------------------------------------------------------- checks and statistics


def checks(A: pd.DataFrame, W: pd.DataFrame, S: pd.DataFrame, pairs, E: pd.DataFrame) -> dict:
    def one_split(col: pd.Series) -> bool:
        return bool(S["split"].groupby(col.to_numpy()).nunique().le(1).all())

    sp = S["split"].to_numpy()
    link_cross = [(i, j) for i, j, s in pairs if s >= config.UNIT_LINK_JACCARD and sp[i] != sp[j]]
    flagged = (W["event_kind"] == "generic_topic") | W["map_conflict"]
    hidden = ~S["split"].isin(config.READABLE)
    pilot_n = int(S["in_pilot"].sum())
    return {
        "article_id_unique": bool(A["article_id"].is_unique),
        "url_unique": bool(A["url"].is_unique),
        "no_unit_across_splits": one_split(S["split_unit"]),
        "no_event_across_splits": one_split(W["weak_event_id"]),
        "no_dedupe_key_across_splits": one_split(S["dedupe_key"]),
        "no_near_dup_group_across_splits": one_split(S["near_dup_group"]),
        "no_similar_title_pair_across_splits": not link_cross,     # Jaccard >= UNIT_LINK_JACCARD
        "generic_and_conflict_quarantined": bool((S.loc[flagged, "split"] == config.QUARANTINE).all()),
        "pilot_only_readable_splits": not bool((S["in_pilot"] & hidden).any()),
        "review_only_readable_splits": bool(E["split"].isin(config.READABLE).all()),
        "pilot_size_in_range": config.PILOT["min"] <= pilot_n <= config.PILOT["max"],
        "source_fields_not_inferred": bool(A["text"].isna().all() and A["pub_time"].isna().all()
                                           and A["locations"].isna().all()
                                           and (A["extraction_status"] == "not_attempted").all()),
    }


# Checks that may fail without refusing the build (reported in the manifest)
SOFT_CHECKS = ("pilot_size_in_range",)


def stats(A: pd.DataFrame, W: pd.DataFrame, S: pd.DataFrame, pairs) -> dict:
    ev = W.groupby("weak_event_id").agg(n=("article_id", "size"), kind=("event_kind", "first"),
                                        conflict=("map_conflict", "any"))
    ev["weeks"] = A["week_start"].groupby(W["weak_event_id"]).nunique()
    ev_np, sp_np = W["weak_event_id"].to_numpy(), S["split"].to_numpy()
    near = [p for p in pairs if p[2] >= config.NEAR_DUP_JACCARD]
    sp = S.groupby("split").agg(articles=("article_id", "size"), units=("split_unit", "nunique"))
    sp["events"] = pd.Series(ev_np).groupby(S["split"].to_numpy()).nunique()
    sp["largest_event"] = W.groupby(S["split"].to_numpy())["event_n_articles"].max()
    return {
        "articles": len(A), "events": len(ev), "singleton_events": int((ev["n"] == 1).sum()),
        "multi_article_events": int((ev["n"] > 1).sum()),
        "articles_in_multi_article_events": int(ev.loc[ev["n"] > 1, "n"].sum()),
        "event_size_buckets": {b: int(ev["n"].map(size_bucket).eq(b).sum()) for b, _, _ in config.SIZE_BUCKETS},
        "event_size_quantiles": {str(q): float(ev["n"].quantile(q)) for q in (0.5, 0.75, 0.9, 0.99)},
        "largest_events": {k: int(v) for k, v in ev["n"].sort_values(ascending=False).head(8).items()},
        "positive_pairs": int((ev["n"] * (ev["n"] - 1) // 2).sum()),
        "generic_events": int((ev["kind"] == "generic_topic").sum()),
        "generic_articles": int(ev.loc[ev["kind"] == "generic_topic", "n"].sum()),
        "map_conflict_events": sorted(ev.index[ev["conflict"]]),
        "map_conflict_articles": int(W["map_conflict"].sum()),
        "events_spanning_both_weeks": int((ev["weeks"] > 1).sum()),
        "events_with_5plus_measure_names": int(W.drop_duplicates("weak_event_id")["event_n_measure_names"]
                                               .ge(config.REVIEW_MIN_MEASURE_NAMES).sum()),
        "articles_per_week": {k: int(v) for k, v in A["week_start"].value_counts().sort_index().items()},
        "missing": {"title": int(A["title"].isna().sum()), "url": int(A["url"].isna().sum()),
                    "crawl_time": int(A["crawl_time"].isna().sum()),
                    "gkg_record_id": int(A["gkg_record_id"].isna().sum()), "pub_time": len(A), "text": len(A),
                    "gkg_metadata": len(A)},
        "gkg_record_id_by_week": {k: int(v) for k, v in A.groupby("week_start")["gkg_record_id"].count().items()},
        "syndicated_share": round(float((A["n_copies"] > 1).mean()), 4),
        "near_dup_pairs": len(near), "near_dup_pairs_across_events": sum(ev_np[i] != ev_np[j] for i, j, _ in near),
        "unit_link_pairs_across_events": sum(ev_np[i] != ev_np[j] for i, j, s in pairs
                                             if config.UNIT_LINK_JACCARD <= s < config.NEAR_DUP_JACCARD),
        "units_with_several_events": int(S.drop_duplicates("split_unit")["unit_n_events"].gt(1).sum()),
        "largest_unit": int(S["unit_n_articles"].max()),
        "cross_split_pairs_below_unit_link": sum(sp_np[i] != sp_np[j] for i, j, s in pairs
                                                 if s < config.UNIT_LINK_JACCARD),
        "near_dup_groups_with_2plus": int(S["near_dup_group"].value_counts().gt(1).sum()),
        "exact_dedupe_key_duplicates": int(S["dedupe_key"].duplicated().sum()),
        "same_topic_candidate_pairs_across_events": sum(ev_np[i] != ev_np[j] for i, j, s in pairs
                                                        if s < config.NEAR_DUP_JACCARD),
        "impact_confidence": {k: int(v) for k, v in W["impact_confidence"].value_counts().items()},
        "splits": {k: {c: int(v) for c, v in r.items()} for k, r in sp.iterrows()},
        "pilot": {"articles": int(S["in_pilot"].sum()),
                  "events": int(W.loc[S["in_pilot"].to_numpy(), "weak_event_id"].nunique()),
                  "reasons": {k: int(v) for k, v in S["pilot_reasons"].dropna().str.split(";").explode()
                              .value_counts().items()}},
    }


# ---------------------------------------------------------------- build


def make(gold_dir: Path) -> dict:
    """Every table of the dataset, its statistics and checks, from the gold files. No I/O besides reading them."""
    weeks, labels, emap, alt = read_inputs(gold_dir)
    validate(weeks, labels, emap)
    A, W = assemble(weeks, labels, emap, alt)
    S, pairs = split_table(A, W)
    pilot = pick_pilot(A, W, S, pairs)
    S["in_pilot"] = S["article_id"].isin(pilot.keys())
    S["pilot_reasons"] = S["article_id"].map(lambda a: ";".join(pilot[a]) if a in pilot else None)
    E = event_review(A, W, S)
    return {"articles": A, "weak_labels": W, "splits": S, "pilot_articles": A[S["in_pilot"].to_numpy()],
            "pilot_review": pilot_review(A, W, S), "event_review": E, "stats": stats(A, W, S, pairs),
            "checks": checks(A, W, S, pairs, E)}


def _rows(p: Path) -> int:
    if p.suffix == ".csv":
        return len(pd.read_csv(p, dtype=str))
    with p.open(encoding="utf-8") as f:
        return sum(1 for line in f if line.strip()) if p.suffix == ".jsonl" else sum(1 for _ in f)


def build(gold_dir: Path | None = None, out_dir: Path | None = None) -> dict:
    """Build the dataset into a new run under out_dir and select it; keep the selected run when it was made from the
    same input files and settings. Refuses to publish when a hard check fails."""
    gold_dir, out_dir = Path(gold_dir or config.GOLD_DIR), Path(out_dir or config.OUT_DIR)
    inputs = [{"file": f, "sha256": runs.sha256(gold_dir / f), "rows": _rows(gold_dir / f)}
              for f in config.input_files()]
    fp = runs.fingerprint({"inputs": [[i["file"], i["sha256"]] for i in inputs], "settings": config.settings()})
    cur = runs.current(out_dir)
    if cur and cur[1].get("input_fingerprint") == fp and runs.valid(*cur):
        log.info("same gold files and settings as run %s; it stays selected", cur[1]["run_id"])
        return cur[1]

    T = make(gold_dir)
    failed = [k for k, ok in T["checks"].items() if not ok and k not in SOFT_CHECKS]
    if failed:
        raise SystemExit(f"event dataset checks failed: {', '.join(failed)}; nothing published")
    run_id = runs.new_run_id()
    tmp = runs.begin(out_dir, run_id)
    try:
        tables = {"articles.parquet": (T["articles"], schema.ARTICLES),
                  "weak_labels.parquet": (T["weak_labels"], schema.WEAK_LABELS),
                  "splits.parquet": (T["splits"], schema.SPLITS),
                  "pilot_articles.parquet": (T["pilot_articles"], schema.ARTICLES)}
        for name, (df, sch) in tables.items():
            pq.write_table(schema.table(df, sch), tmp / name, compression="zstd")
        sheets = {"pilot_review.csv": T["pilot_review"], "event_review.csv": T["event_review"]}
        for name, df in sheets.items():
            df.to_csv(tmp / name, index=False, encoding="utf-8")
        manifest = {
            "dataset": config.DATASET, "version": config.VERSION, "run_id": run_id, "created_at": runs.now(),
            "code_version": proc.CODE_VERSION, "gold_dir": str(gold_dir), "inputs": inputs,
            "settings": config.settings(), "input_fingerprint": fp,
            "joins": {"labels_to_articles": f"{config.LABELS}.id = week_<d>.csv.id (1:1)",
                      "labels_to_events": f"{config.LABELS}.measure_name = {config.EVENT_MAP}.measure_name (m:1)",
                      "flags_only": f"{config.ALT_EVENT_MAP}.measure_name",
                      "article_id": "sha1(url)[:16]"},
            "stats": T["stats"], "checks": T["checks"],
            "outputs": {n: {"rows": len(df), "sha256": runs.sha256(tmp / n)} for n, (df, _) in tables.items()},
            "files": {n: {"rows": len(df), "sha256": runs.sha256(tmp / n)} for n, df in sheets.items()},
        }
        runs.publish(out_dir, tmp, manifest)
    except BaseException:
        runs.discard(tmp)
        raise
    log.info("run %s: %d articles, %d events -> %s", run_id, T["stats"]["articles"], T["stats"]["events"],
             runs.run_dir(out_dir, run_id))
    return manifest
