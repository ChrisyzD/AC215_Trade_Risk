"""Load the pinned sources, build the protocol tables, check them, and publish one immutable run under
<DATA_DIR>/events/eval_protocol/runs/<run_id>/ (runs.py: partial folder, checked, renamed, then CURRENT.json).

Deterministic: the same pinned sources, settings and protocol code give byte-identical outputs. A build whose input
fingerprint equals the selected run's keeps that run; verify() rebuilds in memory and compares every output's SHA-256
with the published run. Sources are read only; nothing outside the protocol's own folder is written.
"""

import hashlib
import io
import json
import logging
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from trade_risk_processor import config as proc
from trade_risk_processor import runs
from trade_risk_processor.event_data import schema
from trade_risk_processor.event_protocol import blind, contracts, partition
from trade_risk_processor.event_protocol import config as cfg

log = logging.getLogger(__name__)

OUTPUTS = {"eval_articles.parquet": contracts.EVAL_ARTICLES, "dup_pairs.parquet": contracts.DUP_PAIRS,
           "historical_inventory.parquet": contracts.HISTORICAL, "reference_input.parquet": contracts.REFERENCE_INPUT}
CODE_FILES = ("__init__.py", "config.py", "contracts.py", "partition.py", "blind.py", "build.py")


def out_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "events" / "eval_protocol"


# ---------------------------------------------------------------- sources


def source_dir(data_dir: Path, name: str) -> Path:
    s = cfg.SOURCES[name]
    return Path(data_dir) / s["dir"] / "runs" / s["run_id"]


def load_sources(data_dir: Path, sources: dict | None = None) -> dict:
    """{name: (run dir, manifest)} of every pinned source, read by run id (never CURRENT.json). Refuses a missing run,
    a manifest whose SHA-256 is not the pinned one, or outputs that no longer match their manifest."""
    out = {}
    for name, s in (sources or cfg.SOURCES).items():
        d = Path(data_dir) / s["dir"] / "runs" / s["run_id"]
        mp = d / runs.MANIFEST
        if not mp.exists():
            raise SystemExit(f"pinned source {name}: {mp} is missing")
        if runs.sha256(mp) != s["manifest_sha256"]:
            raise SystemExit(f"pinned source {name}: manifest of run {s['run_id']} is not the pinned one")
        m = json.loads(mp.read_text())
        if m.get("run_id") != s["run_id"]:
            raise SystemExit(f"pinned source {name}: manifest names run {m.get('run_id')}")
        runs.check(d, m)
        missing = [f for f in s["files"] if f not in m["outputs"]]
        if missing:
            raise SystemExit(f"pinned source {name}: {missing} not in its manifest outputs")
        out[name] = (d, m)
    return out


def read(src: dict) -> dict:
    """The source tables the protocol uses."""
    def rp(name: str, f: str, **kw) -> pd.DataFrame:
        return pd.read_parquet(src[name][0] / f, **kw)
    return {
        "A": rp("l3_dataset", "articles.parquet", columns=["article_id", "gkg_record_id", "title", "source_name",
                                                            "crawl_time"]),
        "ctx": rp("l3_dataset", "l3_context.parquet", columns=["article_id", "tier", "l3_summary"]),
        "PI": rp("policy_input", "input.parquet", columns=["GKGRECORDID"]),
        "T": rp("l3_fulltext", "text_articles.parquet", columns=[
            "article_id", "extraction_status", "text", "text_sha256", "partial_text", "boilerplate_suspected",
            "page_date"]),
        "C": rp("l3_fulltext", "chunks.parquet", columns=["chunk_id", "article_id", "chunk_index", "char_start",
                                                           "char_end", "text"]),
        "PA": rp("l3_pilot_extraction", "article_results.parquet", columns=["article_id", "status", "n_mentions"]),
        "PM": rp("l3_pilot_extraction", "event_mentions.parquet", columns=["event_mention_id", "article_id",
                                                                            "description"]),
        "GA": rp("gold_dataset", "articles.parquet", columns=["article_id", "week_start", "title", "crawl_time"]),
        "GW": rp("gold_dataset", "weak_labels.parquet", columns=["article_id", "weak_event_id", "weak_event_title",
                                                                 "event_kind", "map_conflict"]),
        "GS": rp("gold_dataset", "splits.parquet", columns=["article_id", "split", "split_unit", "split_reason",
                                                            "in_pilot"]),
        "GT": rp("gold_fulltext", "text_articles.parquet", columns=["article_id", "extraction_status", "text",
                                                                     "text_sha256"]),
        "GP": rp("gold_llm_pilot", "article_results.parquet", columns=["article_id"]),
    }


# ---------------------------------------------------------------- tables


def dup_table(l3_text, l3_title, g_text, g_title, EA: pd.DataFrame, GS: pd.DataFrame) -> pd.DataFrame:
    part = EA.set_index("article_id")["partition"]
    gsplit = GS.set_index("article_id")["split"]
    frames = []
    for kind, scope, P in (("text", "l3_l3", l3_text), ("title", "l3_l3", l3_title),
                           ("text", "gold_l3", g_text), ("title", "gold_l3", g_title)):
        if not len(P):
            continue
        P = P.copy()
        P["kind"], P["scope"] = kind, scope
        if "containment" not in P:
            P["containment"] = None
        P["group_a"] = P["a"].map(part) if scope == "l3_l3" else "gold:" + P["a"].map(gsplit)
        P["group_b"] = P["b"].map(part)
        frames.append(P)
    cols = contracts.DUP_PAIRS.names
    D = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=cols)
    D["cross_group"] = D["group_a"] != D["group_b"]
    return D[cols].sort_values(["scope", "kind", "a", "b"], ignore_index=True)


def make(data_dir: Path, sources: dict | None = None) -> dict:
    """Every protocol table, the checks and the statistics, from the pinned sources."""
    src = load_sources(data_dir, sources)
    X = read(src)
    rid = {k: v[1]["run_id"] for k, v in src.items()}
    pilot = set(X["PA"]["article_id"])
    GS = X["GS"]
    gold = GS[["article_id", "split", "in_pilot"]].rename(columns={"split": "gold_split", "in_pilot": "gold_in_pilot"})

    l3_text = partition.text_pairs(X["T"])
    l3_title = partition.title_pairs(X["A"][["article_id", "title"]])
    EA = partition.eval_articles(X["A"], X["T"], pilot, gold, l3_text, l3_title, rid, set(X["GP"]["article_id"]))
    g_text = partition.text_pairs(X["GT"], X["T"])
    g_text = g_text[g_text["a"] != g_text["b"]]
    g_title = partition.title_pairs(X["GA"][["article_id", "title"]], X["A"][["article_id", "title"]])
    g_title = g_title[g_title["a"] != g_title["b"]]
    D = dup_table(l3_text, l3_title, g_text, g_title, EA, GS)
    H = partition.historical(X["GA"], X["GW"], GS, X["GT"], EA, D[D["scope"] == "gold_l3"])
    cohort = sorted(EA.loc[EA["partition"] != cfg.OUTSIDE, "article_id"])
    P = blind.project(X["A"], X["T"], X["C"], cohort)
    MP = partition.mention_partitions(X["PM"], EA)
    leaks = blind.leak_scan(P, {"gemini_mention_description": list(X["PM"]["description"]),
                                "l3_summary": list(X["ctx"]["l3_summary"].dropna()),
                                "weak_event_title": list(X["GW"]["weak_event_title"])})
    tables = {"eval_articles.parquet": EA[contracts.EVAL_ARTICLES.names],
              "dup_pairs.parquet": D, "historical_inventory.parquet": H[contracts.HISTORICAL.names],
              "reference_input.parquet": P}
    chk = checks(src, X, EA, D, H, P, MP, leaks)
    return {"tables": tables, "checks": chk, "stats": stats(X, EA, D, H, MP, leaks), "sources": src, "run_ids": rid}


def checks(src, X, EA, D, H, P, MP, leaks) -> dict:
    l3m = src["l3_fulltext"][1]
    cohort = EA[EA["partition"] != cfg.OUTSIDE]
    comp_parts = cohort.groupby("dup_component_id")["partition"].nunique()
    src_elig = sum(v for k, v in l3m["counts"]["eligibility"].items() if k.endswith("|eligible"))
    hist = EA.loc[EA["hist_overlap"], "hist_split"].value_counts().to_dict()
    tx = X["T"].set_index("article_id")["text_sha256"]
    gl3 = D[D["scope"] == "gold_l3"]
    out = {
        "articles_unique": not EA["article_id"].duplicated().any(),
        "every_l3_article_once": len(EA) == len(X["PI"]) == len(X["A"]) and set(EA["article_id"]) == set(X["A"][
            "article_id"]),
        "partitions_known": EA["partition"].isin(cfg.PARTITIONS).all(),
        "cohort_is_every_eligible_article": set(cohort["article_id"]) == set(
            EA.loc[EA["eligibility"] == "eligible", "article_id"]),
        "eligible_count_matches_source_manifest": int((EA["eligibility"] == "eligible").sum()) == src_elig,
        "development_locked_disjoint": not (set(EA.loc[EA["partition"] == cfg.DEVELOPMENT, "article_id"]) &
                                            set(EA.loc[EA["partition"] == cfg.LOCKED, "article_id"])),
        "no_dup_component_across_partitions": bool((comp_parts <= 1).all()),
        "no_l3_text_dup_pair_across_partitions": not D[(D["scope"] == "l3_l3") & (D["kind"] == "text") & D[
            "group_a"].isin([cfg.DEVELOPMENT, cfg.LOCKED]) & D["group_b"].isin([cfg.DEVELOPMENT, cfg.LOCKED])][
            "cross_group"].any(),
        "pilot_in_development": set(X["PA"]["article_id"]) <= set(
            EA.loc[EA["partition"] == cfg.DEVELOPMENT, "article_id"]),
        "pilot_mentions_in_development": bool((MP["partition"] == cfg.DEVELOPMENT).all()),
        "hist_overlap_matches_source_manifest": hist == src["l3_dataset"][1]["counts"]["gold_overlap"],
        "text_hash_matches_source": bool((EA["text_sha256"].fillna("") == EA["article_id"].map(tx).fillna("")).all()),
        "cohort_within_eval_day": bool(cohort["crawl_time"].between(cfg.EVAL_DAY_START, cfg.EVAL_DAY_END,
                                                                    inclusive="left").all()),
        "reference_input_allowlist_and_content": not blind.validate(P, X["T"], X["C"]),
        "reference_input_is_cohort": list(P["article_id"]) == sorted(cohort["article_id"]),
        "no_model_text_in_reference_input": not leaks["gemini_mention_description"] and not leaks["l3_summary"],
        "historical_every_gold_article_once": len(H) == len(X["GA"]) and not H["article_id"].duplicated().any(),
        "historical_l3_overlap_never_candidate": not (H["l3_overlap"] & (H["strict_chronological_candidate"] |
                                                                         H["event_disjoint_candidate"])).any(),
        "historical_near_dup_never_candidate": not ((H["near_dup_development"] | H["near_dup_locked"]) & (
            H["strict_chronological_candidate"] | H["event_disjoint_candidate"])).any(),
        "historical_strict_candidates_before_eval_day": bool(
            (H.loc[H["strict_chronological_candidate"], "crawl_time"] < cfg.EVAL_DAY_START).all()),
        "historical_gold_l3_pairs_known": set(gl3["a"]) <= set(H["article_id"]),
    }
    return {k: bool(v) for k, v in out.items()}


def stats(X, EA, D, H, MP, leaks) -> dict:
    tier = X["ctx"].set_index("article_id")["tier"]
    E = EA.assign(tier=EA["article_id"].map(tier))
    coh = E[E["partition"] != cfg.OUTSIDE]
    comp = E.groupby("dup_component_id").agg(n=("article_id", "size"), parts=("partition", lambda s: sorted(set(s))))
    multi = comp[comp["n"] > 1]
    dev = E[E["partition"] == cfg.DEVELOPMENT]
    reasons = pd.Series([r for rs in E["risk_reasons"] for r in rs]).value_counts().sort_index().to_dict()
    hreasons = pd.Series([r for rs in H["quarantine_reasons"] for r in rs]).value_counts().sort_index().to_dict()

    def counts(s: pd.Series) -> dict:
        return {str(k): int(v) for k, v in s.value_counts().sort_index().items()}

    return {
        "l3_articles": len(E),
        "partitions": counts(E["partition"]),
        "partition_by_tier": {f"{p}|{t}": int(n) for (p, t), n in E.groupby(["partition", "tier"]).size().items()},
        "eligibility": counts(E["eligibility"]),
        "development_ids": sorted(dev["article_id"]),
        "development_added_by_dup_closure": sorted(set(dev["article_id"]) - set(X["PA"]["article_id"])),
        "dup_components_multi": int(len(multi)), "articles_in_multi_components": int(multi["n"].sum()),
        "dup_component_sizes": counts(multi["n"]),
        "dup_components_touching_development": int(sum(cfg.DEVELOPMENT in p for p in multi["parts"])),
        "identical_text_pairs_l3": int(((D["scope"] == "l3_l3") & (D["kind"] == "text") & D["identical"]).sum()),
        "pairs": {f"{s}|{k}": int(n) for (s, k), n in D.groupby(["scope", "kind"]).size().items()},
        "title_pairs_cross_partition_l3": int(((D["scope"] == "l3_l3") & (D["kind"] == "title") & D["cross_group"] &
                                               D["group_a"].isin([cfg.DEVELOPMENT, cfg.LOCKED]) &
                                               D["group_b"].isin([cfg.DEVELOPMENT, cfg.LOCKED])).sum()),
        "hist_overlap_by_partition": {f"{p}|{s}": int(n) for (p, s), n in
                                      E[E["hist_overlap"]].groupby(["partition", "hist_split"]).size().items()},
        "risk_reasons": {k: int(v) for k, v in reasons.items()},
        "cohort_with_any_risk_reason": int(coh["risk_reasons"].map(len).gt(0).sum()),
        "pilot_mentions": int(len(MP)), "pilot_articles_with_mentions": int(MP["article_id"].nunique()),
        "leak_scan_hits": {k: len(v) for k, v in leaks.items()},
        "leak_scan_weak_event_title_articles": leaks["weak_event_title"],
        "historical": {
            "articles": len(H), "training_status": counts(H["training_status"]),
            "time_relation": counts(H["time_relation"]),
            "strict_chronological_candidates": int(H["strict_chronological_candidate"].sum()),
            "event_disjoint_candidates": int(H["event_disjoint_candidate"].sum()),
            "both_candidates": int((H["strict_chronological_candidate"] & H["event_disjoint_candidate"]).sum()),
            "candidates_with_full_text": int(((H["strict_chronological_candidate"] | H["event_disjoint_candidate"]) &
                                              H["full_text_available"]).sum()),
            "event_disjoint_candidate_weak_events": int(H.loc[H["event_disjoint_candidate"],
                                                              "weak_event_id"].nunique()),
            "strict_candidate_weak_events": int(H.loc[H["strict_chronological_candidate"],
                                                      "weak_event_id"].nunique()),
            "quarantine_reasons": {k: int(v) for k, v in hreasons.items()},
        },
    }


# ---------------------------------------------------------------- publish and verify


def parquet_bytes(df: pd.DataFrame, sch) -> bytes:
    buf = io.BytesIO()
    pq.write_table(schema.table(df, sch), buf)
    return buf.getvalue()


def code_sha256() -> str:
    here = Path(__file__).parent
    h = hashlib.sha256()
    for f in CODE_FILES:
        h.update(f.encode() + b"\0" + (here / f).read_bytes())
    return h.hexdigest()


def fingerprint(sources: dict | None = None) -> str:
    s = sources or cfg.SOURCES
    return runs.fingerprint({"sources": {k: [v["run_id"], v["manifest_sha256"]] for k, v in sorted(s.items())},
                             "settings": cfg.settings(), "code": code_sha256()})


def build(data_dir: Path | None = None, sources: dict | None = None) -> tuple[dict, bool]:
    """(manifest, new): publish a protocol run, or keep the selected one when its fingerprint is the same and its
    outputs still match. Refuses to publish when any check fails."""
    data_dir = Path(data_dir or proc.DATA_DIR)
    od = out_dir(data_dir)
    fp = fingerprint(sources)
    cur = runs.current(od)
    if cur and cur[1].get("input_fingerprint") == fp and runs.valid(*cur):
        log.info("kept run %s (same fingerprint %s)", cur[1]["run_id"], fp)
        return cur[1], False
    res = make(data_dir, sources)
    failed = sorted(k for k, v in res["checks"].items() if not v)
    if failed:
        raise SystemExit(f"protocol checks failed, nothing published: {failed}")
    run_id = runs.new_run_id()
    tmp = runs.begin(od, run_id)
    try:
        outputs = {}
        for name, sch in OUTPUTS.items():
            b = parquet_bytes(res["tables"][name], sch)
            (tmp / name).write_bytes(b)
            outputs[name] = {"rows": len(res["tables"][name]), "sha256": hashlib.sha256(b).hexdigest()}
        manifest = {
            "dataset": "eval_protocol", "version": cfg.VERSION, "guideline_version": cfg.GUIDELINE_VERSION,
            "run_id": run_id, "created_at": runs.now(), "code_version": proc.CODE_VERSION,
            "code_sha256": code_sha256(), "input_fingerprint": fp,
            "sources": {k: {"dir": (sources or cfg.SOURCES)[k]["dir"], "run_id": v[1]["run_id"],
                            "manifest_sha256": (sources or cfg.SOURCES)[k]["manifest_sha256"],
                            "files": {f: v[1]["outputs"][f]["sha256"] for f in (sources or cfg.SOURCES)[k]["files"]}}
                        for k, v in sorted(res["sources"].items())},
            "settings": cfg.settings(),
            "rules": {
                "partition": "development = eligible articles in a strong text-duplicate component holding a pilot "
                             "article; locked_evaluation = the other eligible articles; not_in_cohort = not eligible",
                "event_level_independence": "NOT guaranteed: development and locked evaluation come from the same "
                                            "day and share underlying events; the split is article- and "
                                            "duplicate-disjoint only",
                "weak_labels": "historical weak event ids are leakage-risk signals only, never identity labels",
                "historical_settings": "strict_chronological: crawl_time before the eval day; event_disjoint: no "
                                       "suspected same-event overlap by weak event or split unit; neither is "
                                       "claimed leakage-free",
                "reference_input": "blind.ALLOWED columns only; no model output, labels, tiers or partitions",
            },
            "checks": res["checks"], "stats": res["stats"], "outputs": outputs,
            "versions": {"pandas": pd.__version__, "pyarrow": pa.__version__},
        }
        final = runs.publish(od, tmp, manifest)
    except BaseException:
        runs.discard(tmp)
        raise
    log.info("published %s", final)
    return manifest, True


def verify(data_dir: Path | None = None, run_id: str | None = None, sources: dict | None = None) -> dict:
    """Check a published protocol run (the selected one by default): its outputs match its manifest, its sources are
    the pinned ones, every check passed, and a rebuild from the sources gives byte-identical outputs."""
    data_dir = Path(data_dir or proc.DATA_DIR)
    od = out_dir(data_dir)
    if run_id:
        d = runs.run_dir(od, run_id)
        m = json.loads((d / runs.MANIFEST).read_text())
    else:
        cur = runs.current(od)
        if cur is None:
            raise SystemExit(f"no protocol run selected in {od}")
        d, m = cur
    runs.check(d, m)
    res = make(data_dir, sources)
    rebuilt = {n: hashlib.sha256(parquet_bytes(res["tables"][n], s)).hexdigest() for n, s in OUTPUTS.items()}
    pins = sources or cfg.SOURCES
    return {"run_id": m["run_id"],
            "outputs_match_manifest": True,
            "sources_pinned": {k: m["sources"].get(k, {}).get("run_id") == v["run_id"] and
                               m["sources"].get(k, {}).get("manifest_sha256") == v["manifest_sha256"]
                               for k, v in pins.items()},
            "checks_passed": all(m["checks"].values()),
            "rebuild_identical": {n: rebuilt[n] == m["outputs"][n]["sha256"] for n in OUTPUTS},
            "fingerprint_current": m["input_fingerprint"] == fingerprint(sources)}
