"""event-extractor (or python -m trade_risk_event_extractor.cli):

event-extractor day DAY [--scopes policy,disruption] [--allow-uncached | --live [--max-cost USD] [--ledger FILE --ledger-cap USD]]
    [--endpoint global|us] [--model deepseek]
event-extractor pins check PINS_FILE
event-extractor input DAY [--version event-input-v1|policy-input-v1]
event-extractor l3input build|dry-run DAY [--input-version V] [--scope policy|disruption] [--pilot N]
    [--pilot-spec policy|disruption] [--tiers T,..] [--prefer A,B] [--exclude-file FILE]
event-extractor extract [--scope policy|disruption] [--select pilot|eligible|ids|tiers] [--ids A,B | --ids-file F]
    [--tiers T,..] [--dry-run [--dump DIR]] [--live] [--allow-large] [--allow-cost] [--max-cost USD]
    [--ledger FILE --ledger-cap USD] [--dataset-dir DIR --text-dir DIR [--out-dir DIR]]
event-extractor unify RUN_DIR... --out-dir DIR [--policy-frozen MENTIONS_RUN_DIR]
event-extractor compat-check MENTIONS_RUN_DIR [--events-dir DIR] [--reference-dir DIR]
event-extractor build [--gold-dir DIR] [--out-dir DIR]
event-extractor fulltext [--select pilot|ids] [--limit N] [--ids A,B] [--retry POLICY] [--offline]

day: one layer-3 day to event mentions (pipeline.py): input (event-input-v1), l3input build, extract per scope over its
tiers (policy A_core,B_adjacent; disruption D_core,E_adjacent), unify. Without --live only cached answers are used.
pins check: every pinned run of a pins file exists, hashes to its pin and matches its manifest (pins.py).

input: the day's extraction input from the selected layer-3 run (inputs.py), routed by type: event-input-v1 (default
here: policy and disruption articles, each with its scope) or policy-input-v1 (the policy-only input of the frozen
policy mentions). Local files only.

build: the offline event dataset from the committed gold files, into <out-dir>/runs/<run_id>/, selected in
<out-dir>/CURRENT.json (default: $PROCESSOR_DATA_DIR/events/event_gold). Local files only.

fulltext: fetch, extract, clean and chunk the selected articles of the selected dataset run into
$PROCESSOR_DATA_DIR/events/fulltext/runs/<run_id>/. Reads public web pages,
politely (robots.txt, per-host delay); never more than config.MAX_SELECTED articles without --allow-large.

extract: LLM event mentions of the selected eligible articles (the full-text run's cleaned text) with the scope's
extractor (policy: extract-v2, the default; disruption: extract-disruption-v1) into
$PROCESSOR_DATA_DIR/events/llm_extraction[_disruption]/runs/<run_id>/. --dry-run builds and checks every prompt and estimates
tokens and cost without any request. Without --live only cached responses are used; --live sends paid requests to
config.LLM["model"] (Vertex AI: ADC and GOOGLE_CLOUD_PROJECT), within the config.LLM_MAX_COST_USD budget unless
--allow-cost; --max-cost sets that run budget. --ledger/--ledger-cap: a spend ledger shared by several runs (days,
resumed runs) with one cumulative cap. Answers are cached as they arrive: running the same command again resumes.
--select tiers: every eligible article of --tiers (l3input runs). --dataset-dir / --text-dir / --out-dir read and write
other runs than the gold ones (e.g. l3input's).

l3input build: the day's input run ($PROCESSOR_DATA_DIR/events/<policy_input|event_input>/<day>) as a dataset run and
a full-text run under $PROCESSOR_DATA_DIR/events/<l3_policy|l3_event>/<day>/ (l3input.py). Local files only.
l3input dry-run: extract --dry-run with the scope's extractor over every eligible article of that input (of --tiers),
by tier and for a stratified pilot. No request.

unify: the mentions of extraction runs of either scope as one event-mention run (unified.py), the clustering input.
compat-check: the frozen policy mentions and their reference annotations against the unified rows. Read only.
"""

import argparse
import json
import logging
from pathlib import Path

from trade_risk_event_extractor import build, config, runs


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="event-extractor")
    sub = p.add_subparsers(dest="cmd", required=True)
    dy = sub.add_parser("day", help="one layer-3 day -> event mentions (input, l3input, extract per scope, unify)")
    dy.add_argument("day", help="YYYYMMDD")
    dy.add_argument("--scopes", default="policy,disruption")
    dy.add_argument("--live", action="store_true", help="send paid requests for articles not in the cache")
    dy.add_argument("--accept-models", help="disruption: comma-separated fallback models whose cached answers count "
                                            "(e.g. deepseek); never sends to them unless --model is given")
    dy.add_argument("--allow-uncached", action="store_true",
                    help="without --live: an article with no cached answer is recorded as api_error (a partial day) "
                         "instead of refusing the day; nothing is sent")
    dy.add_argument("--max-cost", type=float, help=f"each extraction run's budget (default {config.LLM_MAX_COST_USD})")
    dy.add_argument("--ledger", type=Path)
    dy.add_argument("--ledger-cap", type=float)
    dy.add_argument("--endpoint", choices=sorted(config.VERTEX_ENDPOINTS))
    dy.add_argument("--model", choices=sorted(config.FALLBACK_MODELS))
    pn = sub.add_parser("pins", help="check a pins file")
    pn.add_argument("action", choices=["check"])
    pn.add_argument("file", type=Path)
    i = sub.add_parser("input", help="layer 3 -> the day's extraction input, routed by event type")
    i.add_argument("day", help="YYYYMMDD")
    i.add_argument("--version", choices=["event-input-v1", "policy-input-v1"], default="event-input-v1")
    i.add_argument("--out-dir", type=Path, help="default: $PROCESSOR_DATA_DIR/events/<event_input|policy_input>")
    b = sub.add_parser("build", help="build the dataset and select the run")
    b.add_argument("--gold-dir", type=Path, default=config.GOLD_DIR)
    b.add_argument("--out-dir", type=Path, default=config.OUT_DIR)
    f = sub.add_parser("fulltext", help="fetch, extract and chunk selected articles into an extraction run")
    f.add_argument("--select", choices=["pilot", "ids"], default="pilot")
    f.add_argument("--limit", type=int, help="pilot only: this many articles (pilot_subset)")
    f.add_argument("--ids", help="comma-separated article ids, with --select ids")
    f.add_argument("--retry", choices=["transient", "failed", "none", "all"], default="transient",
                   help="which cached fetch results are fetched again (default: transient failures)")
    f.add_argument("--allow-large", action="store_true", help=f"allow more than {config.MAX_SELECTED} articles")
    f.add_argument("--offline", action="store_true", help="no HTTP requests: cached pages only, fail otherwise")
    x = sub.add_parser("extract", help="LLM event mentions of selected articles into an extraction run")
    x.add_argument("--scope", choices=["policy", "disruption"], default="policy")
    x.add_argument("--select", choices=["pilot", "eligible", "ids", "tiers"], default="pilot")
    x.add_argument("--ids", help="comma-separated article ids, with --select ids")
    x.add_argument("--ids-file", type=Path, help="article ids, one per line, with --select ids")
    x.add_argument("--tiers", help="comma-separated input tiers, with --select tiers (e.g. D_core,E_adjacent)")
    x.add_argument("--max-cost", type=float, help=f"this run's budget in USD (default {config.LLM_MAX_COST_USD})")
    x.add_argument("--ledger", type=Path, help="spend ledger (JSON lines) shared by the runs of one campaign")
    x.add_argument("--ledger-cap", type=float, help="with --ledger: cumulative cap in USD over the whole ledger")
    x.add_argument("--endpoint", choices=sorted(config.VERTEX_ENDPOINTS),
                   help="Vertex endpoint for new requests (default: config.LLM location); recorded per response")
    x.add_argument("--model", choices=sorted(config.FALLBACK_MODELS),
                   help="disruption: send new requests to this fallback model (Gemini's cached answers still first)")
    x.add_argument("--accept-models", help="disruption: comma-separated fallback models whose cached answers count")
    x.add_argument("--allow-uncached", action="store_true",
                   help="without --live: keep articles no model answered as api_error instead of refusing the run")
    x.add_argument("--dry-run", action="store_true", help="check prompts and estimate cost; no request, no run")
    x.add_argument("--dump", type=Path, help="with --dry-run: write the prompts to this folder")
    x.add_argument("--live", action="store_true", help="send paid requests for responses not in the cache")
    x.add_argument("--allow-large", action="store_true", help=f"allow more than {config.LLM_MAX_SELECTED} articles")
    x.add_argument("--allow-cost", action="store_true", help=f"allow an estimate above {config.LLM_MAX_COST_USD} USD")
    x.add_argument("--dataset-dir", type=Path, help="dataset runs to read (default: the gold dataset)")
    x.add_argument("--text-dir", type=Path, help="full-text runs to read (default: the gold full-text runs)")
    x.add_argument("--out-dir", type=Path, help="where extraction runs go (default: the scope's folder)")
    q = sub.add_parser("l3input", help="an input run -> dataset and full-text runs; dry run with a pilot")
    q.add_argument("action", choices=["build", "dry-run"])
    q.add_argument("day", help="YYYYMMDD")
    q.add_argument("--input-version", choices=["policy-input-v1", "event-input-v1"], default="policy-input-v1")
    q.add_argument("--scope", choices=["policy", "disruption"], default="policy", help="dry-run: the extractor")
    q.add_argument("--pilot", type=int, default=40, help="dry-run: size of the stratified pilot")
    q.add_argument("--pilot-spec", choices=["policy", "disruption"], default="policy",
                   help="dry-run: l3input.PILOT or l3input.PILOT_DISRUPTION")
    q.add_argument("--tiers", help="dry-run: comma-separated tiers to estimate (default: all)")
    q.add_argument("--prefer", help="dry-run: comma-separated article ids the pilot takes first")
    q.add_argument("--exclude-file", type=Path, help="dry-run: article ids (one per line) the pilot never takes")
    u = sub.add_parser("unify", help="extraction runs of either scope -> one event-mention run")
    u.add_argument("run_dirs", nargs="+", type=Path)
    u.add_argument("--out-dir", type=Path, required=True)
    u.add_argument("--policy-frozen", type=Path, help="policy rows limited to this frozen mention table's run")
    c = sub.add_parser("compat-check", help="frozen policy mentions and reference annotations vs the unified rows")
    c.add_argument("mentions_run", type=Path, help="the frozen mention table's run folder")
    c.add_argument("--events-dir", type=Path, default=config.DATA_DIR / "events")
    c.add_argument("--reference-dir", type=Path)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.cmd == "build":
        m = build.build(args.gold_dir, args.out_dir)
        print(json.dumps({"run": str(runs.run_dir(args.out_dir, m["run_id"])), "checks": m["checks"],
                          "stats": m["stats"]}, indent=2, ensure_ascii=False, default=str))
        return
    if args.cmd == "day":
        from trade_risk_event_extractor import pipeline

        out = pipeline.day(args.day, live=args.live, scopes=tuple(args.scopes.split(",")), max_cost_usd=args.max_cost,
                           ledger=args.ledger, ledger_cap_usd=args.ledger_cap, endpoint=args.endpoint, model=args.model,
                           allow_uncached=args.allow_uncached,
                           accept=tuple(m for m in (args.accept_models or "").split(",") if m))
        print(json.dumps(out, indent=2, default=str))
        return
    if args.cmd == "pins":
        from trade_risk_event_extractor import pins

        got = pins.read(args.file)
        print(json.dumps({d: {"run": str(p), "run_id": m["run_id"], "ok": True} for d, (p, m) in got.items()},
                         indent=2))
        return
    if args.cmd == "input":
        from trade_risk_event_extractor import inputs

        m = inputs.main(args.day, out_dir=args.out_dir, version=args.version)
        print(json.dumps({k: m[k] for k in ("run_id", "kept", "version", "layer3", "counts", "outputs")}, indent=1,
                         default=str))
        return
    if args.cmd in ("unify", "compat-check"):
        from trade_risk_event_extractor import unified

        out = unified.publish(args.run_dirs, args.out_dir, args.policy_frozen) if args.cmd == "unify" else \
            unified.check_frozen(args.mentions_run, args.events_dir, args.reference_dir)
        print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
        if args.cmd == "compat-check" and not out["ok"]:
            raise SystemExit(1)
        return
    if args.cmd == "l3input":
        from trade_risk_event_extractor import l3input

        if args.action == "build":
            m = l3input.make(args.day, input_version=args.input_version)
            out = {"dataset_run": m["dataset"]["run_id"], "text_run": m["text"]["run_id"], "kept": m["kept"],
                   "counts": m["counts"]}
        else:
            exclude = set(args.exclude_file.read_text().split()) if args.exclude_file else set()
            out = l3input.dry_run(args.day, pilot_n=args.pilot, scope=args.scope, input_version=args.input_version,
                                  pilot_spec=l3input.PILOT_DISRUPTION if args.pilot_spec == "disruption" else None,
                                  prefer=set(args.prefer.split(",")) if args.prefer else set(), exclude=exclude,
                                  tiers=tuple(args.tiers.split(",")) if args.tiers else None)
        print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
        return
    if args.cmd == "extract":
        from trade_risk_event_extractor import extractrun

        ids = args.ids.split(",") if args.ids else args.ids_file.read_text().split() if args.ids_file else None
        tiers = tuple(args.tiers.split(",")) if args.tiers else None
        where = {"dataset_dir": args.dataset_dir, "text_dir": args.text_dir, "tiers": tiers}
        if args.dry_run:
            out = extractrun.dry_run(args.select, ids, dump_dir=args.dump, scope=args.scope, **where)
        else:
            m = extractrun.run(args.select, ids, allow_live=args.live, allow_large=args.allow_large,
                               allow_cost=args.allow_cost, out_dir=args.out_dir, scope=args.scope,
                               max_cost_usd=args.max_cost, ledger=args.ledger, ledger_cap_usd=args.ledger_cap,
                               endpoint=args.endpoint, model=args.model, allow_uncached=args.allow_uncached,
                               accept=tuple(args.accept_models.split(",")) if args.accept_models else (), **where)
            out_dir = args.out_dir or extractrun.SCOPES[args.scope]["out_dir"]
            out = {"run": str(runs.run_dir(out_dir, m["run_id"])), "kept": m["kept"],
                   "cost_this_run_usd": m["cost_this_run_usd"], "budget": m["budget"], "stats": m["stats"]}
        print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
        return
    from trade_risk_event_extractor import textrun

    m = textrun.run(args.select, args.limit, args.ids.split(",") if args.ids else None, args.retry, args.allow_large,
                    offline=args.offline)
    print(json.dumps({"run": str(runs.run_dir(config.TEXT_OUT_DIR, m["run_id"])), "kept": m["kept"],
                      "http_requests": m["http_requests"], "stats": m["stats"]}, indent=2, ensure_ascii=False,
                     default=str))


if __name__ == "__main__":
    main()
