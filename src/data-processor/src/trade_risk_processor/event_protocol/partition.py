"""Partition and inventory logic of evaluation protocol v1. Pure: data frames in, data frames out; no I/O.

- Strong text duplicates use the full-text runs' rule (event_data.textrun.duplicates: 5-word shingles, Jaccard or
  containment >= 0.8, or identical text) and are closed into connected components. A component is never split
  between development and locked evaluation: any component holding a pilot article goes to development whole.
- Title near-duplicates use the gold build's rule (build.similar_pairs) and are risk flags only.
- The historical inventory flags gold articles; it never turns a weak event id into an identity label. Weak events and
  split units serve only as signals of suspected same-event overlap.
"""

from collections import Counter, defaultdict

import pandas as pd

from trade_risk_processor.event_data import build as gold_build
from trade_risk_processor.event_data import extractrun
from trade_risk_processor.event_data.textrun import _shingles
from trade_risk_processor.event_protocol import config as cfg
from trade_risk_processor.layer1_eval.rules import clean_title, dedupe_key

# ---------------------------------------------------------------- duplicates


def text_pairs(left: pd.DataFrame, right: pd.DataFrame | None = None) -> pd.DataFrame:
    """Strong text duplicates: pairs within `left` (right None) or between left and right. Frames need article_id,
    text, text_sha256; rows without text are skipped. Columns: a, b, jaccard, containment, identical (a < b within one
    frame; a from left otherwise)."""
    same = right is None
    L = left[left["text"].notna()].reset_index(drop=True)
    R = L if same else right[right["text"].notna()].reset_index(drop=True)
    sl = [_shingles(t, cfg.DUP_SHINGLE) for t in L["text"]]
    sr = sl if same else [_shingles(t, cfg.DUP_SHINGLE) for t in R["text"]]
    index = defaultdict(list)
    for j, s in enumerate(sr):
        for g in s:
            index[g].append(j)
    rows = []
    for i, s in enumerate(sl):
        common = Counter(j for g in s for j in index[g] if not same or j > i)
        for j, c in common.items():
            jac, cont = c / (len(s) + len(sr[j]) - c), c / min(len(s), len(sr[j]))
            ident = L["text_sha256"].iat[i] == R["text_sha256"].iat[j]
            if jac >= cfg.DUP_JACCARD or cont >= cfg.DUP_CONTAINMENT or ident:
                a, b = L["article_id"].iat[i], R["article_id"].iat[j]
                if same and b < a:
                    a, b = b, a
                rows.append({"a": a, "b": b, "jaccard": round(jac, 4), "containment": round(cont, 4),
                             "identical": bool(ident)})
    return pd.DataFrame(rows, columns=["a", "b", "jaccard", "containment", "identical"]).sort_values(
        ["a", "b"], ignore_index=True)


def title_pairs(left: pd.DataFrame, right: pd.DataFrame | None = None) -> pd.DataFrame:
    """Title near-duplicates (layer 1 dedupe key, word Jaccard >= TITLE_JACCARD) within left or between left and
    right. Frames need article_id, title. Columns: a, b, jaccard, identical (same dedupe key)."""
    same = right is None
    X = left if same else pd.concat([left, right], ignore_index=True)
    keys = [dedupe_key(clean_title(t)) for t in X["title"]]
    n_left = len(left)
    rows = []
    for i, j, jac in gold_build.similar_pairs(keys, cfg.TITLE_JACCARD):
        if not same and not (i < n_left <= j):
            continue
        a, b = X["article_id"].iat[i], X["article_id"].iat[j]
        if same and b < a:
            a, b = b, a
        rows.append({"a": a, "b": b, "jaccard": round(float(jac), 4), "identical": keys[i] == keys[j]})
    return pd.DataFrame(rows, columns=["a", "b", "jaccard", "identical"]).sort_values(["a", "b"], ignore_index=True)


def components(ids: list[str], pairs: pd.DataFrame) -> pd.Series:
    """article_id -> dup:<smallest article_id of its connected component> over the pairs (a, b)."""
    ids = sorted(ids)
    pos = {a: i for i, a in enumerate(ids)}
    root = gold_build.components(len(ids), [(pos[a], pos[b]) for a, b in zip(pairs["a"], pairs["b"])])
    return pd.Series([f"dup:{ids[r]}" for r in root], index=ids, name="dup_component_id")


# ---------------------------------------------------------------- the L3 partition


def assign(eligibility: pd.Series, pilot: set[str], comp: pd.Series) -> pd.Series:
    """article_id -> partition. Development: eligible articles in a component holding a pilot article; locked: the
    other eligible articles; not_in_cohort: the rest. Refuses a pilot article that is not eligible."""
    bad = sorted(a for a in pilot if eligibility.get(a) != "eligible")
    if bad:
        raise ValueError(f"pilot articles not eligible or unknown: {bad}")
    dev_comps = set(comp.loc[sorted(pilot)])
    out = pd.Series(cfg.OUTSIDE, index=eligibility.index, name="partition", dtype=object)
    el = eligibility == "eligible"
    out[el & comp.reindex(eligibility.index).isin(dev_comps)] = cfg.DEVELOPMENT
    out[el & ~comp.reindex(eligibility.index).isin(dev_comps)] = cfg.LOCKED
    return out


def date_lag_days(page_date: pd.Series, crawl_time: pd.Series) -> pd.Series:
    """Crawl day (UTC) minus page date, in days: > 0 the page date is earlier; NaN when missing or unparseable."""
    out = []
    for p, c in zip(page_date, crawl_time):
        d = pd.to_datetime(p[:10], errors="coerce", format="%Y-%m-%d") if isinstance(p, str) else pd.NaT
        if pd.isna(d):
            out.append(float("nan"))
            continue
        ts = pd.Timestamp(c)
        ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
        out.append(float((ts.normalize().tz_localize(None) - d).days))
    return pd.Series(out, index=page_date.index)


def date_status(page_date: pd.Series, crawl_time: pd.Series) -> pd.Series:
    """same_day | before_crawl_day | after_crawl_day | missing | unparseable, from the page date (YYYY-MM-DD...)
    against the crawl day (UTC)."""
    lag = date_lag_days(page_date, crawl_time)
    out = []
    for p, x in zip(page_date, lag):
        if not isinstance(p, str) or not p.strip():
            out.append("missing")
        elif pd.isna(x):
            out.append("unparseable")
        else:
            out.append("same_day" if x == 0 else "before_crawl_day" if x > 0 else "after_crawl_day")
    return pd.Series(out, index=page_date.index)


def eval_articles(A: pd.DataFrame, T: pd.DataFrame, pilot: set[str], gold: pd.DataFrame, text_dups: pd.DataFrame,
                  l3_titles: pd.DataFrame, runs_: dict, prompt_llm: set[str] = frozenset()) -> pd.DataFrame:
    """One row per L3 article (contracts.EVAL_ARTICLES). A: L3 dataset articles; T: L3 text articles (with
    extraction_status, text_sha256, partial_text, boilerplate_suspected, page_date); gold: article_id, gold_split,
    gold_in_pilot; text_dups: text_pairs over L3; l3_titles: title_pairs over L3; prompt_llm: articles whose Gemini
    output was read while designing the extraction prompt."""
    X = A[["article_id", "gkg_record_id", "crawl_time"]].merge(
        T[["article_id", "extraction_status", "text_sha256", "partial_text", "boilerplate_suspected", "page_date"]],
        on="article_id", validate="1:1").sort_values("article_id", ignore_index=True)
    el = extractrun.eligibility(X).rename("eligibility")
    comp = components(list(X["article_id"]), text_dups)
    part = assign(el, pilot, comp)
    X["eligibility"] = X["article_id"].map(el)
    X["partition"] = X["article_id"].map(part)
    X["dup_component_id"] = X["article_id"].map(comp)
    X["dup_component_size"] = X.groupby("dup_component_id")["article_id"].transform("size").astype("int32")
    ident = set(text_dups.loc[text_dups["identical"], "a"]) | set(text_dups.loc[text_dups["identical"], "b"])
    X["has_identical_text_copy"] = X["article_id"].isin(ident)
    X["in_pilot_extraction"] = X["article_id"].isin(pilot)
    G = gold.set_index("article_id")
    X["hist_overlap"] = X["article_id"].isin(G.index)
    X["hist_split"] = X["article_id"].map(G["gold_split"])
    pmap = X.set_index("article_id")["partition"]
    cohort = {cfg.DEVELOPMENT, cfg.LOCKED}
    cross = set()
    for a, b in zip(l3_titles["a"], l3_titles["b"]):
        pa_, pb = pmap[a], pmap[b]
        if pa_ in cohort and pb in cohort and pa_ != pb:
            cross |= {a, b}
    X["title_near_dup_cross_partition"] = X["article_id"].isin(cross)
    X["publication_date_status"] = date_status(X["page_date"], X["crawl_time"]).values
    lag = date_lag_days(X["page_date"], X["crawl_time"]).values
    comp_parts = X.groupby("dup_component_id")["partition"].agg(set)
    gold_pilot = set(G.index[G["gold_in_pilot"].fillna(False).astype(bool)])

    def reasons(r, lag_days: float) -> list[str]:
        out = []
        if r.eligibility != "eligible":
            out.append(f"ineligible:{r.eligibility}")
        if r.hist_overlap:
            out.append(f"hist_overlap:{r.hist_split}")
            out.append("hist_unreadable_split" if r.hist_split in cfg.GOLD_UNREADABLE else "hist_weak_labels_read")
        if r.article_id in gold_pilot:
            out.append("gold_prompt_pilot")
        if r.article_id in prompt_llm:
            out.append("prompt_design_llm_output_read")
        if r.title_near_dup_cross_partition:
            out.append("title_near_dup_cross_partition")
        if r.has_identical_text_copy:
            out.append("identical_text_copy")
        if r.partition in cohort and cfg.OUTSIDE in comp_parts[r.dup_component_id]:
            out.append("dup_component_has_ineligible_member")
        if lag_days < 0:
            out.append("publication_date_after_crawl_day")
        elif lag_days > cfg.OLD_PAGE_DAYS:
            out.append(f"publication_date_over_{cfg.OLD_PAGE_DAYS}_days_before_crawl")
        return sorted(out)

    X["risk_reasons"] = [reasons(r, x) for r, x in zip(X.itertuples(), lag)]
    X["source_dataset_run"] = runs_["l3_dataset"]
    X["source_text_run"] = runs_["l3_fulltext"]
    return X


# ---------------------------------------------------------------- the historical inventory

BASE_EXCLUSIONS = ("l3_overlap", "near_dup_development", "near_dup_locked", "gold_unreadable_split",
                   "weak_group_conflict")


def time_relation(crawl_time: pd.Series) -> pd.Series:
    t = pd.to_datetime(crawl_time, utc=True)
    return pd.Series(["before_eval_day" if x < cfg.EVAL_DAY_START else "after_eval_day" if x >= cfg.EVAL_DAY_END
                      else "eval_day" for x in t], index=crawl_time.index)


def historical(GA: pd.DataFrame, GW: pd.DataFrame, GS: pd.DataFrame, GT: pd.DataFrame, EA: pd.DataFrame,
               gold_l3: pd.DataFrame) -> pd.DataFrame:
    """One row per gold article (contracts.HISTORICAL). GA/GW/GS: gold articles, weak labels, splits; GT: gold text
    articles (article_id, extraction_status, text); EA: eval_articles; gold_l3: DUP_PAIRS rows of scope gold_l3 with
    group_b (the L3 partition)."""
    H = GA[["article_id", "week_start", "crawl_time"]].merge(
        GW[["article_id", "weak_event_id", "event_kind", "map_conflict"]], on="article_id", validate="1:1").merge(
        GS[["article_id", "split", "split_unit", "split_reason"]], on="article_id", validate="1:1").merge(
        GT[["article_id", "extraction_status", "text"]], on="article_id", how="left", validate="1:1")
    H = H.rename(columns={"split": "gold_split"}).sort_values("article_id", ignore_index=True)
    H["time_relation"] = time_relation(H["crawl_time"]).values
    H["gold_split_readable"] = ~H["gold_split"].isin(cfg.GOLD_UNREADABLE)
    H["weak_group_conflict"] = H["split_reason"].isin(cfg.GOLD_CONFLICT_REASONS) | H["map_conflict"] | \
        (H["event_kind"] == "generic_topic")
    H["full_text_available"] = (H["extraction_status"] == "ok") & H["text"].notna()
    H["supervision"] = "ai_weak_title_level"
    part = EA.set_index("article_id")["partition"]
    H["l3_overlap"] = H["article_id"].isin(part.index)
    H["l3_partition"] = H["article_id"].map(part)
    for p, col in ((cfg.DEVELOPMENT, "near_dup_development"), (cfg.LOCKED, "near_dup_locked")):
        hit = set(gold_l3.loc[gold_l3["group_b"] == p, "a"])
        H[col] = H["article_id"].isin(hit)
    for p, col in ((cfg.DEVELOPMENT, "weak_event_touches_development"), (cfg.LOCKED, "weak_event_touches_locked")):
        inp = H["l3_partition"] == p
        ev, un = set(H.loc[inp, "weak_event_id"]), set(H.loc[inp, "split_unit"])
        H[col] = H["weak_event_id"].isin(ev) | H["split_unit"].isin(un)

    def reasons(r) -> list[str]:
        out = []
        if r.l3_overlap:
            out += ["l3_overlap", f"l3_overlap:{r.l3_partition}"]
        if r.near_dup_development:
            out.append("near_dup_development")
        if r.near_dup_locked:
            out.append("near_dup_locked")
        if not r.gold_split_readable:
            out.append("gold_unreadable_split")
        if r.weak_group_conflict:
            out.append("weak_group_conflict")
        if r.weak_event_touches_development:
            out.append("suspected_same_event_development")
        if r.weak_event_touches_locked:
            out.append("suspected_same_event_locked")
        if r.time_relation != "before_eval_day":
            out.append(r.time_relation)
        if not r.full_text_available:
            out.append("no_full_text")
        return sorted(out)

    H["quarantine_reasons"] = [reasons(r) for r in H.itertuples()]
    base = H["quarantine_reasons"].map(lambda rs: any(x in BASE_EXCLUSIONS for x in rs))
    suspected = H["weak_event_touches_development"] | H["weak_event_touches_locked"]
    H["strict_chronological_candidate"] = ~base & (H["time_relation"] == "before_eval_day")
    H["event_disjoint_candidate"] = ~base & ~suspected
    H["training_status"] = (H["strict_chronological_candidate"] | H["event_disjoint_candidate"]).map(
        {True: "candidate_weak_signal_only", False: "quarantined"})
    return H


# ---------------------------------------------------------------- mentions


def mention_partitions(mentions: pd.DataFrame, EA: pd.DataFrame) -> pd.DataFrame:
    """Each mention with its article's partition (mentions inherit the article's partition, so the mentions of a
    multi-event article never span partitions). Raises on a mention whose article is not in the protocol."""
    part = EA.set_index("article_id")["partition"]
    missing = sorted(set(mentions["article_id"]) - set(part.index))
    if missing:
        raise ValueError(f"mentions of articles outside the protocol: {missing[:5]}")
    out = mentions[["event_mention_id", "article_id"]].copy()
    out["partition"] = out["article_id"].map(part)
    return out
