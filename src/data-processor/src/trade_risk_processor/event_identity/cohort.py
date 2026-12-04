"""Article inventory, partitions and the extraction input of the identity cohort. Reads the per-day layer-3 policy
inputs; partitions are frozen before any reference label exists and never read one.

Outputs (immutable runs): inventory/ (one row per eligible article with its status and partition, the proxy report) and,
for the articles without an extraction, extract_input/{dataset,fulltext}/ in the layout event_data.extractrun reads."""

import hashlib
import json
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from trade_risk_processor import config as proc
from trade_risk_processor import runs
from trade_risk_processor.event_data import extractrun, schema
from trade_risk_processor.event_identity import config as cfg
from trade_risk_processor.event_protocol import partition
from trade_risk_processor.layer1_eval.rules import clean_title, dedupe_key


def order(purpose: str, key: str) -> str:
    return hashlib.sha256(f"{cfg.SEED}|{purpose}|{key}".encode()).hexdigest()


def ids_sha(ids) -> str:
    return hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()


def pinned(data_dir: Path, pin: dict) -> tuple[Path, dict]:
    """A run by id; its manifest hash is checked when the pin has one, its outputs always."""
    d = runs.run_dir(Path(data_dir) / pin["dir"], pin["run_id"])
    if not (d / runs.MANIFEST).exists():
        raise SystemExit(f"pinned run {d} is missing")
    if pin.get("manifest_sha256") and runs.sha256(d / runs.MANIFEST) != pin["manifest_sha256"]:
        raise SystemExit(f"manifest of {d} differs from the pin")
    m = json.loads((d / runs.MANIFEST).read_text())
    runs.check(d, m)
    return d, m


def link(d: Path, m: dict) -> dict:
    return {"dir": str(d.parents[1]), "run_id": m["run_id"], "manifest_sha256": runs.sha256(d / runs.MANIFEST)}


def day_base(data_dir: Path, day: str) -> Path:
    e = Path(data_dir) / "events"
    return e / "l3_policy" / day if day == "20261012" else e / "expansion_v1" / "l3_policy" / day


def day_tables(data_dir: Path, day: str) -> dict:
    out = {}
    for k, sub in (("dataset", "dataset"), ("text", "fulltext")):
        cur = runs.current(day_base(data_dir, day) / sub)
        if cur is None:
            raise SystemExit(f"{day}: no {sub} run")
        runs.check(*cur)
        out[k], out[k + "_m"] = cur
    if out["text_m"]["dataset_run"]["run_id"] != out["dataset_m"]["run_id"]:
        raise SystemExit(f"{day}: full-text run not made from the selected dataset run")
    return out | {"A": pd.read_parquet(out["dataset"] / "articles.parquet"),
                  "W": pd.read_parquet(out["dataset"] / "weak_labels.parquet"),
                  "X": pd.read_parquet(out["dataset"] / "l3_context.parquet"),
                  "T": pd.read_parquet(out["text"] / "text_articles.parquet"),
                  "C": pd.read_parquet(out["text"] / "chunks.parquet")}


# ---------------------------------------------------------------- proxies (label-independent)


def _codes(v) -> frozenset[str]:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return frozenset()
    items = v.replace(";", ",").split(",") if isinstance(v, str) else list(v)
    return frozenset(str(x).strip().upper() for x in items if str(x).strip())


def _words(s) -> frozenset[str]:
    return frozenset(dedupe_key(s).split()) if isinstance(s, str) and s else frozenset()


def _jac(a: frozenset, b: frozenset) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def proxy_pairs(L: pd.DataFrame, R: pd.DataFrame) -> pd.DataFrame:
    """Pairs (earlier, later) that may report one event, from texts, titles and layer-3 fields only."""
    rows = [{"a": a, "b": b, "rule": "near_duplicate_text", "score": round(float(max(j, c)), 4)}
            for a, b, j, c in partition.text_pairs(L, R)[["a", "b", "jaccard", "containment"]].itertuples(index=False)]
    p = cfg.PROXY

    def feats(F):
        return [(r.article_id, _words(clean_title(r.title)), _words(r.l3_measure_name), _codes(r.l3_implementers))
                for r in F.itertuples()]
    fr = feats(R)
    for a, ta, ma, ia in feats(L):
        for b, tb, mb, ib in fr:
            if min(len(ta), len(tb)) >= p["title_min_tokens"] and (s := _jac(ta, tb)) >= p["title_jaccard"]:
                rows.append({"a": a, "b": b, "rule": "title", "score": round(s, 4)})
            if ia and ia == ib and min(len(ma), len(mb)) >= p["measure_min_tokens"] \
                    and (s := _jac(ma, mb)) >= p["measure_jaccard"]:
                rows.append({"a": a, "b": b, "rule": "same_implementers_and_measure", "score": round(s, 4)})
    return pd.DataFrame(rows, columns=["a", "b", "rule", "score"]).sort_values(["a", "b", "rule"], ignore_index=True)


# ---------------------------------------------------------------- inventory


def within_day(F: pd.DataFrame) -> pd.DataFrame:
    """One seeded representative per strong-duplicate component of a day."""
    comp = partition.components(list(F["article_id"]), partition.text_pairs(F))
    F = F.assign(dup_component_id=F["article_id"].map(comp), status="kept", dup_of=None)
    for _, g in F.groupby("dup_component_id"):
        if len(g) > 1:
            keep = min(g["article_id"], key=lambda a: order("dup_keep", a))
            m = F["article_id"].isin(g["article_id"]) & F["article_id"].ne(keep)
            F.loc[m, "status"], F.loc[m, "dup_of"] = "dup_within_day", keep
    return F


def inventory(data_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    pd_, pm = pinned(data_dir, cfg.PROTOCOL)
    sd, sm = pinned(data_dir, cfg.S1_SELECTION)
    EA = pd.read_parquet(pd_ / "eval_articles.parquet", columns=["article_id", "partition"]).set_index("article_id")
    S = pd.read_parquet(sd / "selection.parquet").set_index("article_id")
    frames, inputs = [], {"protocol": cfg.PROTOCOL, "s1_selection": cfg.S1_SELECTION, "days": {}}
    for day, part in cfg.PARTITION_OF_DAY.items():
        t = day_tables(data_dir, day)
        inputs["days"][day] = {"dataset": link(t["dataset"], t["dataset_m"]), "text": link(t["text"], t["text_m"])}
        st = t["T"].merge(t["A"][["article_id", "title", "source_name", "crawl_time", "url", "gkg_record_id"]],
                          on="article_id", suffixes=("_t", ""), validate="1:1")
        el = extractrun.eligibility(st)
        F = t["X"][["article_id", "tier", "l3_implementers", "l3_affected", "l3_instrument", "l3_measure_name"]].merge(
            st[["article_id", "title", "source_name", "crawl_time", "url", "gkg_record_id", "page_date", "text",
                "text_sha256"]], on="article_id", validate="1:1")
        F["eligible"] = F["article_id"].map(el).eq("eligible")
        dropped = F[~(F["eligible"] & F["tier"].isin(cfg.TIERS))]
        F = F[F["eligible"] & F["tier"].isin(cfg.TIERS)].reset_index(drop=True)
        inputs["days"][day]["not_eligible"] = int(len(dropped))
        if day == "20261012":
            F = within_day(F)
            F["in_s1"], F["s1_stratum"] = False, None
            F["earlier_use"] = F["article_id"].map(lambda a: "development" if EA["partition"].get(a) == "development"
                                                   else "locked_never_read")
        else:                                  # the S1 selection's own duplicate rule, already frozen
            if set(F["article_id"]) != set(S.index[S["day"].eq(day)]):
                raise SystemExit(f"{day}: eligible articles differ from the frozen S1 selection")
            sel = S.loc[F["article_id"]]
            if list(sel["text_sha256"]) != list(F["text_sha256"]):
                raise SystemExit(f"{day}: text hashes differ from the frozen S1 selection")
            F["dup_component_id"] = list(sel["dup_component_id"])
            F["status"] = [r if r.startswith("dup") else "kept" for r in sel["pool_reason"]]
            F["dup_of"] = [x if isinstance(x, str) else None for x in sel["dup_of"]]
            F["in_s1"] = [bool(x) for x in sel["s1"]]
            F["s1_stratum"] = [x if isinstance(x, str) else None for x in sel["stratum"]]
            F["earlier_use"] = ["s1_clusters_inspected" if x else "none" for x in F["in_s1"]]
        F["day"], F["partition"] = day, part
        frames.append(F)
    I = pd.concat(frames, ignore_index=True)
    for c in ("article_id", "url"):
        if I[c].duplicated().any():
            raise SystemExit(f"duplicate {c} in the inventory")
    K = I[I["status"].eq("kept")]
    tr, va, te = (K[K["partition"].eq(p)] for p in ("train", "validation", "test"))
    P = pd.concat([proxy_pairs(tr, pd.concat([va, te])).assign(scope="train_vs_later"),
                   proxy_pairs(va, te).assign(scope="validation_vs_test")], ignore_index=True)
    bad = set(P.loc[P["scope"].eq("train_vs_later"), "a"])
    I.loc[I["article_id"].isin(bad) & I["status"].eq("kept"), "status"] = "train_excluded_overlap_proxy"
    flagged = set(P.loc[P["scope"].eq("validation_vs_test"), "a"])
    I["validation_test_proxy"] = I["article_id"].isin(flagged)
    inputs["proxy_rules"] = cfg.PROXY
    return I, P, inputs


def _publish(out: Path, frames: dict, manifest: dict) -> dict:
    run_id = runs.new_run_id()
    tmp = runs.begin(out, run_id)
    try:
        for fn, (df, sch) in frames.items():
            if sch is None:
                df.to_parquet(tmp / fn, index=False, compression="zstd")
            else:
                pq.write_table(schema.table(df, sch), tmp / fn, compression="zstd")
        m = {"run_id": run_id, "created_at": runs.now(), "code_version": proc.CODE_VERSION, "version": cfg.VERSION,
             **manifest, "outputs": {fn: {"rows": len(df), "sha256": runs.sha256(tmp / fn)}
                                     for fn, (df, _) in frames.items()}}
        runs.publish(out, tmp, m)
    except BaseException:
        runs.discard(tmp)
        raise
    return m


def existing(data_dir: Path) -> pd.DataFrame:
    """article_id -> the extraction run that already has it (checked: same prompt and schema, final status)."""
    rows = []
    for name, pin in cfg.EXTRACTIONS.items():
        d, m = pinned(data_dir, pin)
        s = m["settings"]
        if s["prompt_sha256"] != cfg.EXTRACT_PROMPT_SHA or s["schema_sha256"] != cfg.EXTRACT_SCHEMA_SHA:
            raise SystemExit(f"extraction {name} was made with another prompt or schema")
        R = pd.read_parquet(d / "article_results.parquet", columns=["article_id", "status", "n_mentions",
                                                                    "text_sha256"])
        rows.append(R.assign(extraction=name))
    R = pd.concat(rows, ignore_index=True)
    if R["article_id"].duplicated().any():
        raise SystemExit("an article is in two extraction runs")
    return R[R["status"].isin(["ok", "no_events"])]


def freeze(data_dir: Path | None = None, root: Path | None = None) -> dict:
    """Publish the inventory, the proxy report and the pending articles' extraction input; write PARTITIONS.json once."""
    data_dir, root = Path(data_dir or proc.DATA_DIR), Path(root or cfg.ROOT)
    I, P, inputs = inventory(data_dir)
    X = existing(data_dir).set_index("article_id")
    for a, t in zip(I["article_id"], I["text_sha256"]):
        if a in X.index and X.at[a, "text_sha256"] != t:
            raise SystemExit(f"{a}: extracted from another text")
    I["extraction"] = I["article_id"].map(lambda a: X["extraction"].get(a, "pending"))
    cols = ["article_id", "day", "partition", "status", "dup_of", "dup_component_id", "in_s1", "s1_stratum",
            "earlier_use", "validation_test_proxy", "extraction", "tier", "title", "source_name", "url",
            "gkg_record_id", "crawl_time", "page_date", "text_sha256", "l3_instrument"]
    Inv = I[cols].sort_values("article_id", ignore_index=True)
    Inv["l3_instrument"] = Inv["l3_instrument"].astype("string")
    pending = sorted(I.loc[I["extraction"].eq("pending") & I["status"].isin(["kept"]), "article_id"])
    kept = Inv[Inv["status"].eq("kept")]
    rec = {"version": cfg.VERSION, "seed": cfg.SEED, "partition_of_day": cfg.PARTITION_OF_DAY,
           "tiers": list(cfg.TIERS), "proxy": cfg.PROXY, "inputs": inputs,
           "ids_sha256": {p: ids_sha(g["article_id"]) for p, g in kept.groupby("partition")},
           "pending_sha256": ids_sha(pending),
           "counts": {"eligible": len(Inv), "status": _vc(Inv["status"]), "kept_by_partition": _vc(kept["partition"]),
                      "kept_by_day": _vc(kept["day"]), "kept_in_s1_by_partition": _vc(kept.loc[kept["in_s1"],
                                                                                               "partition"]),
                      "kept_extraction": _vc(kept["extraction"]), "pending": len(pending),
                      "proxy_pairs": _vc(P["scope"] + ":" + P["rule"]),
                      "validation_articles_flagged_vs_test": int(kept["validation_test_proxy"].sum())}}
    fz = root / "PARTITIONS.json"
    if fz.exists():
        old = json.loads(fz.read_text())
        if any(old[k] != json.loads(json.dumps(rec[k])) for k in ("partition_of_day", "ids_sha256", "pending_sha256",
                                                                  "proxy")):
            raise SystemExit("partitions are frozen with other contents; refusing to change them")
        return old
    root.mkdir(parents=True, exist_ok=True)
    m = _publish(root / "inventory", {"inventory.parquet": (Inv, None), "proxy_pairs.parquet": (P, None)},
                 {"stage": "inventory", "inputs": inputs, "counts": rec["counts"]})
    rec["inventory_run"] = {"dir": str((root / "inventory").relative_to(data_dir)), "run_id": m["run_id"]}
    if pending:
        T = {k: [] for k in "AWXTC"}
        for day in cfg.PARTITION_OF_DAY:
            t = day_tables(data_dir, day)
            for k in T:
                T[k].append(t[k][t[k]["article_id"].isin(pending)])
        A, W, X2, Tx, C = (pd.concat(T[k], ignore_index=True).sort_values("article_id", ignore_index=True)
                           for k in "AWXTC")
        C = C.sort_values(["article_id", "chunk_index"], ignore_index=True)
        base = root / "extract_input"
        dm = _publish(base / "dataset", {"articles.parquet": (A, schema.ARTICLES), "weak_labels.parquet": (W, None),
                                         "l3_context.parquet": (X2, None)},
                      {"dataset": "identity_cohort", "stage": "dataset", "rule": "pending rows, unchanged"})
        dl = {"dir": str(base / "dataset"), "run_id": dm["run_id"],
              "manifest_sha256": runs.sha256(runs.run_dir(base / "dataset", dm["run_id"]) / runs.MANIFEST)}
        tm = _publish(base / "fulltext", {"text_articles.parquet": (Tx, schema.TEXT_ARTICLES),
                                          "chunks.parquet": (C, schema.CHUNKS)},
                      {"dataset": "identity_cohort_fulltext", "stage": "fulltext", "dataset_run": dl,
                       "rule": "pending rows, unchanged"})
        rec["extract_input"] = {"dataset_run": dm["run_id"], "text_run": tm["run_id"]}
    rec["pending"] = pending
    rec["frozen_at"] = runs.now()
    runs.write_json(fz, rec)
    return rec


def _vc(s) -> dict:
    return {str(k): int(v) for k, v in s.value_counts(dropna=False).sort_index().items()}


def load_frozen(root: Path | None = None) -> dict:
    p = Path(root or cfg.ROOT) / "PARTITIONS.json"
    if not p.exists():
        raise SystemExit("partitions are not frozen")
    return json.loads(p.read_text())
