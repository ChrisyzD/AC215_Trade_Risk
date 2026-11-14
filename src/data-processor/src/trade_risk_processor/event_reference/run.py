"""Dry runs, live stages and immutable publication of the reference annotation.

Layout under <DATA_DIR>/events/reference_annotation/:
  <partition>/r1/runs/<run_id>/   R1 outputs + manifest (runs.py: partial folder, checked, renamed, CURRENT.json)
  <partition>/r2/runs/<run_id>/   R2 outputs + manifest
  cache/responses/<key>.json      every answered request, keyed by the hash of the whole request (resume: no re-spend)
  ledger/<scope>.jsonl            every HTTP attempt and its charge (budget.py); <scope>.lock while a run spends
  review/<export_id>/             review packets (review.py)
locked_evaluation/ is created only after the freeze gate opens (inputs.check_partition).

Stages and budget scopes (config.SCOPES): pilot-25 (25 development articles, $25, R1 and R2 together),
development-43 (all development articles; reuses the pilot's cached answers), locked-434 (closed until FREEZE).
A stage publishes only when every item reached a final state (R1: ok, no_events or invalid_output; R2: every anchor
batch answered or invalid, invalid ones kept as unresolved pairs). Otherwise (budget stop, API error, offline,
max_new_requests reached) nothing is published; rerunning resumes from the cache and the same budget ledger. A run
whose fingerprint equals the selected complete run is kept, not repeated.
"""

import json
import logging
import math
import os
import time
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from trade_risk_processor import config as proc
from trade_risk_processor import runs
from trade_risk_processor.event_data import llm, schema
from trade_risk_processor.event_protocol import contracts
from trade_risk_processor.event_reference import budget as bd
from trade_risk_processor.event_reference import client as cl
from trade_risk_processor.event_reference import config as cfg
from trade_risk_processor.event_reference import inputs, prompts, r1, r2, tables

log = logging.getLogger(__name__)

R1_OUTPUTS = {"reference_articles.parquet": contracts.REFERENCE_ARTICLES,
              "reference_mentions.parquet": contracts.REFERENCE_MENTIONS,
              "mention_flags.parquet": tables.MENTION_FLAGS, "calls.parquet": tables.CALLS,
              "cost_ledger.parquet": contracts.COST_LEDGER}
R2_OUTPUTS = {"reference_relations.parquet": contracts.REFERENCE_RELATIONS,
              "reference_clusters.parquet": contracts.REFERENCE_CLUSTERS,
              "r2_decisions.parquet": tables.R2_DECISIONS, "r2_candidates.parquet": tables.R2_CANDIDATES,
              "adjudication_queue.parquet": tables.ADJUDICATION, "calls.parquet": tables.CALLS,
              "cost_ledger.parquet": contracts.COST_LEDGER}
FINAL_R1 = ("ok", "no_events", "invalid_output")


def root(data_dir: Path) -> Path:
    return Path(data_dir) / "events" / "reference_annotation"


def stage_dir(data_dir: Path, partition: str, stage: str) -> Path:
    inputs.check_partition(partition)
    return root(data_dir) / partition / stage


def pilot_ids() -> list[str]:
    return list(cfg.PILOT_IDS)


def resolve_ids(data: dict, spec: str | list[str], partition: str) -> list[str]:
    """pilot | development | locked | explicit ids."""
    if isinstance(spec, list):
        return spec
    if spec == "pilot":
        return pilot_ids()
    if spec in ("development", "locked"):
        return inputs.partition_ids(data, "development" if spec == "development" else "locked_evaluation")
    return [x.strip() for x in spec.split(",") if x.strip()]


def budget_for(data_dir: Path, scope: str, partition: str, live: bool, budget_cfg: dict | None = None):
    sc = cfg.SCOPES.get(scope)
    if sc is None:
        raise SystemExit(f"unknown budget scope {scope!r} (config.SCOPES)")
    if sc["partition"] != partition:
        raise SystemExit(f"budget scope {scope} is for {sc['partition']}, not {partition}")
    limit = (budget_cfg or {}).get("limit_usd", sc["limit_usd"])
    if live and limit is None:
        raise SystemExit(f"budget scope {scope} has no approved limit (config.SCOPES)")
    return bd.Budget(root(data_dir), scope, limit if limit is not None else 0.0)


def settings_snapshot() -> dict:
    return {k: v for k, v in cfg.LLM.items()}


def _setting(name: str) -> str | None:
    if os.environ.get(name):
        return os.environ[name]
    env = cfg.REPO_ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip().removeprefix("export ").strip() == name and v.strip():
                return v.strip().strip('"').strip("'")
    return None


def make_client():
    project = _setting("GOOGLE_CLOUD_PROJECT")
    if not project:
        raise SystemExit("GOOGLE_CLOUD_PROJECT is not set (environment or repo .env)")
    s = cfg.LLM
    return cl.VertexGemini(project, s["location"], s["timeout_s"])


# ---------------------------------------------------------------- estimates


def _tokens(chars: int, kind: str) -> int:
    return math.ceil(chars / cfg.ESTIMATE["chars_per_token"][kind])


def plan_r1(data_dir: Path, ids, protocol: dict | None = None, dump: Path | None = None,
            partition: str = "development", scope: str = "pilot-25", count_client=None) -> dict:
    """Every R1 request built offline, with token, cost and worst-case estimates. With count_client, input tokens
    come from the CountTokens API (no charge, nothing generated)."""
    data = inputs.load(data_dir, protocol)
    ids = inputs.select(data, resolve_ids(data, ids, partition), partition)
    system = prompts.r1_system()
    price = cfg.PRICING[cfg.LLM["model"]]
    rows, bodies = [], {}
    for aid in ids:
        b = r1.body(inputs.article(data, aid), system, cfg.LLM)
        bodies[aid] = b
        rows.append({"article_id": aid, "chars": len(b["system"]) + len(b["contents"]),
                     "worst_usd": bd.worst_case(b, price, cfg.BUDGET),
                     "counted_tokens": count_client.count_tokens(b) if count_client else None})
    if dump:
        Path(dump).mkdir(parents=True, exist_ok=True)
        for aid, b in bodies.items():
            (Path(dump) / f"r1_{aid}.json").write_text(json.dumps(b, indent=1, ensure_ascii=False))
    est = {}
    for kind in ("expected", "conservative"):
        rr = 1 + cfg.ESTIMATE["retry_rate"][kind]
        inp = sum(r["counted_tokens"] if r["counted_tokens"] is not None else _tokens(r["chars"], kind)
                  for r in rows)
        out = len(rows) * cfg.ESTIMATE["r1_output"][kind]
        think = len(rows) * cfg.ESTIMATE["r1_thinking"][kind]
        usd = (inp * price["input"] + (out + think) * price["output"]) / 1e6
        est[kind] = {"input_tokens": round(inp * rr), "output_tokens": round(out * rr),
                     "thinking_tokens": round(think * rr), "usd_gross": round(usd * rr, 2)}
    worst = sum(r["worst_usd"] for r in rows)
    b = budget_for(data_dir, scope, partition, live=False)
    return {"stage": "r1", "partition": partition, "articles": len(rows), "requests": len(rows),
            "system_chars": len(system), "input_tokens_source": "CountTokens API" if count_client else "chars",
            "counted_input_tokens": sum(r["counted_tokens"] for r in rows) if count_client else None,
            "estimate": est, "worst_case_first_attempts_usd": round(worst, 2),
            "worst_case_all_attempts_usd": round(worst * cfg.LLM["api_attempts"] * (1 + cfg.LLM["validation_retries"]),
                                                 2),
            "budget": {"scope": scope, "limit_usd": cfg.SCOPES[scope]["limit_usd"], "spent_usd": b.spent(),
                       "spent_by_stage": b.spent_by("stage")},
            "fingerprints": prompts.fingerprints(), "model": cfg.LLM["model"], "article_ids": ids}


def plan_r2(n_mentions: int, mode: str = "exhaustive") -> dict:
    """R2 requests, directed decisions and cost for n mentions (no network)."""
    price = cfg.PRICING[cfg.LLM["model"]]
    per = max(n_mentions - 1, 0) if mode == "exhaustive" else min(cfg.R2["candidate_k"], max(n_mentions - 1, 0))
    calls = n_mentions * math.ceil(per / cfg.R2["batch"]) if per else 0
    est = {}
    for kind in ("expected", "conservative"):
        sys_tok = _tokens(len(prompts.r2_system()), kind)
        cand_tok = 160 if kind == "expected" else 220            # one rendered mention
        rr = 1 + cfg.ESTIMATE["retry_rate"][kind]
        inp = calls * (sys_tok + cand_tok) + n_mentions * per * cand_tok
        out = n_mentions * per * cfg.ESTIMATE["r2_output_per_candidate"]
        think = calls * cfg.ESTIMATE["r2_thinking"][kind]
        est[kind] = {"input_tokens": round(inp * rr), "output_tokens": round(out * rr),
                     "thinking_tokens": round(think * rr),
                     "usd_gross": round((inp * price["input"] + (out + think) * price["output"]) / 1e6 * rr, 2)}
    return {"stage": "r2", "mode": mode, "mentions": n_mentions, "directed_decisions": n_mentions * per,
            "requests": calls, "estimate": est}


# ---------------------------------------------------------------- publication helpers


def _publish(d: Path, tables_: dict[str, pd.DataFrame], schemas: dict, manifest: dict) -> dict:
    tmp = runs.begin(d, manifest["run_id"])
    try:
        outputs = {}
        for name, sch in schemas.items():
            pq.write_table(schema.table(tables_[name], sch), tmp / name)
            outputs[name] = {"rows": len(tables_[name]), "sha256": runs.sha256(tmp / name)}
        manifest["outputs"] = outputs
        runs.publish(d, tmp, manifest)
    except BaseException:
        runs.discard(tmp)
        raise
    return manifest


def _kept(d: Path, fp: str) -> dict | None:
    cur = runs.current(d)
    if cur and cur[1].get("input_fingerprint") == fp and runs.valid(*cur):
        return cur[1]
    return None


def _sum(calls: pd.DataFrame, c: str) -> int:
    return int(calls[c].fillna(0).sum()) if len(calls) else 0


def _cost_row(stage_run: str, calls: pd.DataFrame, n_articles: int, n_mentions: int) -> pd.DataFrame:
    return pd.DataFrame([{
        "stage": "reference_annotation", "run_id": stage_run, "model": cfg.LLM["model"],
        "n_calls": int(len(calls)), "n_cached_calls": int(calls["cached"].sum()) if len(calls) else 0,
        "n_articles": n_articles, "n_mentions": n_mentions, "input_tokens": _sum(calls, "prompt_tokens"),
        "output_tokens": _sum(calls, "output_tokens"), "thinking_tokens": _sum(calls, "thinking_tokens"),
        "compute_seconds": None, "hardware": None,
        "cost_usd": round(float(calls["cost_usd"].fillna(0).sum()), 6) if len(calls) else 0.0,
        "cost_kind": "observed", "pricing_source": cfg.PRICING_SOURCE["url"],
        "pricing_checked": cfg.PRICING_SOURCE["checked"],
        "price_input_per_1m": cfg.PRICING[cfg.LLM["model"]]["input"],
        "price_output_per_1m": cfg.PRICING[cfg.LLM["model"]]["output"],
        "note": "gross list price before credits or promotions; cached responses included at their original cost"}])


def _usage_stats(calls: pd.DataFrame) -> dict:
    return {"requests": int(len(calls)), "cached_requests": int(calls["cached"].sum()) if len(calls) else 0,
            "revalidated": int((calls["round"] > 0).sum()) if len(calls) else 0,
            "prompt_tokens": _sum(calls, "prompt_tokens"), "cached_tokens": _sum(calls, "cached_tokens"),
            "output_tokens": _sum(calls, "output_tokens"), "thinking_tokens": _sum(calls, "thinking_tokens"),
            "cost_usd_gross": round(float(calls["cost_usd"].fillna(0).sum()), 6) if len(calls) else 0.0,
            "spent_this_run_usd": round(float(calls["spent_this_run_usd"].sum()), 6) if len(calls) else 0.0,
            "finish_reasons": {str(k): int(v) for k, v in calls["finish_reason"].value_counts().items()}
            if len(calls) else {}}


def _base_manifest(stage: str, run_id: str, fp: str, data: dict, partition: str, protocol, budget, spent0) -> dict:
    p = protocol or cfg.PROTOCOL
    return {"dataset": f"reference_annotation_{stage}", "version": cfg.VERSION, "stage": stage, "run_id": run_id,
            "created_at": runs.now(), "code_version": proc.CODE_VERSION, "partition": partition,
            "input_fingerprint": fp, "freeze_fingerprint": inputs.freeze_fingerprint(),
            "protocol_run": {"dir": p["dir"], "run_id": p["run_id"], "manifest_sha256": p["manifest_sha256"],
                             "reference_input_sha256": data["manifest"]["outputs"]["reference_input.parquet"][
                                 "sha256"]},
            "guideline": cfg.GUIDELINE, "prompts": prompts.fingerprints(), "llm": settings_snapshot(),
            "pricing": {"source": cfg.PRICING_SOURCE, "price_per_1m": cfg.PRICING[cfg.LLM["model"]]},
            "budget": {"scope": budget.scope, "limit_usd": budget.limit, "spent_before_usd": spent0,
                       "spent_after_usd": budget.spent(), "spent_by_stage": budget.spent_by("stage")},
            "label_status": "silver: model-generated, not human-verified"}


# ---------------------------------------------------------------- R1


def run_r1(data_dir: Path | None = None, ids=None, allow_live: bool = False, client_factory=None,
           protocol: dict | None = None, budget_cfg: dict | None = None, partition: str = "development",
           scope: str = "pilot-25", max_new_requests: int | None = None, sleep=time.sleep) -> dict:
    data_dir = Path(data_dir or proc.DATA_DIR)
    data = inputs.load(data_dir, protocol)
    ids = inputs.select(data, resolve_ids(data, ids or "pilot", partition), partition)
    system = prompts.r1_system()
    fp = runs.fingerprint({"version": cfg.VERSION, "protocol": protocol or cfg.PROTOCOL, "ids": ids,
                           "partition": partition, "inputs": inputs.input_fingerprint(data, ids),
                           "prompts": prompts.fingerprints(), "llm": settings_snapshot()})
    d = stage_dir(data_dir, partition, "r1")
    kept = _kept(d, fp)
    if kept:
        return {"published": False, "kept": True, "run_id": kept["run_id"], "manifest": kept}
    client = (client_factory or make_client)() if allow_live else None
    cache = llm.Cache(root(data_dir) / "cache")
    arts = {aid: inputs.article(data, aid) for aid in ids}
    results, sent = {}, 0
    with budget_for(data_dir, scope, partition, allow_live, budget_cfg) as budget:
        spent0 = budget.spent()
        for aid in ids:
            if max_new_requests is not None and sent >= max_new_requests:
                results[aid] = {"status": "deferred", "calls": []}
                continue
            results[aid] = r1.annotate(arts[aid], client, cache, budget, cfg.LLM, system, sleep=sleep)
            sent += sum(1 for c in results[aid]["calls"] if not c["cached"] and c["status"] == "ok")
            log.info("r1 %s: %s", aid, results[aid]["status"])
        status = {k: sum(r["status"] == k for r in results.values())
                  for k in ("ok", "no_events", "invalid_output", "api_error", "budget_stopped", "offline",
                            "deferred")}
        summary = {"status": status, "spent_before_usd": spent0, "spent_after_usd": budget.spent(),
                   "spent_by_stage": budget.spent_by("stage")}
        if any(r["status"] not in FINAL_R1 for r in results.values()):
            return {"published": False, "kept": False, **summary,
                    "unfinished": sorted(a for a, r in results.items() if r["status"] not in FINAL_R1)}
        run_id = runs.new_run_id()
        created = pd.Timestamp.now(tz="UTC").floor("us")
        T = r1.tables(results, arts, run_id, created)
        calls = T["calls.parquet"]
        M, F = T["reference_mentions.parquet"], T["mention_flags.parquet"]
        T["cost_ledger.parquet"] = _cost_row(run_id, calls, len(ids), len(M))
        m = _base_manifest("r1", run_id, fp, data, partition, protocol, budget, spent0)
        m |= {"selection": {"rule": "Task 2A pilot" if ids == sorted(cfg.PILOT_IDS) else
                            f"all {partition}" if ids == inputs.partition_ids(data, partition) else "explicit",
                            "ids": ids},
              "stats": {"articles": status, "mentions": int(len(M)),
                        "mentions_per_article": {str(k): int(v) for k, v in
                                                 T["reference_articles.parquet"]["n_mentions"].value_counts()
                                                 .sort_index().items()},
                        "primary_mentions": int(M["is_primary"].sum()) if len(M) else 0,
                        "model_uncertain": int(F["model_uncertain"].sum()) if len(F) else 0,
                        "development_type": {str(k): int(v) for k, v in M["development_type"].value_counts()
                                             .items()} if len(M) else {},
                        **_usage_stats(calls)}}
        _publish(d, T, R1_OUTPUTS, m)
        return {"published": True, "kept": False, "run_id": run_id, "manifest": m, **summary}


# ---------------------------------------------------------------- R2


def load_r1(data_dir: Path, run_id: str, partition: str, protocol: dict | None = None) -> tuple[dict, pd.DataFrame]:
    d = runs.run_dir(stage_dir(data_dir, partition, "r1"), run_id)
    if not (d / runs.MANIFEST).exists():
        raise SystemExit(f"R1 run {run_id} not found in {d.parent}")
    m = json.loads((d / runs.MANIFEST).read_text())
    runs.check(d, m)
    p = protocol or cfg.PROTOCOL
    if m["partition"] != partition or m["protocol_run"]["run_id"] != p["run_id"]:
        raise SystemExit(f"R1 run {run_id} is not a {partition} run of protocol {p['run_id']}")
    return m, pd.read_parquet(d / "reference_mentions.parquet")


def mentions_for_r2(data: dict, M: pd.DataFrame) -> list[dict]:
    out = []
    for r in M.sort_values("reference_mention_id").itertuples():
        a = inputs.article(data, r.article_id)
        out.append({"id": r.reference_mention_id, "article_id": r.article_id, "description": r.description,
                    "modality": r.modality, "development_type": r.development_type, "actor_type": r.actor_type,
                    "event_date": r.event_date, "date_status": r.date_status, "is_primary": bool(r.is_primary),
                    "evidence_quote": r.evidence_quote, "title": a.title, "source_name": a.source_name,
                    "crawl_time": a.crawl_time})
    return out


def _batches(pairs_by_anchor: dict[str, list[str]]) -> list[tuple[str, list[str]]]:
    n = cfg.R2["batch"]
    return [(a, cs[i:i + n]) for a, cs in sorted(pairs_by_anchor.items()) for i in range(0, len(cs), n)]


def run_r2(data_dir: Path | None = None, r1_run: str | None = None, allow_live: bool = False, mode: str | None = None,
           client_factory=None, protocol: dict | None = None, budget_cfg: dict | None = None,
           partition: str = "development", scope: str | None = None, sleep=time.sleep) -> dict:
    data_dir = Path(data_dir or proc.DATA_DIR)
    mode = mode or cfg.R2["mode"][partition]
    if not r1_run:
        raise SystemExit("--r1-run is required")
    data = inputs.load(data_dir, protocol)
    m1, M = load_r1(data_dir, r1_run, partition, protocol)
    inputs.select(data, m1["selection"]["ids"], partition)       # the partition guard again, on R1's selection
    scope = scope or m1["budget"]["scope"]                        # one cumulative cap for R1 and R2
    ments = mentions_for_r2(data, M)
    byid = {x["id"]: x for x in ments}
    ids = [x["id"] for x in ments]
    dup = data["EA"]["dup_component_id"].to_dict()
    C = r2.candidates(ments, dup, mode, cfg.R2["candidate_k"])
    system = prompts.r2_system()
    fp = runs.fingerprint({"version": cfg.VERSION, "r1_run": r1_run, "mode": mode, "r2": cfg.R2,
                           "prompts": prompts.fingerprints(), "llm": settings_snapshot()})
    d = stage_dir(data_dir, partition, "r2")
    kept = _kept(d, fp)
    if kept:
        return {"published": False, "kept": True, "run_id": kept["run_id"], "manifest": kept}
    client = (client_factory or make_client)() if allow_live else None
    cache = llm.Cache(root(data_dir) / "cache")
    plan = {}
    for row in C[C["judged"]].sort_values(["anchor", "rank"]).itertuples():
        plan.setdefault(row.anchor, []).append(row.candidate)
    expected = {(a, c) for a, cs in plan.items() for c in cs}
    assert len(expected) == sum(len(cs) for cs in plan.values()), "a directed pair is planned twice"
    with budget_for(data_dir, scope, partition, allow_live, budget_cfg) as budget:
        spent0 = budget.spent()
        J = r2.judge_all(_batches(plan), byid, client, cache, budget, cfg.LLM, system, sleep=sleep)
        closure = {"rounds": 0, "pairs_judged": 0, "left_unjudged": 0}
        pairs = r2.combine(J["directed"], expected)
        rootmap, status, queue = r2.cluster(ids, pairs)
        while mode == "candidates" and not J["unfinished"] and closure["rounds"] < cfg.R2["closure_rounds"]:
            inside = r2.unjudged_inside(rootmap, pairs)
            if not inside:
                break
            more = {}
            for a, b in inside:
                more.setdefault(a, []).append(b)
            K = r2.judge_all(_batches(more), byid, client, cache, budget, cfg.LLM, system, sleep=sleep)
            for k in ("directed", "reasons", "keys"):
                J[k] |= K[k]
            J["calls"] += K["calls"]
            J["failed"] += K["failed"]
            J["unfinished"] += K["unfinished"]
            J["splits"] += K["splits"]
            expected |= set(inside)
            closure["rounds"] += 1
            closure["pairs_judged"] += len(inside)
            pairs = r2.combine(J["directed"], expected)
            rootmap, status, queue = r2.cluster(ids, pairs)
        if mode == "candidates" and not J["unfinished"]:
            left = r2.unjudged_inside(rootmap, pairs)
            closure["left_unjudged"] = len(left)
            if left:                      # never trust a merge nobody judged: unresolved, blocks, recluster
                expected |= set(left)
                pairs = r2.combine(J["directed"], expected)
                rootmap, status, queue = r2.cluster(ids, pairs)
        summary = {"requests": len(J["calls"]), "spent_before_usd": spent0, "spent_after_usd": budget.spent(),
                   "spent_by_stage": budget.spent_by("stage")}
        if J["unfinished"]:
            return {"published": False, "kept": False, "unfinished": sorted(set(J["unfinished"])), **summary}
        groups = {}
        for i, r_ in rootmap.items():
            groups.setdefault(r_, []).append(i)
        run_id = runs.new_run_id()
        ev = {i: r2.event_id(groups[r_]) for i, r_ in rootmap.items()}
        callsdf = pd.DataFrame(J["calls"], columns=tables.CALLS.names)
        judged = C[["anchor", "candidate"]].apply(tuple, axis=1).isin(expected)
        Cj = C.assign(judged=judged.values)
        T = {
            "reference_relations.parquet": pd.DataFrame(
                [{"mention_a": a, "mention_b": b, "relation": p["relation"], "decision_source": "llm_reference",
                  "decision_run_id": run_id, "status": p["status"], "note": p["note"]}
                 for (a, b), p in sorted(pairs.items())], columns=contracts.REFERENCE_RELATIONS.names),
            "reference_clusters.parquet": pd.DataFrame(
                [{"reference_mention_id": i, "reference_event_id": ev[i], "decision_source": "llm_reference",
                  "decision_run_id": run_id, "status": status[i], "guideline_version": cfg.GUIDELINE["version"],
                  "note": None if len(groups[rootmap[i]]) > 1 else "singleton"} for i in ids],
                columns=contracts.REFERENCE_CLUSTERS.names),
            "r2_decisions.parquet": pd.DataFrame(
                [{"anchor": a, "candidate": c, "relation": J["directed"].get((a, c)),
                  "reason": J["reasons"].get((a, c)), "request_key": J["keys"].get((a, c), "")}
                 for a, c in sorted(expected)], columns=tables.R2_DECISIONS.names),
            "r2_candidates.parquet": Cj[tables.R2_CANDIDATES.names],
            "adjudication_queue.parquet": pd.DataFrame(queue, columns=tables.ADJUDICATION.names),
            "calls.parquet": callsdf,
            "cost_ledger.parquet": _cost_row(run_id, callsdf, int(M["article_id"].nunique()), len(ments)),
        }
        sizes = pd.Series([len(g) for g in groups.values()], dtype="int64")
        m = _base_manifest("r2", run_id, fp, data, partition, protocol, budget, spent0)
        m |= {"r1_run": {"run_id": r1_run, "manifest_sha256": runs.sha256(
                  runs.run_dir(stage_dir(data_dir, partition, "r1"), r1_run) / runs.MANIFEST)},
              "mode": mode, "r2_settings": cfg.R2,
              "stats": {"mentions": len(ids), "events": int(len(groups)),
                        "event_sizes": {str(k): int(v) for k, v in sizes.value_counts().sort_index().items()},
                        "relations": {k: int(v) for k, v in pd.Series([p["relation"] for p in pairs.values()])
                                      .value_counts().items()} if pairs else {},
                        "uncertain_mentions": int(sum(s == "uncertain" for s in status.values())),
                        "adjudication": {k: int(v) for k, v in pd.Series([q["kind"] for q in queue])
                                         .value_counts().items()} if queue else {},
                        "coverage": r2.coverage(expected, J["directed"], pairs, len(ids), mode)
                        | {"invalid_directed": len(J["failed"]), "split_batches": J["splits"],
                           "closure": closure},
                        "candidate_recall": r2.recall_diagnostics(C, pairs, cfg.R2["recall_k"])
                        if mode == "exhaustive" else "not measured (candidates mode)",
                        **_usage_stats(callsdf)}}
        _publish(d, T, R2_OUTPUTS, m)
        return {"published": True, "kept": False, "run_id": run_id, "manifest": m, **summary}
