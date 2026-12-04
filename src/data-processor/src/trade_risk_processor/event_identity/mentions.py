"""The frozen mention table: every extract-v2 mention of every kept article, with its partition, article fields and
cited evidence. All five clustering methods and the annotators read this table; nothing in it comes from a method."""

import json
from pathlib import Path

import pandas as pd

from trade_risk_processor import config as proc
from trade_risk_processor import runs
from trade_risk_processor.event_identity import cohort
from trade_risk_processor.event_identity import config as cfg

REQUIRED = ["mention_id", "article_id", "mention_index", "partition", "day", "in_s1", "description", "modality",
            "is_primary", "salience_score", "evidence_confidence", "event_date", "effective_date", "chunk_ids",
            "evidence", "title", "source_name", "crawl_time", "page_date", "gkg_record_id", "extraction",
            "l3_implementers", "l3_affected", "l3_instrument"]


def _s(x):
    return x if isinstance(x, str) and x else None


def build(data_dir: Path, root: Path) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """(mentions, article outcomes, links). Refuses a kept article without a final extraction, except failed ones,
    which are listed and excluded for every method alike."""
    fz = cohort.load_frozen(root)
    I = pd.read_parquet(cohort.pinned(data_dir, fz["inventory_run"])[0] / "inventory.parquet")
    K = I[I["status"].eq("kept")].set_index("article_id")
    if {p: cohort.ids_sha(g.index) for p, g in K.groupby("partition")} != fz["ids_sha256"]:
        raise SystemExit("inventory does not match the frozen partitions")
    srcs, links = [], {}
    for name, pin in cfg.EXTRACTIONS.items():
        srcs.append((name, *cohort.pinned(data_dir, pin)))
    if fz["pending"]:
        cur = runs.current(root / "extraction")
        if cur is None:
            raise SystemExit("the pending articles have no extraction run yet")
        runs.check(*cur)
        srcs.append(("identity_v2", *cur))
    ms, rs = [], []
    for name, d, m in srcs:
        s = m["settings"]
        if s["prompt_sha256"] != cfg.EXTRACT_PROMPT_SHA or s["schema_sha256"] != cfg.EXTRACT_SCHEMA_SHA:
            raise SystemExit(f"extraction {name} used another prompt or schema")
        links[name] = {"run_id": m["run_id"], "manifest_sha256": runs.sha256(d / runs.MANIFEST)}
        R = pd.read_parquet(d / "article_results.parquet", columns=["article_id", "status", "n_mentions", "text_sha256"])
        M = pd.read_parquet(d / "event_mentions.parquet")
        ms.append(M[M["article_id"].isin(K.index)].assign(extraction=name))
        rs.append(R[R["article_id"].isin(K.index)].assign(extraction=name))
    M, R = pd.concat(ms, ignore_index=True), pd.concat(rs, ignore_index=True)
    if R["article_id"].duplicated().any() or M["event_mention_id"].duplicated().any():
        raise SystemExit("duplicate article or mention ids across extraction runs")
    if set(R["article_id"]) != set(K.index):
        raise SystemExit(f"{len(set(K.index) - set(R['article_id']))} kept articles are in no extraction run")
    bad_text = [a for a, t in zip(R["article_id"], R["text_sha256"]) if K.at[a, "text_sha256"] != t]
    if bad_text:
        raise SystemExit(f"{len(bad_text)} articles were extracted from another text: {bad_text[:3]}")
    n = M.groupby("article_id").size()
    for r in R[R["status"].eq("ok")].itertuples():
        if n.get(r.article_id, 0) != r.n_mentions:
            raise SystemExit(f"{r.article_id}: {n.get(r.article_id, 0)} mention rows, {r.n_mentions} recorded")
    T, C, X = {}, {}, {}
    for day in cfg.PARTITION_OF_DAY:
        t = cohort.day_tables(data_dir, day)
        T |= dict(zip(t["T"]["article_id"], t["T"]["text"]))
        C |= {r.chunk_id: (r.article_id, int(r.chunk_index), int(r.char_start), int(r.char_end))
              for r in t["C"].itertuples()}
        X |= {r.article_id: r for r in t["X"][["article_id", "l3_implementers", "l3_affected", "l3_instrument"]].itertuples()}
    rows = []
    for r in M.itertuples():
        a, k = r.article_id, K.loc[r.article_id]
        ids = list(r.supporting_chunk_ids)
        for c in ids:
            if c not in C or C[c][0] != a:
                raise SystemExit(f"{r.event_mention_id}: cites chunk {c}, not of its article")
        ids.sort(key=lambda c: C[c][1])
        ev = [" ".join(T[a][C[c][2]:C[c][3]].split())[:cfg.MENTION_EVIDENCE_CHARS]
              for c in ids[:cfg.ANCHOR_EVIDENCE["chunks"]]]
        x = X[a]
        rows.append({"mention_id": r.event_mention_id, "article_id": a, "mention_index": int(r.mention_index),
                     "partition": k["partition"], "day": k["day"], "in_s1": bool(k["in_s1"]),
                     "description": r.description, "modality": r.modality, "is_primary": bool(r.is_primary),
                     "salience_score": int(r.salience_score), "evidence_confidence": r.evidence_confidence,
                     "event_date": _s(r.event_date), "effective_date": _s(r.effective_date), "chunk_ids": ids,
                     "evidence": ev, "title": k["title"], "source_name": k["source_name"],
                     "crawl_time": pd.Timestamp(k["crawl_time"]).strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "page_date": _s(k["page_date"]), "gkg_record_id": k["gkg_record_id"], "extraction": r.extraction,
                     "l3_implementers": sorted(cohort._codes(x.l3_implementers)),
                     "l3_affected": sorted(cohort._codes(x.l3_affected)), "l3_instrument": _s(x.l3_instrument)})
    D = pd.DataFrame(rows, columns=REQUIRED).sort_values(["crawl_time", "article_id", "mention_index"],
                                                         ignore_index=True)     # the shared stream order
    if D["description"].str.strip().eq("").any() or D["evidence"].map(len).eq(0).any():
        raise SystemExit("a mention has no description or no evidence")
    return D, R.sort_values("article_id", ignore_index=True), links


def freeze(data_dir: Path | None = None, root: Path | None = None) -> dict:
    data_dir, root = Path(data_dir or proc.DATA_DIR), Path(root or cfg.ROOT)
    D, R, links = build(data_dir, root)
    fz = cohort.load_frozen(root)
    fp = runs.fingerprint({"inventory": fz["inventory_run"], "links": links, "version": cfg.VERSION})
    cur = runs.current(root / "mentions")
    if cur and cur[1]["input_fingerprint"] == fp and runs.valid(*cur):
        return cur[1]
    failed = R[~R["status"].isin(["ok", "no_events"])]
    stats = {"mentions": len(D), "articles_with_mentions": int(D["article_id"].nunique()),
             "by_partition": {p: {"articles": int((R["article_id"].isin(_ids(fz, data_dir, p))).sum()),
                                  "articles_with_mentions": int(g["article_id"].nunique()), "mentions": len(g),
                                  "multi_mention_articles": int((g.groupby("article_id").size() > 1).sum())}
                              for p, g in D.groupby("partition")},
             "by_day": cohort._vc(D["day"]), "s1_mentions": int(D["in_s1"].sum()),
             "article_status": cohort._vc(R["status"]),
             "excluded_failed_extraction": sorted(failed["article_id"]),
             "mention_ids_sha256": cohort.ids_sha(D["mention_id"])}
    return cohort._publish(root / "mentions", {"mentions.parquet": (D, None), "articles.parquet": (R, None)},
                           {"stage": "mentions", "input_fingerprint": fp, "inventory_run": fz["inventory_run"],
                            "extractions": links, "stats": stats})


def _ids(fz: dict, data_dir: Path, part: str) -> set:
    I = pd.read_parquet(cohort.pinned(data_dir, fz["inventory_run"])[0] / "inventory.parquet",
                        columns=["article_id", "status", "partition"])
    return set(I.loc[I["status"].eq("kept") & I["partition"].eq(part), "article_id"])


def freeze_passages(data_dir: Path | None = None, root: Path | None = None) -> dict:
    """The full text of every cited chunk, per mention. The mention table keeps only the first characters of a chunk, which
    can miss the sentence that supports the mention; the prompts choose their passages from these."""
    data_dir, root = Path(data_dir or proc.DATA_DIR), Path(root or cfg.ROOT)
    cur = runs.current(root / "mentions")
    if cur is None:
        raise SystemExit("the mention table is not frozen")
    D = pd.read_parquet(cur[0] / "mentions.parquet", columns=["mention_id", "article_id", "day", "chunk_ids"])
    rows = []
    for day, g in D.groupby("day"):
        t = cohort.day_tables(data_dir, day)
        T = dict(zip(t["T"]["article_id"], t["T"]["text"]))
        C = {r.chunk_id: (r.article_id, int(r.char_start), int(r.char_end)) for r in t["C"].itertuples()}
        for r in g.itertuples():
            ps = []
            for c in r.chunk_ids:
                a, i, j = C[c]
                if a != r.article_id:
                    raise SystemExit(f"{r.mention_id}: chunk {c} is not of its article")
                ps.append(" ".join(T[a][i:j].split()))
            rows.append({"mention_id": r.mention_id, "passages": ps})
    P = pd.DataFrame(rows).sort_values("mention_id", ignore_index=True)
    fp = runs.fingerprint({"mentions": cur[1]["run_id"]})
    old = runs.current(root / "passages")
    if old and old[1]["input_fingerprint"] == fp and runs.valid(*old):
        return old[1]
    return cohort._publish(root / "passages", {"passages.parquet": (P, None)},
                           {"stage": "passages", "input_fingerprint": fp, "mentions_run": cur[1]["run_id"]})


def load(root: Path | None = None, table: str = "mentions") -> tuple[list[dict], dict]:
    """The frozen mentions as dicts in stream order, and their run's manifest link. `table` names another frozen table of the
    same layout (the Disruption extension, `extension.TABLE`); its passages sit in `<table>_passages`."""
    root = Path(root or cfg.ROOT)
    cur = runs.current(root / table)
    if cur is None:
        raise SystemExit(f"the mention table {table!r} is not frozen")
    runs.check(*cur)
    D = pd.read_parquet(cur[0] / "mentions.parquet")
    pc = runs.current(root / ("passages" if table == "mentions" else f"{table}_passages"))
    if pc is None or pc[1]["mentions_run"] != cur[1]["run_id"]:
        raise SystemExit("the passages of this mention table are not frozen")
    runs.check(*pc)
    P = pd.read_parquet(pc[0] / "passages.parquet").set_index("mention_id")["passages"]
    D["evidence"] = [list(P[i]) for i in D["mention_id"]]
    return records(D), {"run_id": cur[1]["run_id"], "manifest_sha256": runs.sha256(cur[0] / runs.MANIFEST),
                        "mention_ids_sha256": cur[1]["stats"]["mention_ids_sha256"], "passages_run": pc[1]["run_id"]}


def records(D: pd.DataFrame) -> list[dict]:
    out = []
    for r in D.to_dict("records"):
        r["id"] = r["mention_id"]
        for c in ("evidence", "chunk_ids", "l3_implementers", "l3_affected", "countries"):
            if c in r:
                r[c] = [] if r[c] is None else [str(x) for x in r[c]]
        for c in ("event_date", "effective_date", "page_date", "l3_instrument", "place", "chokepoint", "disruption_type",
                  "disruption_status"):
            if c in r:
                r[c] = _s(r[c])
        out.append(r)
    return out


def dump(recs: list[dict]) -> str:
    return json.dumps(recs, sort_keys=True, ensure_ascii=False)
