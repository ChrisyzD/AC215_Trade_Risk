"""Pretrained-embedding event clustering baseline (Development): event mentions -> BGE-small vectors -> candidate
retrieval over earlier mentions -> similarity clustering. No model call, no fine-tuning, no network.

The mentions are exactly the Full-LLM baseline's input (`full_llm.load_inputs`: the pinned Development extraction run,
the protocol's development partition, checked text hashes), so the two methods are compared on the same mentions.

Steps:
1. `inputs`: writes the mention texts, one row per mention and text variant, to
   events/clustering/bge_small/inputs/<fingerprint>/ (mentions.parquet + inputs.json). The variants are fixed before
   any score: `desc` (the extracted description), `desc_title` (description + article title), `desc_evidence`
   (description + the first supporting chunk, capped).
2. Embedding, in the rag-baseline image (its local BAAI/bge-small-en-v1.5 snapshot, offline):
   experiments/event_cluster/bge_embed.py writes embeddings.npy + embeddings.json next to the inputs. Mentions are
   documents on both sides (symmetric similarity: no query instruction prefix).
3. `sweep` (offline scoring on the Development silver reference, event_eval) and `run` (publish one configuration as
   an immutable run with STUDENT_ASSIGNMENTS).

Clustering (online, in stream order: crawl time, article id, mention index): each mention retrieves its top-K most
similar earlier mentions; it joins the cluster of the best candidate whose cosine is >= threshold (`best` link) or
whose cluster's mean cosine over its retrieved members is >= threshold (`mean` link), else it starts a new cluster.
With `same_article` on, a mention never joins a cluster holding a mention of its own article (guidelines M4, as in
the Full-LLM validation).
"""

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from trade_risk_processor import config as proc
from trade_risk_processor import runs
from trade_risk_processor.event_cluster import full_llm
from trade_risk_processor.event_data import schema
from trade_risk_processor.event_protocol import contracts

METHOD = "encoder_only"                 # contracts.STUDENT_METHODS
DETAIL = "bge_small_retrieval_v1"         # pretrained BGE-small, no fine-tuning, no LLM
OUT_REL = "events/clustering/bge_small"
VARIANTS = ("desc", "desc_title", "desc_evidence")
EVIDENCE_CHARS = 600
MODEL = {"name": "BAAI/bge-small-en-v1.5", "image": "trade-risk/rag-baseline:local"}
GRID = {"threshold": [round(0.60 + 0.025 * i, 3) for i in range(15)], "link": ["best", "mean"], "k": [10],
        "same_article": [True]}


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def mention_table(data_dir: Path) -> tuple[pd.DataFrame, dict]:
    inp = full_llm.load_inputs(data_dir)
    rows = []
    for a in inp["articles"]:
        ev = dict(a["evidence"])
        for m in a["mentions"]:
            first = ev.get(m["chunk_ids"][0], "") if m["chunk_ids"] else ""
            texts = {"desc": m["description"], "desc_title": f"{m['description']} | {a['title']}",
                     "desc_evidence": f"{m['description']} | {first[:EVIDENCE_CHARS]}"}
            rows.append({"mention_id": m["mention_id"], "article_id": m["article_id"],
                         "mention_index": m["mention_index"], "crawl_time": m["crawl_time"],
                         "chunk_ids": list(m["chunk_ids"]),
                         **{f"text_{v}": texts[v] for v in VARIANTS}})
    T = pd.DataFrame(rows)
    return T, inp


def write_inputs(data_dir: Path) -> Path:
    T, inp = mention_table(data_dir)
    fp = runs.fingerprint({"pins": inp["pins"], "texts": T.to_dict("records"), "variants": VARIANTS,
                           "evidence_chars": EVIDENCE_CHARS})
    d = Path(data_dir) / OUT_REL / "inputs" / fp
    if (d / "inputs.json").exists():
        return d
    d.mkdir(parents=True, exist_ok=False)
    T.to_parquet(d / "mentions.parquet", index=False)
    runs.write_json(d / "inputs.json", {"fingerprint": fp, "pins": inp["pins"], "variants": list(VARIANTS),
                                        "evidence_chars": EVIDENCE_CHARS, "rows": len(T),
                                        "mentions_sha256": runs.sha256(d / "mentions.parquet"),
                                        "mention_ids_sha256": inp["mention_ids_sha256"], "created_at": runs.now()})
    return d


def load_embeddings(d: Path) -> tuple[pd.DataFrame, dict, dict]:
    info = json.loads((d / "inputs.json").read_text())
    T = pd.read_parquet(d / "mentions.parquet")
    if runs.sha256(d / "mentions.parquet") != info["mentions_sha256"]:
        raise SystemExit("mentions.parquet changed since the inputs were written")
    emb_info = json.loads((d / "embeddings.json").read_text())
    if emb_info["mentions_sha256"] != info["mentions_sha256"]:
        raise SystemExit("embeddings were made from other inputs")
    E = np.load(d / "embeddings.npz")
    return T, info, {"info": emb_info, **{v: E[v] for v in VARIANTS}}


# ---------------------------------------------------------------- clustering


def stream_order(T: pd.DataFrame) -> list[int]:
    return sorted(range(len(T)), key=lambda i: (T.at[i, "crawl_time"], T.at[i, "article_id"], T.at[i, "mention_index"]))


def cluster(T: pd.DataFrame, X: np.ndarray, threshold: float, link: str = "best", k: int = 10,
            same_article: bool = True) -> dict[str, int]:
    """Online clustering; returns mention_id -> cluster number."""
    S = X @ X.T
    order = stream_order(T)
    lab: dict[int, int] = {}
    members: dict[int, list[int]] = {}
    for pos, i in enumerate(order):
        earlier = order[:pos]
        top = sorted(earlier, key=lambda j: (-S[i, j], j))[:k]
        choice, best = None, -2.0
        if link == "best":
            for j in top:
                c = lab[j]
                if same_article and any(T.at[m, "article_id"] == T.at[i, "article_id"] for m in members[c]):
                    continue
                if S[i, j] >= threshold:
                    choice = c
                    break
        else:
            for c in dict.fromkeys(lab[j] for j in top):
                if same_article and any(T.at[m, "article_id"] == T.at[i, "article_id"] for m in members[c]):
                    continue
                sims = [S[i, j] for j in top if lab[j] == c]
                v = float(np.mean(sims))
                if v >= threshold and v > best:
                    choice, best = c, v
        if choice is None:
            choice = len(members)
            members[choice] = []
        lab[i] = choice
        members[choice].append(i)
    return {T.at[i, "mention_id"]: lab[i] for i in range(len(T))}


def canonical(assign: dict[str, int]) -> dict[str, str]:
    g: dict[int, list[str]] = {}
    for m, c in assign.items():
        g.setdefault(c, []).append(m)
    return {m: full_llm.canonical_id(ms) for ms in g.values() for m in ms}


# ---------------------------------------------------------------- evaluation (Development silver reference)


def evaluate(data_dir: Path, d: Path) -> dict:
    from trade_risk_processor.event_eval import metrics
    from trade_risk_processor.event_eval import score as sc

    T, info, E = load_embeddings(d)
    P = sc.prepare(data_dir)
    twin = P["twin"]
    rel = sc._rel_index(P)
    gold_ex = sc._gold(P, "exclude_uncertain", "full")
    gold_as = sc._gold(P, "uncertain_as_assigned", "full")
    idx = {m: i for i, m in enumerate(T["mention_id"])}
    ct = pd.to_datetime(T["crawl_time"])
    batch = ct.dt.floor("15min")
    out = {"inputs": info["fingerprint"], "embedding": E["info"], "retrieval": {}, "grid": [],
           "status": sc.STATUS_NOTE, "tau": P["tau"]}
    for v in VARIANTS:
        X = E[v]

        def sim(q, c, X=X):
            return float(X[idx[q]] @ X[idx[c]])

        for gname, g in (("exclude_uncertain", gold_ex), ("uncertain_as_assigned", gold_as)):
            items = [p for p in T["mention_id"] if p in twin and twin[p] in g]
            gold = {p: g[twin[p]] for p in items}
            hard = {(a, b): rel.get((twin[a], twin[b])) for a in items for b in items if a != b}
            order = sorted(items, key=lambda p: (ct[idx[p]], T.at[idx[p], "article_id"], p))
            res = {}
            for vis_name, vis in (
                    ("stream_excl_same_batch", lambda q, c: ct[idx[c]] < ct[idx[q]] and batch[idx[c]] != batch[idx[q]]),
                    ("stream_incl_same_batch", lambda q, c: order.index(c) < order.index(q)),
                    ("offline_whole_day", lambda q, c: True)):
                res[vis_name] = metrics.retrieval(order, sim, gold, vis, hard=hard)
            out["retrieval"][f"{v}/{gname}"] = res
        for th in GRID["threshold"]:
            for link in GRID["link"]:
                for k in GRID["k"]:
                    for sa in GRID["same_article"]:
                        a = canonical(cluster(T, X, th, link, k, sa))
                        c = sc.clustering(P, a)
                        al, e2 = c["aligned"], c["end_to_end"]
                        out["grid"].append({
                            "variant": v, "threshold": th, "link": link, "k": k, "same_article": sa,
                            "clusters": len(set(a.values())),
                            **{f"{kk}/{m}": al[kk][m]["f1"] for kk in ("full/exclude_uncertain",
                                                                         "full/uncertain_as_assigned")
                               for m in ("pairwise", "bcubed")},
                            "full/exclude_uncertain/pair_p": al["full/exclude_uncertain"]["pairwise"]["precision"],
                            "full/exclude_uncertain/pair_r": al["full/exclude_uncertain"]["pairwise"]["recall"],
                            "E2/exclude_uncertain": e2["full/exclude_uncertain"]["E2"]["f1"],
                            "impure": al["full/exclude_uncertain"]["diagnostics"]["over_merge"]["impure_pred_clusters"],
                            "split_events": al["full/exclude_uncertain"]["diagnostics"]["over_split"][
                                "gold_events_split"]})
    # the Locked gate applies through score.prepare (event_eval.data)
    return out


def select(grid: list[dict]) -> dict:
    """Pre-declared rule (in-sample on Development): best aligned B3 F1 (exclude_uncertain), ties by pairwise F1, then
    the higher threshold (fewer merges), then variant/link order."""
    return sorted(grid, key=lambda r: (-r["full/exclude_uncertain/bcubed"], -r["full/exclude_uncertain/pairwise"],
                                       -r["threshold"], VARIANTS.index(r["variant"]), r["link"]))[0]


# ---------------------------------------------------------------- publish one configuration


def publish(data_dir: Path, d: Path, variant: str, threshold: float, link: str, k: int, same_article: bool,
            selection: str) -> Path:
    T, info, E = load_embeddings(d)
    out = Path(data_dir) / OUT_REL
    settings = {"variant": variant, "threshold": threshold, "link": link, "k": k, "same_article": same_article,
                "model": MODEL["name"], "model_snapshot": E["info"].get("snapshot"),
                "inputs_fingerprint": info["fingerprint"], "embeddings_sha256": E["info"]["embeddings_sha256"]}
    fp = runs.fingerprint(settings)
    for rid in runs.history(out) if out.exists() else []:     # the same configuration is never published twice
        d0 = runs.run_dir(out, rid)
        m0 = d0 / runs.MANIFEST
        if m0.exists() and json.loads(m0.read_text()).get("config_fingerprint") == fp:
            return d0
    t0 = time.perf_counter()
    assign = canonical(cluster(T, E[variant], threshold, link, k, same_article))
    cluster_seconds = round(time.perf_counter() - t0, 4)
    run_id = runs.new_run_id()
    tmp = runs.begin(out, run_id)
    now = pd.Timestamp.now(tz="UTC")
    rows = [{"run_id": run_id, "extraction_run_id": info["pins"]["extraction"]["run_id"],
             "model_mention_id": m, "article_id": T.at[i, "article_id"], "canonical_event_id": assign[m],
             "supporting_chunk_ids": list(T.at[i, "chunk_ids"]), "method": METHOD, "decision_source": "encoder",
             "model_name": MODEL["name"], "model_version": E["info"].get("snapshot") or "unknown",
             "prompt_version": None,
             "config_fingerprint": fp, "confidence": None,
             "decided_at_stream_time": pd.Timestamp(T.at[i, "crawl_time"]), "created_at": now}
            for i, m in enumerate(T["mention_id"])]
    tab = schema.table(pd.DataFrame(rows), contracts.STUDENT_ASSIGNMENTS)
    pq.write_table(tab, tmp / "student_assignments.parquet")
    manifest = {"dataset": "embedding_clustering", "method": METHOD, "method_detail": DETAIL, "run_id": run_id,
                "created_at": runs.now(),
                "code_version": proc.CODE_VERSION, "pins": {**info["pins"], "inputs_fingerprint": info["fingerprint"]},
                "settings": settings, "config_fingerprint": fp, "selection": selection, "live": False,
                "cost": {"llm_usd": 0.0, "llm_calls": 0, "note": "local CPU inference; no paid call"},
                "latency": {"cluster_seconds": cluster_seconds,
                            "embedding": "see embeddings.json / the timing benchmark (not part of this run)"},
                "stats": {"mentions": len(T), "clusters": len(set(assign.values()))},
                "outputs": {"student_assignments.parquet": {
                    "rows": len(rows), "sha256": runs.sha256(tmp / "student_assignments.parquet")}}}
    return runs.publish(out, tmp, manifest)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="embed_baseline")
    ap.add_argument("cmd", choices=["inputs", "sweep", "run"])
    ap.add_argument("--data-dir", default=str(proc.DATA_DIR))
    ap.add_argument("--inputs", help="inputs folder (from `inputs`)")
    ap.add_argument("--out", help="sweep report (must not exist)")
    ap.add_argument("--variant", choices=VARIANTS)
    ap.add_argument("--threshold", type=float)
    ap.add_argument("--link", choices=["best", "mean"], default="best")
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--selection", default="manual")
    a = ap.parse_args(argv)
    dd = Path(a.data_dir)
    if a.cmd == "inputs":
        print(write_inputs(dd))
        return
    d = Path(a.inputs)
    if a.cmd == "sweep":
        if a.out and Path(a.out).exists():
            sys.exit(f"refused: {a.out} exists")
        rep = evaluate(dd, d)
        rep["selected"] = select(rep["grid"])
        if a.out:
            Path(a.out).write_text(json.dumps(rep, indent=1, default=str))
        print(json.dumps({"selected": rep["selected"],
                          "retrieval": {k: v["stream_excl_same_batch"] for k, v in rep["retrieval"].items()}},
                         indent=1, default=str))
    else:
        print(publish(dd, d, a.variant, a.threshold, a.link, a.k, True, a.selection))


if __name__ == "__main__":
    main()
