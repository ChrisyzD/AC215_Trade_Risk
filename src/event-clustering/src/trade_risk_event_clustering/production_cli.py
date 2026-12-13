"""Production batch CLI. Inference uses the shared dispatcher; research modules are never imported.

    python -m trade_risk_event_clustering.production_cli --data /data job --day 20261012 --config CONFIG

The isolated CPU runtime maps `event-clustering` to this module. The existing research CLI stays compatible.
"""

import argparse
import hashlib
import json
import os
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from trade_risk_event_clustering import encoder, io, mention, production, registry, represent, snapshot  # noqa: F401  (tests patch encoder.load here)
from trade_risk_event_clustering.inference import make_judge, run_method


def run_job(data: Path, day: str | None = None, config: Path | None = None, out: Path | None = None, *,
            as_of=None, start=None, end=None, window_days=None, allow_missing=False,
            method="bge-pretrained", scope="policy", checkpoint=None, model_version=None, vector_cache=None, cache=None, seed=None,
            live=False, budget=0.0, accept_partial=False, dry_run=False, allow_regression=False) -> dict:
    started = time.monotonic()
    attempt = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}-{secrets.token_hex(3)}"
    judge = None
    output_root = Path(out) if out else Path(os.environ.get("CLUSTERING_OUTPUT_DIR", str(Path(data) / "events/clusters")))
    out = output_root
    try:
        spec = registry.method(method)
        method = spec.name
        if scope not in ("policy", "disruption"):
            raise ValueError("unknown event scope")
        # One independent immutable run stream/CURRENT per public method. The run records its model version.
        out = output_root / scope / method
        if live and (not spec.llm or budget <= 0):
            raise ValueError("--live requires an LLM method and a positive --budget")
        resolved = registry.resolve(method, config, checkpoint=checkpoint, model_version=model_version, seed=seed)
        cfg = registry.algorithm_config(resolved)
        seed = resolved["llm"]["seed"] if resolved["llm"] else (215 if seed is None else seed)
        window = production.window(day=day, as_of=as_of, start=start, end=end, window_days=window_days)
        M, inputs, loading = production.load_window(Path(data), window["days"], scope,
                                                   allow_missing=allow_missing, accept_partial=accept_partial)
        plan = {"method": method, "algorithm": spec.algorithm, "model_version": resolved["model_version"],
                "scope": scope, "window": window, "inputs": inputs, "n_mentions": len(M),
                "allow_missing": allow_missing, "accept_partial": accept_partial, "config": resolved,
                "algorithm_config": cfg, "loading": loading,
                "complete_window": all(i["status"] in ("ok", "empty") for i in inputs)}
        if dry_run:
            return {"dry_run": True, **plan}
        load_seconds = time.monotonic() - started
        X, model_id, emb = None, None, {"cache_hit": None, "seconds": 0.0}
        embedding_start = time.monotonic()
        if M and spec.encoder:
            variant = resolved["encoder"].get("variant", "desc")
            model_id = resolved["encoder"]["fingerprint"]
            X = represent.vectors(None, M, variant, model_id, Path(vector_cache) if vector_cache else None,
                                  load=lambda: registry.load_encoder(resolved), info=emb)
        model_and_embedding = time.monotonic() - embedding_start
        if M and spec.llm:
            if cache is None:
                raise ValueError("LLM methods require an explicit --cache (offline cache miss fails)")
            judge = make_judge(SimpleNamespace(live=live, cache=str(cache), budget=budget, seed=seed,
                                              judge_provider=resolved["llm"]["provider"]), cfg,
                               model_override=registry.judge_model(resolved))
        clustering_start = time.monotonic()
        predicted, stats = run_method(spec.algorithm, mention.validate(M), cfg, X, judge) if M else ({}, {})
        clustering_seconds = time.monotonic() - clustering_start
        extra_tables = stats.pop("tables", {})
        files = snapshot.tables(M, predicted, inputs)
        if set(extra_tables) & set(files):
            raise ValueError("method attempted to replace standard snapshot tables")
        files |= extra_tables
        C = files["clusters.parquet"]
        js = dict(judge.stats) if judge else {"calls": 0, "cached": 0, "usd": 0.0, "input_tokens": 0, "output_tokens": 0}
        js["applicable"] = spec.llm
        js["standalone_usd"] = sum(judge.used.values()) if judge else 0.0
        eligible = sum(i["eligible_articles"] for i in inputs)
        config_path = Path(config) if config else registry.CONFIGS / f"{method}.json"
        man = {**plan, "attempt_id": attempt, "config_sha256": snapshot.fingerprint(resolved),
               "config_file_sha256": io.sha256(config_path), "checkpoint": model_id, "device": "cpu", "seed": seed,
               "representation_version": represent.SPEC_VERSION if spec.encoder else None,
               "cluster_id_scope": "snapshot (member hash); cross-snapshot identity is not guaranteed",
               "mention_ids_sha256": hashlib.sha256("\n".join(sorted(m["mention_id"] for m in M)).encode()).hexdigest(),
               "articles": len({m["article_id"] for m in M}), "eligible_articles": eligible,
               "eligible_articles_denominator": "sum of daily eligible extraction articles (article-days)",
               "clusters": len(C), "singleton_clusters": int(C.n_mentions.eq(1).sum()),
               "largest_cluster": int(C.n_mentions.max()) if len(C) else 0,
               "assignment_coverage": 1.0, "stats": stats, "judge": js, "embedding": emb,
               "runtime": {"load_seconds": load_seconds, "model_and_embedding_seconds": model_and_embedding,
                           "clustering_seconds": clustering_seconds, "pre_publication_seconds": time.monotonic() - started},
               "cost": {"new_api_usd": js["usd"], "standalone_api_usd": js["standalone_usd"],
                        "new_api_usd_per_1000_eligible_articles": js["usd"] * 1000 / eligible if eligible else 0.0,
                        "basis": "judge token usage x configured list price; not cloud billing; extraction cost excluded",
                        "compute": {"usd": None, "status": "unavailable", "reason": "local execution without a measured rate"}},
               "source_sha256": io.source_sha256(), "git": io.git_state()}
        run = snapshot.publish(Path(out), files, man, started=started, allow_regression=allow_regression)
        return {"run": str(run), "manifest_sha256": io.sha256(run / "manifest.json"),
                **json.loads((run / "manifest.json").read_text())}
    except (Exception, SystemExit) as exc:
        if not dry_run:
            attempts = Path(out) / "attempts"
            attempts.mkdir(parents=True, exist_ok=True)
            (attempts / f"{attempt}.json").write_text(json.dumps({"attempt_id": attempt, "status": "failed", "day": day,
                "as_of": as_of, "start": start, "end": end,
                "method": method, "error": f"{type(exc).__name__}: {exc}", "seconds": time.monotonic() - started,
                "judge": dict(judge.stats) if judge else None}, indent=2))
        raise


def main(argv=None):
    p = argparse.ArgumentParser(prog="event-clustering", description=__doc__)
    p.add_argument("--data", type=Path, default=io.DATA_DIR)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("methods", help="list configured methods and unavailable checkpoints without inference")
    j = sub.add_parser("job", help="daily production inference, independent of research datasets")
    dates = j.add_mutually_exclusive_group(required=True)
    dates.add_argument("--day", help="single-day integration / inference")
    dates.add_argument("--as-of", help="last UTC day of rolling window (default seven days)")
    dates.add_argument("--start", help="first UTC day of explicit range; requires --end")
    j.add_argument("--end")
    j.add_argument("--window-days", type=int)
    j.add_argument("--allow-missing", action="store_true")
    j.add_argument("--scope", choices=("policy", "disruption"), default="policy")
    j.add_argument("--method", choices=tuple(registry.METHODS) + tuple(registry.ALIASES), default="bge-pretrained")
    j.add_argument("--config", type=Path, help="uniform method config; omitted uses the bundled profile")
    j.add_argument("--out", type=Path, help="output root; scope/method subdirectories isolate CURRENT pointers")
    j.add_argument("--checkpoint", type=Path)
    j.add_argument("--model-version")
    j.add_argument("--vector-cache", type=Path)
    j.add_argument("--cache", type=Path)
    j.add_argument("--seed", type=int)
    j.add_argument("--live", action="store_true")
    j.add_argument("--budget", type=float, default=0.0)
    j.add_argument("--accept-partial", action="store_true")
    j.add_argument("--dry-run", action="store_true")
    j.add_argument("--allow-regression", action="store_true",
                   help="select the run even if it is older or has more missing days than the selected one")
    g = sub.add_parser("publish", help="validate the selected snapshots and publish them as <grouping-dir>/CURRENT.json")
    g.add_argument("--grouping-dir", type=Path, required=True)
    g.add_argument("--as-of", required=True, help="last UTC day of the window the snapshots must end on")
    g.add_argument("--scope", action="append", default=[], choices=("policy", "disruption"), help="refreshed scope; repeat")
    g.add_argument("--carry-scope", action="append", default=[], choices=("policy", "disruption"),
                   help="scope copied from the current revision (its clustering failed this time)")
    g.add_argument("--method", default="bge-pretrained")
    g.add_argument("--covers-through-batch")
    g.add_argument("--l3-run", action="append", default=[], metavar="DAY=RUN_ID", help="layer-3 run consumed, per day")
    g.add_argument("--pipeline-start", help="first UTC day the pipeline runs; days before it may be missing")
    g.add_argument("--partial-days", help="comma-separated days allowed to be partial (default: as-of and the day before)")
    g.add_argument("--allow-empty", action="store_true")
    g.add_argument("--allow-regression", action="store_true")
    g.add_argument("--export", action="append", default=[], metavar="NAME=FILE",
                   help="a file built elsewhere to include in the revision, hashed by its manifest")
    g.add_argument("--export-rows", action="append", default=[], metavar="NAME=N", help="row count of an --export")
    g.add_argument("--keep", type=int, default=8, help="revisions to keep")
    r = sub.add_parser("rollback", help="point CURRENT.json at an earlier revision")
    r.add_argument("--grouping-dir", type=Path, required=True)
    r.add_argument("--revision")
    a = vars(p.parse_args(argv))
    command = a.pop("command")
    if command in ("publish", "rollback"):
        from trade_risk_event_clustering import grouping
        try:
            if command == "rollback":
                print(json.dumps(grouping.rollback(a["grouping_dir"], a["revision"]), indent=2))
                return
            runs = dict(x.split("=", 1) for x in a["l3_run"])
            print(json.dumps(grouping.publish(
                a["data"], a["grouping_dir"],
                Path(os.environ.get("CLUSTERING_OUTPUT_DIR", str(Path(a["data"]) / "events/clusters"))),
                as_of=a["as_of"], scopes=a["scope"], carry=a["carry_scope"], method=a["method"],
                covers_through_batch=a["covers_through_batch"], l3_runs=runs, pipeline_start=a["pipeline_start"],
                partial_days=set(a["partial_days"].split(",")) if a["partial_days"] else None,
                allow_empty=a["allow_empty"], allow_regression=a["allow_regression"], keep=a["keep"],
                exports={k: {"path": Path(v), "rows": int(dict(x.split("=", 1) for x in a["export_rows"]).get(k, -1)) if
                             a["export_rows"] and k in dict(x.split("=", 1) for x in a["export_rows"]) else None}
                         for k, v in (x.split("=", 1) for x in a["export"])}), indent=2))
        except grouping.Refused as e:
            raise SystemExit(f"refused: {e}") from e
        return
    if command == "methods":
        print(json.dumps(registry.catalog(), indent=2))
        return
    print(json.dumps(run_job(**a), indent=2, default=str))


if __name__ == "__main__":
    main()
