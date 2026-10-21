"""Entry point: uv run baseline <command>."""

import argparse
import logging
import sys
import time
from datetime import date

from trade_risk_baseline import config, corpus, embed, generate, pit, report, retrieve, trace

log = logging.getLogger(__name__)


def cmd_doctor(args) -> int:
    """Report the environment before anything slow or billable runs."""
    print(f"collector data dir : {config.COLLECTOR_DATA_DIR}")
    print(f"  clean GKG files  : {len(list(config.CLEAN_GKG_DIR.glob('*.parquet'))) if config.CLEAN_GKG_DIR.exists() else 'MISSING'}")
    print(f"baseline data dir  : {config.BASELINE_DIR}")
    print(f"embedding model    : {config.EMBED_MODEL} (revision {config.EMBED_REVISION})")
    device = embed.resolve_device()
    print(f"embedding device   : {config.EMBED_DEVICE} -> {device}")
    try:
        import torch
        print(f"  torch            : {torch.__version__}, cuda={torch.cuda.is_available()}")
        if torch.cuda.is_available():
            print(f"  arch list        : {torch.cuda.get_arch_list()}")
            print(f"  gpu              : {torch.cuda.get_device_name(0)}")
    except ImportError:
        print("  torch            : not installed")
    print(f"configured dim     : {config.EMBED_DIM}")
    print(f"generation model   : {config.GEN_MODEL} (temperature {config.TEMPERATURE})")
    print(f"GEMINI_API_KEY     : {'set' if config.GEMINI_API_KEY else 'MISSING'}")
    print(f"full-text fetching : {'on' if config.FULLTEXT_ENABLED else 'off'}")
    print(f"standing queries   : {len(config.STANDING_QUERIES)}")
    return 0


def cmd_build_corpus(args) -> int:
    df = corpus.build()
    path = corpus.save(df)
    print(f"{len(df)} candidates -> {path}")
    if not df.empty:
        span = f"{df['crawl_time'].min()} .. {df['crawl_time'].max()}"
        print(f"visible range      : {span}")
        print(f"future-dated rows  : {int(df['future_dated'].sum())}")
        print(f"mean card chars    : {int(df['card'].str.len().mean())}")
    return 0


def cmd_build_index(args) -> int:
    candidates = corpus.load()
    existing = embed.load()
    index = embed.build(candidates, existing)
    path = embed.save(index)
    print(f"{len(index)} vectors -> {path}")

    matrix = embed.as_matrix(index)
    if matrix.size:
        import numpy as np
        norms = np.linalg.norm(matrix, axis=1)
        print(f"dim {matrix.shape[1]}, norm min/max {norms.min():.6f}/{norms.max():.6f}")
        if matrix.shape[1] != config.EMBED_DIM:
            print(f"WARNING: dim {matrix.shape[1]} != configured BASELINE_EMBEDDING_DIMENSION {config.EMBED_DIM}")
    return 0


def cmd_run(args) -> int:
    as_of = pit.parse_as_of(args.as_of).date()
    queries = list(config.STANDING_QUERIES.items())
    if args.queries:
        queries = queries[: args.queries]

    index = retrieve.Index(corpus.load(), embed.load())
    if len(index) == 0:
        print("error: the index is empty - run build-corpus and build-index first",
              file=sys.stderr)
        return 1

    print(f"as-of {as_of} | lookback {args.lookback_days}d | {len(queries)} queries "
          f"x {args.repeats} repeats = {len(queries) * args.repeats} calls | index {len(index)}")

    failures = 0
    for run_index in range(1, args.repeats + 1):
        alerts = []
        for qid, qtext in queries:
            got, record = generate.run_query(
                qid, qtext, as_of,
                lookback_days=args.lookback_days,
                run_index=run_index,
                index=index,
            )
            trace.append(record, as_of)
            if record.get("error"):
                failures += 1
                log.error("run%d %s: %s", run_index, qid, record["error"])
            dropped = len(record.get("dropped_alerts") or [])
            print(f"  run{run_index} {qid:<22} {len(got):>2} alerts"
                  f"{f', {dropped} dropped' if dropped else ''}")
            alerts.extend(got)
            if config.GEN_SLEEP_S:
                time.sleep(config.GEN_SLEEP_S)
        path = report.save_alerts(alerts, as_of, run_index)
        print(f"run{run_index}: {len(alerts)} alerts -> {path}")

    return 1 if failures else 0


def cmd_audit(args) -> int:
    violations = report.audit(args.as_of)
    if violations:
        print(f"LEAK: {len(violations)} retrieved documents were not visible at {args.as_of}")
        for v in violations[:20]:
            print(f"  {v['call_id']}  {v['gkg_record_id']}  available {v['available_at']}")
        return 1
    n = len(trace.load(args.as_of))
    print(f"clean: no document on any of {n} trace lines postdates {args.as_of}")
    return 0


def cmd_stability(args) -> int:
    path = report.write(report.stability(args.as_of), f"stability_{args.as_of}.md")
    print(f"-> {path}")
    return 0


def cmd_spotcheck(args) -> int:
    path = report.write(report.spotcheck(args.as_of, args.n, args.seed),
                        f"spotcheck_{args.as_of}.md")
    print(f"-> {path}")
    return 0


def main() -> None:
    p = argparse.ArgumentParser(prog="baseline", description="RAG + Gemini trade-risk baseline.")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="report environment and configuration").set_defaults(fn=cmd_doctor)
    sub.add_parser("build-corpus", help="clean GKG -> candidates.parquet").set_defaults(fn=cmd_build_corpus)
    sub.add_parser("build-index", help="candidates -> index.parquet").set_defaults(fn=cmd_build_index)

    r = sub.add_parser("run", help="retrieve + generate alerts for one as-of date")
    r.add_argument("--as-of", default=config.DEFAULT_AS_OF)
    r.add_argument("--lookback-days", type=int, default=config.DEFAULT_LOOKBACK_DAYS)
    r.add_argument("--repeats", type=int, default=3)
    r.add_argument("--queries", type=int, default=None, help="use only the first N queries")
    r.set_defaults(fn=cmd_run)

    for name, fn, help_ in (("audit", cmd_audit, "check traces for point-in-time leakage"),
                            ("stability", cmd_stability, "agreement across repeats")):
        s = sub.add_parser(name, help=help_)
        s.add_argument("--as-of", default=config.DEFAULT_AS_OF)
        s.set_defaults(fn=fn)

    sc = sub.add_parser("spotcheck", help="manual review sheet")
    sc.add_argument("--as-of", default=config.DEFAULT_AS_OF)
    sc.add_argument("--n", type=int, default=10)
    sc.add_argument("--seed", type=int, default=0)
    sc.set_defaults(fn=cmd_spotcheck)

    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    try:
        raise SystemExit(args.fn(args))
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
