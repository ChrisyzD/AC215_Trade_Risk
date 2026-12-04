"""event-clustering: cluster one partition with one method, and score a run against a published reference.

    event-clustering cluster  --method bge --partition validation --config c.json --vectors v.npz --out DIR
    event-clustering evaluate --run DIR --partition validation --reference <home>
    event-clustering gate     --reference <home>          what the training labels offer (train only)
"""

import argparse
import hashlib
import json
import os
import time
from pathlib import Path
from statistics import median

import pandas as pd

from trade_risk_event_clustering import encoder, mention, prompts_batch, prompts_v2, represent
from trade_risk_event_clustering_model import io
from trade_risk_event_clustering.contracts import METHODS
from trade_risk_event_clustering.judge import vertex, vertex_openapi

from trade_risk_event_clustering import inference
from trade_risk_event_clustering.inference import (NO_VECTORS, NO_JUDGE, BATCH_METHODS, DEFAULTS, run_method, check_checkpoint)

def make_judge(a, cfg=None):
    return inference.make_judge(a, cfg, vertex_factory=vertex, openapi_factory=vertex_openapi)


def cmd_cluster(a) -> dict:
    from trade_risk_event_clustering_model import track

    root = Path(a.data) / "events" / "identity_v2"
    M, lk = io.mentions(root, a.partition)
    if a.limit:                                  # bounded smoke run: the first LIMIT mentions in stream order, never scored
        keep = {m["mention_id"] for m in sorted(M, key=lambda m: (m["crawl_time"], m["article_id"], m["mention_index"]))[:a.limit]}
        M = [m for m in M if m["mention_id"] in keep]
        lk = {k: v for k, v in lk.items() if k != "eligible_articles"} | {
            "mention_ids_sha256": hashlib.sha256("\n".join(sorted(keep)).encode()).hexdigest(), "smoke_limit": a.limit}
    N = mention.validate(M)                      # the interface the new methods read; extraction internals stay in `extra`
    cfg = {**DEFAULTS.get(a.method, {}), **json.loads(Path(a.config).read_text())}
    if a.workers and a.method in DEFAULTS:       # parallel requests: wall-clock only, answers and statistics do not depend on it
        cfg["workers"] = a.workers
    needs_vectors = a.method not in NO_VECTORS
    if needs_vectors and not (a.vectors or a.vector_cache):
        raise SystemExit("--vectors or --vector-cache is required for embedding and Hybrid methods")
    vector_path = Path(a.vectors) if a.vectors else None
    vector_hash = io.sha256(vector_path) if vector_path else None
    vector_meta, embedding_info = {}, {"cache_hit": None, "seconds": 0.0}
    if vector_path and vector_path.with_suffix(".json").is_file():
        vector_meta = json.loads(vector_path.with_suffix(".json").read_text())
        if "vectors_sha256" in vector_meta:
            if (vector_meta["vectors_sha256"] != vector_hash or vector_meta.get("partition") != a.partition
                    or any(vector_meta.get(k) != value for k, value in lk.items() if k != "eligible_articles")):
                raise SystemExit("the vector bundle does not match the frozen inputs")
            if "variant" in cfg and cfg["variant"] != vector_meta["variant"]:
                raise SystemExit("the vector text variant does not match the method config")
    X = io.vectors(vector_path, [m["mention_id"] for m in M]) if vector_path else None
    if X is None and needs_vectors:              # encoder or checkpoint given as configuration; vectors cached by content
        variant = cfg.get("variant", "desc")
        if a.checkpoint:
            check_checkpoint(a.checkpoint, variant)
        identity = encoder.fingerprint(a.checkpoint)
        X = represent.vectors(None, N, variant, identity, Path(a.vector_cache), load=lambda: encoder.load(a.checkpoint),
                              info=embedding_info)
        vector_meta = {"encoder": identity, "variant": variant}
    judge, ledger = None, Path(a.ledger) if a.ledger else None
    if a.method not in NO_JUDGE:
        budget_before = io.ledger_spent(ledger) if ledger else 0.0
        a.budget_cap, a.budget = a.budget, (a.budget - budget_before if ledger else a.budget)
        judge = make_judge(a, cfg)
    t = time.time()
    try:
        p, st = run_method(a.method, N if a.method in BATCH_METHODS else M, cfg, X, judge)
    except BaseException as e:                   # noqa: BLE001  whatever the failure, what it already spent stays on the ledger
        if ledger and judge:
            io.ledger_book(ledger, {"step": a.experiment_id or a.method, "method": a.method, "status": "failed",
                                    "usd": judge.stats["usd"], "calls": judge.stats["calls"], "error": f"{type(e).__name__}: {e}"[:300]})
        raise
    tables = st.pop("tables", {})
    if set(p) != {m["mention_id"] for m in M}:
        raise SystemExit("the method did not assign every mention")
    js = dict(judge.stats) if judge else {}
    if judge:
        js |= {"logical_judgments": len(judge.used), "standalone_usd": sum(judge.used.values())}
    latencies = sorted(js.pop("latency_ms", []))
    if latencies:
        js |= {"latency_p50_ms": median(latencies), "latency_p95_ms": latencies[(95 * len(latencies) - 1) // 100],
               "llm_seconds_total": round(sum(latencies) / 1000, 3)}
    articles = len({m["article_id"] for m in M})
    eligible = lk.get("eligible_articles", articles)
    seconds = time.time() - t
    js["usd_per_1000_articles"] = js.get("usd", 0) * 1000 / eligible if eligible else 0.0
    D = pd.DataFrame([{"mention_id": m["mention_id"], "cluster_id": p[m["mention_id"]], "article_id": m["article_id"],
                       "gkg_record_id": m["gkg_record_id"], "day": m["day"]} for m in M])
    D["event_key"] = D["cluster_id"]
    sizes = D["cluster_id"].value_counts()
    tracked = BATCH_METHODS
    unresolved = {"pairs": st.get("unresolved_pairs"), "mentions": (st.get("stage1") or {}).get("unresolved_mentions"),
                  "clusters": (st.get("stage2") or {}).get("unresolved_clusters")}
    man = {"method": a.method, "partition": a.partition, "config": cfg, "seed": a.seed, **lk, "stats": st, "judge": js,
           "experiment_id": a.experiment_id, "git": io.git_state(),
           "endpoint": {"base_url": os.environ.get("VERTEX_BASE_URL") or "sdk default", "location": os.environ.get("VERTEX_LOCATION") or "global"}, "n_mentions": len(M),
           "vectors_sha256": vector_hash, "checkpoint": vector_meta.get("encoder"), "seconds": round(seconds, 3),
           "embedding": embedding_info, "total_seconds": round(seconds + embedding_info["seconds"], 3),
           "representation_version": represent.SPEC_VERSION if needs_vectors else None,
           "assignment_coverage": len(set(p) & {m["mention_id"] for m in M}) / len(M), "singleton_clusters": int((sizes == 1).sum()),
           "unresolved": {k: v for k, v in unresolved.items() if v is not None},
           "reconciliation_complete": st.get("reconciliation_complete"),
           "cost_method": ("recorded = input/output tokens x Judge.PRICE (list price, not verified against billing); "
                           "standalone = the same over every distinct request, cached or new") if judge else None,
           "budget": {"aggregate_cap_usd": a.budget_cap, "ledger": str(ledger) if ledger else None, "spent_before_usd": budget_before,
                      "run_limit_usd": a.budget} if judge else None,
           "mentions_per_second": len(M) / max(seconds, 1e-9), "articles": articles,
           "judge_model": judge.m if judge else None, "source_sha256": io.source_sha256(),
           "clusters": int(D["cluster_id"].nunique()), "prompt_version": (prompts_batch.VERSION if a.method in tracked
                                                                           else prompts_v2.VERSION) if judge else None}
    d = io.publish(Path(a.out), {"assignments.parquet": D, **tables}, man)
    if ledger and judge:
        io.ledger_book(ledger, {"step": a.experiment_id or a.method, "method": a.method, "status": "completed", "run_id": d.name,
                                "usd": js["usd"], "calls": js["calls"], "cached": js["cached"]})
    stored = json.loads((d / "manifest.json").read_text())
    with track.record(a.method, "cluster", stored, a.experiment_id or "benchmark-v2") as run:
        if run:
            run.log(track.flat({k: man[k] for k in ("stats", "judge", "seconds", "total_seconds", "embedding", "mentions_per_second",
                                                    "articles", "clusters", "singleton_clusters", "assignment_coverage")}))
            track.artifact(run, f"assignments-{d.name}", "predictions", d, "assignments.parquet", "manifest.json")
    return {"run": str(d), **man}


def cmd_evaluate(a) -> dict:
    from trade_risk_event_clustering_model import evaluate, track

    run, m = io.current(Path(a.run))
    M, lk = io.mentions(Path(a.data) / "events" / "identity_v2", a.partition)
    if (m["partition"] != a.partition or m["mention_ids_sha256"] != lk["mention_ids_sha256"]
            or any(m.get(k, value) != value for k, value in lk.items())):
        raise SystemExit("the run was made on another population")
    ref, rl = io.reference(Path(a.reference), a.partition, a.unseal_test)
    if rl["reference_mentions_run"] not in (None, lk["mentions_run"]) or any(r["partition"] != a.partition for r in ref):
        raise SystemExit("the reference was made on another population")
    P = pd.read_parquet(run / "assignments.parquet")
    r = evaluate.evaluate(list(zip(P["mention_id"], P["cluster_id"])), ref, [x["mention_id"] for x in M], m["method"],
                          diagnostics=True)
    r |= {"run_id": m["run_id"], "partition": a.partition, "seed": m.get("seed", 215),
          "mention_ids_sha256": lk["mention_ids_sha256"], "scorer_sha256": io.sha256(Path(evaluate.__file__)), **rl}
    folder = Path(a.run)
    report = f"eval.{m['run_id']}.{a.partition}.json"
    (folder / report).write_text(json.dumps(r, indent=1))
    with track.record(m["method"], "evaluate", m | rl, "benchmark-v2") as run:
        if run:
            run.log({k.removeprefix("primary/"): v for k, v in track.flat(r).items()})
            track.artifact(run, f"evaluation-{m['run_id']}", "metrics", folder, report)
    return r


def cmd_gate(a) -> dict:
    from trade_risk_event_clustering_model import pipeline, training_data

    root, reference = Path(a.data) / "events" / "identity_v2", Path(a.reference)
    M, ref, inputs = pipeline.labeled_split(root, reference, "train")
    return training_data.report(ref, io.pairs(reference, "train"), {m["mention_id"]: m["article_id"] for m in M}) | inputs


def cmd_embed(a) -> dict:
    M, inputs = io.mentions(Path(a.data) / "events" / "identity_v2", a.partition)
    out = Path(a.out)
    if out.suffix != ".npz" or out.exists() or out.with_suffix(".json").exists():
        raise SystemExit("--out must be a new .npz file with no existing sidecar")
    if a.checkpoint:
        check_checkpoint(a.checkpoint, a.variant)
    model = encoder.load(a.checkpoint)
    info = {**inputs, "partition": a.partition, "variant": a.variant, "encoder": encoder.fingerprint(a.checkpoint)}
    encoder.save_vectors(out, M, encoder.embed(model, M, a.variant), info)
    return {"path": str(out), "rows": len(M), **info}


def cmd_pipeline(a) -> dict:
    from trade_risk_event_clustering_model import pipeline

    root, reference, out = Path(a.data) / "events" / "identity_v2", Path(a.reference), Path(a.out)
    if a.cmd == "tune":
        return pipeline.tune(root, reference, out)
    return pipeline.train(root, reference, out, a.epochs, a.allow_low_data)


def cmd_export_app(a) -> dict:
    from trade_risk_event_clustering_model import app_export

    return app_export.export(Path(a.data) / "events" / "identity_v2", Path(a.run), Path(a.out))


def cmd_compare(a) -> list[dict]:
    from trade_risk_event_clustering_model import evaluate

    return evaluate.comparison_table([json.loads(Path(file).read_text()) for file in a.reports])


def main(argv=None) -> None:
    from trade_risk_event_clustering_model import finetune, track

    ap = argparse.ArgumentParser(prog="event-clustering-model")
    ap.add_argument("--data", default=str(io.DATA_DIR))
    sub = ap.add_subparsers(dest="cmd", required=True)
    export = sub.add_parser("export-model", help="export a completed checkpoint and versioned serving configuration")
    export.add_argument("--checkpoint", type=Path, required=True)
    export.add_argument("--out", type=Path, required=True)
    export.add_argument("--model-version", required=True)
    export.add_argument("--method", choices=("bge-finetuned", "hybrid-finetuned"), default="bge-finetuned")
    p = sub.add_parser("cluster")
    p.add_argument("--method", choices=METHODS, required=True)
    p.add_argument("--config", required=True)
    p.add_argument("--vectors")
    p.add_argument("--checkpoint", help="fine-tuned encoder folder; omit for the pretrained BGE (with --vector-cache)")
    p.add_argument("--vector-cache", help="folder of content-keyed vectors, used when --vectors is not given")
    p.add_argument("--out", required=True)
    p.add_argument("--live", action="store_true")
    p.add_argument("--judge-provider", choices=("gemini", "deepseek"), default="gemini",
                   help="LLM behind the LLM methods; deepseek = Vertex Model Garden deepseek-v4.1-flash (its own cache keys and price)")
    p.add_argument("--budget", type=float, default=0.0)
    p.add_argument("--cache", default="cache")
    p.add_argument("--seed", type=int, default=215)
    p.add_argument("--workers", type=int, help="parallel LLM requests of the batch methods (default: the config, else 1)")
    p.add_argument("--limit", type=int, help="smoke test: only the first LIMIT mentions in stream order (never scored)")
    p.add_argument("--ledger", help="shared spend ledger; --budget then caps the SUM of every run that uses it")
    p.add_argument("--experiment-id", help="recorded in the manifest and used as the W&B group")
    e = sub.add_parser("evaluate")
    e.add_argument("--run", required=True)
    e.add_argument("--unseal-test", action="store_true")
    g = sub.add_parser("gate")
    b = sub.add_parser("embed")
    b.add_argument("--variant", choices=encoder.VARIANTS, default="desc")
    b.add_argument("--checkpoint")
    t = sub.add_parser("tune")
    f = sub.add_parser("train")
    f.add_argument("--epochs", type=int, choices=range(1, finetune.PARAMS["epochs"] + 1), default=finetune.PARAMS["epochs"])
    f.add_argument("--allow-low-data", action="store_true")
    x = sub.add_parser("export-app")
    x.add_argument("--run", required=True)
    x.add_argument("--out", required=True)
    c = sub.add_parser("compare")
    c.add_argument("reports", nargs="*")
    sub.add_parser("check-hosted")
    for x in (p, e, b):
        x.add_argument("--partition", choices=io.PARTITIONS, required=True)
    for x in (b, t, f):
        x.add_argument("--out", required=True)
    for x in (e, g, t, f):
        x.add_argument("--reference", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "export-model":
        from trade_risk_event_clustering_model import artifacts
        print(json.dumps(artifacts.export(a.checkpoint, a.out, a.model_version, a.method), indent=2))
        return
    commands = {"cluster": cmd_cluster, "evaluate": cmd_evaluate, "gate": cmd_gate, "embed": cmd_embed,
                "tune": cmd_pipeline, "train": cmd_pipeline, "export-app": cmd_export_app,
                "check-hosted": lambda _: track.check_hosted(), "compare": cmd_compare}
    print(json.dumps(commands[a.cmd](a), indent=1, default=str))


if __name__ == "__main__":
    main()
