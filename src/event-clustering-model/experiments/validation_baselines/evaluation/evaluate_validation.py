"""Validation reports for full_llm, bge and bge_hybrid.

Reads immutable runs under <experiment>/{full_llm,bge,bge_hybrid}/runs/*/ and, when available, the two published validation
references (Opus and Grok; LLM-generated annotations, not independently verified ground truth).

Without references the operational columns (clusters, coverage, calls, cost, runtime) are written and every score stays empty.
With reference-policy-v1 references (event_identity.refbuild; frozen by freeze_evaluation_policy.py before scoring):
  eligible mention of one reference = reference_status 'assigned' (column primary_eligible); evaluation population = mentions
  eligible in BOTH references (same for every method); unresolved, invalid and boundary-uncertain mentions are excluded, never
  treated as singletons or negatives. Predicted and reference clusters are projected onto that population (strict
  evaluate.bcubed_projected: predictions must cover all 663 mentions). B3 is computed separately per reference.
  B3_F1_mean = (B3_F1_opus + B3_F1_grok) / 2 selects the bge and the bge_hybrid configuration.
  Supplementary columns: lenient_* (also boundary-uncertain mentions), own_* (each reference on its own eligible mentions) and
  judged_pair_* (precision/recall/F1 over direct must/cannot constraints, which also covers mentions in unresolved components).
Legacy references (no primary_eligible column) keep the old rule: validity != invalid and status agreed or adjudicated.

Report 2 (article level) needs --articles (Track A CSV: article_id, covered_pairs, disagreements) and --min-coverage, which must
be fixed before model results are inspected. Per-mention B3 uses the global clusters and is then aggregated by article group.

    uv run --no-sync python experiments/validation_baselines/evaluation/evaluate_validation.py --data ../../data/dev \
        [--ref-opus HOME --ref-grok HOME] [--articles FILE --min-coverage N]
"""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from trade_risk_event_clustering_model import evaluate, io, track

from trade_risk_event_clustering_model.paths import LEGACY_EXPERIMENTS
HERE = LEGACY_EXPERIMENTS / "validation_baselines"
METHODS = ("full_llm", "bge", "bge_hybrid")
USABLE = ("agreed", "adjudicated")
REFS = ("opus", "grok")
PUBLISHED = {"list": {"input": 1.50, "output": 7.50}, "published": {"input": 0.75, "output": 3.75}}
HYBRID_ORDER = ("low_llm_usage", "medium_llm_usage", "high_llm_usage")


def runs(root: Path):
    for method in METHODS:
        for cur in sorted((root / method / "runs").glob("*/CURRENT.json")):
            d = cur.parent
            run, m = io.current(d)
            P = pd.read_parquet(run / "assignments.parquet")
            yield method, d.name, m, dict(zip(P["mention_id"], P["cluster_id"])), run


def operational(method: str, name: str, m: dict, pred: dict, run: Path, population: list[str]) -> dict:
    j, st, c = m.get("judge") or {}, m.get("stats") or {}, m["config"]
    inp, out = j.get("input_tokens", 0), j.get("output_tokens", 0)
    usd_pub = (inp * PUBLISHED["published"]["input"] + out * PUBLISHED["published"]["output"]) / 1e6
    standalone = j.get("standalone_usd")
    row = {"method": method, "configuration": name, "run_id": m["run_id"], "status": "completed",
           "algorithm": c.get("algorithm", "batched_registry" if method == "full_llm" else "online_threshold_routing"),
           "threshold": c.get("threshold"), "reject_lo": c.get("reject_lo"), "accept_hi": c.get("accept_hi"),
           "same_article_blocked": c.get("same_article"), "batch": c.get("batch"),
           "n_clusters": m["clusters"], "prediction_coverage": len(set(pred) & set(population)) / len(population),
           "llm_calls": j.get("calls", 0) if method != "bge" else 0, "llm_cache_hits": j.get("cached", 0),
           "logical_llm_judgments": j.get("logical_judgments"),
           "llm_routing_rate": st.get("judge_share"), "routes": json.dumps(st.get("routes")) if st.get("routes") else None,
           "judge_unusable": (st.get("routes") or {}).get("judge_unusable"),
           "repaired_to_singleton": st.get("repaired_to_singleton"), "repairs": st.get("repairs"),
           "input_tokens": inp or None, "output_tokens": out or None,
           "cost_usd": j.get("usd", 0.0) if method != "bge" else 0.0,
           "standalone_cost_usd": standalone if method != "bge" else 0.0,
           "cost_usd_published_price_recomputed": usd_pub if method != "bge" else 0.0,
           "runtime_seconds": m["seconds"], "mention_ids_sha256": m["mention_ids_sha256"], "vectors_sha256": m.get("vectors_sha256"),
           "encoder": m.get("checkpoint"), "judge_model": (m.get("judge_model") or {}).get("model"),
           "prompt_version": m.get("prompt_version"), "seed": m.get("seed") if method != "bge" else None,
           "assignments_sha256": m["outputs"]["assignments.parquet"]["sha256"], "code_version": m.get("code_version")}
    return row


def eligibility(rows: list[dict], flag: str = "primary_eligible") -> tuple[dict, Counter]:
    why = Counter()
    ok = {}
    for r in rows:
        if flag in r:                                  # reference-policy-v1: the reference states its own eligibility
            ok[r["mention_id"]] = bool(r[flag])
            if not r[flag]:
                why[f"reference_status={r['reference_status']}"] += 1
        elif r["validity"] == "invalid":
            why["validity=invalid"] += 1
            ok[r["mention_id"]] = False
        elif r["status"] not in USABLE:
            why[f"status={r['status']}"] += 1
            ok[r["mention_id"]] = False
        else:
            ok[r["mention_id"]] = True
    return ok, why


def per_mention(pred, gold, ids):
    joint = Counter((pred[i], gold[i]) for i in ids)
    ps, gs = Counter(pred[i] for i in ids), Counter(gold[i] for i in ids)
    return {i: (joint[(pred[i], gold[i])] / ps[pred[i]], joint[(pred[i], gold[i])] / gs[gold[i]]) for i in ids}


def f1(p, r):
    return 2 * p * r / (p + r) if p + r else 0.0


def judged_pairs(home: Path | None):
    """Direct must/cannot constraints of a reference (both endpoints valid): [(a, b, is_same)]."""
    if home is None:
        return []
    P = io.pairs(home.parent, "validation")
    P = P[(P["directness"] == "direct") & P["constraint"].isin(["must", "cannot"]) & ~P["invalid_endpoint"]]
    return list(zip(P["mention_a"], P["mention_b"], P["constraint"] == "must"))


def pair_scores(pred, judged):
    tp = sum(1 for a, b, same in judged if same and pred[a] == pred[b])
    fp = sum(1 for a, b, same in judged if not same and pred[a] == pred[b])
    fn = sum(1 for a, b, same in judged if same and pred[a] != pred[b])
    p, r = (tp / (tp + fp) if tp + fp else 0.0), (tp / (tp + fn) if tp + fn else 0.0)
    return p, r, f1(p, r)


def selection_bias(M, scored, refs):
    """What the exclusion of unresolved mentions removes: observable fields of eligible versus excluded mentions."""
    S = set(scored)
    df = pd.DataFrame(M)
    df["eligible"] = df["mention_id"].isin(S)
    n_per_article = df.groupby("article_id")["mention_id"].transform("count")
    df["in_multi_mention_article"] = n_per_article > 1
    out = {"mentions": {"eligible": int(df.eligible.sum()), "excluded": int((~df.eligible).sum())}}
    for col in ("in_multi_mention_article", "is_primary"):
        out[col + "_share"] = {k: float(df[df.eligible == k][col].mean()) for k in (True, False)}
    out["modality"] = {str(k): {m: int(c) for m, c in g["modality"].value_counts().items()} for k, g in df.groupby("eligible")}
    out["day"] = {str(k): {m: int(c) for m, c in g["day"].value_counts().items()} for k, g in df.groupby("eligible")}
    for n in REFS:
        rows = refs[n]["rows"]
        st = Counter(rows[i].get("reference_status") for i in df.mention_id)
        out[f"{n}_status_counts"] = dict(st)
    return out


def write(path: Path, rows: list[dict]):
    cols = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def fmt(x, d=3):
    return "n/a" if x is None or x != x else f"{x:.{d}f}"


def load_protocol(a, root: Path, lk: dict, population: list[str]):
    """The references, the frozen policy and the jointly eligible population (None when there is nothing to score)."""
    policy = None
    refs, protocol = {}, {"total_validation_mentions": len(population), "eligible_rule": "validity != invalid and status in " + str(USABLE)}
    for name, home in (("opus", a.ref_opus), ("grok", a.ref_grok)):
        if not home:
            continue
        rows, prov = io.reference(Path(home), "validation")
        if {r["mention_id"] for r in rows} != set(population):
            raise SystemExit(f"{name}: reference does not hold exactly the validation population")
        ok, why = eligibility(rows)
        refs[name] = {"rows": {r["mention_id"]: r for r in rows}, "ok": ok, "provenance": prov,
                      "policy_v1": all("primary_eligible" in r for r in rows)}
        protocol[f"covered_by_{name}"] = len(rows)
        protocol[f"excluded_{name}"] = dict(why)
    scored = None
    if len(refs) == 2:
        if all(refs[n]["policy_v1"] for n in REFS):
            protocol["eligible_rule"] = "reference-policy-v1: reference_status == assigned in both references"
            fp = Path(a.policy) if a.policy else HERE / "reports" / "evaluation_policy_frozen.json"
            if not fp.exists():
                raise SystemExit(f"{fp} is missing: freeze the evaluation policy before scoring (freeze_evaluation_policy.py)")
            policy = json.loads(fp.read_text())
            for n in REFS:
                if policy["references"][n]["reference_sha256"] != refs[n]["provenance"]["reference_sha256"]:
                    raise SystemExit(f"{n}: the reference differs from the one the frozen policy was written for")
            if policy["mention_ids_sha256"] != lk["mention_ids_sha256"]:
                raise SystemExit("the frozen policy is for another mention population")
            protocol["frozen_policy"] = {"file": str(fp), "policy_sha256": policy["policy_sha256"], "frozen_at": policy["frozen_at"],
                                         "sufficient": policy["sufficient"], "criteria": policy["sufficiency_criteria"]}
            if not policy["sufficient"]:
                protocol["scores_published"] = False
                protocol["blocker"] = "reference coverage below the frozen sufficiency criteria; no score is published"
        scored = [i for i in population if all(refs[n]["ok"][i] for n in REFS)]
        protocol["jointly_eligible_evaluation_denominator"] = len(scored)
        protocol["excluded_jointly"] = len(population) - len(scored)
        protocol["joint_coverage"] = len(scored) / len(population)
        if policy:
            assert hashlib.sha256("\n".join(sorted(scored)).encode()).hexdigest() == policy["observed_populations"]["primary"]["mention_ids_sha256"], \
                "the common population differs from the frozen one"
            if not policy["sufficient"]:
                scored = None
    return refs, protocol, policy, scored


def scoring_context(refs: dict, policy, population: list[str], scored: list[str]) -> dict:
    gold_full = {n: {i: refs[n]["rows"][i]["reference_event_id"] for i in population if refs[n]["rows"][i]["reference_event_id"]} for n in REFS}
    lenient = {n: [i for i in population if refs[n]["rows"][i].get("lenient_eligible")] for n in REFS} if policy else None
    return {"gold_full": gold_full, "gold": {n: {i: gold_full[n][i] for i in scored} for n in REFS},
            "lenient_joint": sorted(set(lenient["opus"]) & set(lenient["grok"])) if policy else None,
            "own": {n: [i for i in population if refs[n]["ok"][i]] for n in REFS},
            "judged": {n: judged_pairs(Path(refs[n]["provenance"]["reference_home"]) if policy else None) for n in REFS}}


def score_row(row: dict, pred: dict, ctx: dict, population: list[str], scored: list[str], policy) -> None:
    """B3 against each reference on the common eligible mentions, plus the supplementary (lenient, own, judged-pair) columns."""
    row["n_evaluated_mentions"] = len(scored)
    for n in REFS:
        b = evaluate.bcubed_projected(pred, ctx["gold"][n], scored, population)
        row[f"B3_precision_{n}"], row[f"B3_recall_{n}"], row[f"B3_F1_{n}"] = b["b3_precision"], b["b3_recall"], b["b3_f1"]
    row["B3_F1_mean"] = (row["B3_F1_opus"] + row["B3_F1_grok"]) / 2
    if policy:
        for n in REFS:
            o = evaluate.bcubed_projected(pred, ctx["gold_full"][n], ctx["own"][n], population)
            row[f"own_B3_F1_{n}"], row[f"own_n_evaluated_{n}"] = o["b3_f1"], o["eligible"]
            l = evaluate.bcubed_projected(pred, ctx["gold_full"][n], ctx["lenient_joint"], population)
            row[f"lenient_B3_F1_{n}"] = l["b3_f1"]
            pp = pair_scores(pred, ctx["judged"][n])
            row[f"judged_pair_precision_{n}"], row[f"judged_pair_recall_{n}"], row[f"judged_pair_F1_{n}"] = pp
        row["lenient_B3_F1_mean"] = (row["lenient_B3_F1_opus"] + row["lenient_B3_F1_grok"]) / 2
        row["lenient_n_evaluated_mentions"] = len(ctx["lenient_joint"])


def series_row(label: str, m: dict, pred: dict, population: list[str]) -> dict:
    """Operational columns of one run of a series, all read from its manifest (nothing is recomputed)."""
    j, st = m.get("judge") or {}, m.get("stats") or {}
    bjs = [st["batch_judge"]] if "batch_judge" in st else [st[k]["batch_judge"] for k in ("stage1", "stage2") if k in st]
    inp, out = j.get("input_tokens", 0), j.get("output_tokens", 0)
    emb, git, c = m.get("embedding") or {}, m.get("git") or {}, m["config"]
    return {"label": label, "method": m["method"], "run_id": m["run_id"], "experiment_id": m.get("experiment_id"),
            "status": "completed" if set(pred) == set(population) and m["assignment_coverage"] == 1 else "incomplete_assignments",
            "n_mentions": m["n_mentions"], "assignment_coverage": m["assignment_coverage"], "n_clusters": m["clusters"],
            "singleton_clusters": m["singleton_clusters"], "unresolved": json.dumps(m["unresolved"]),
            "reconciliation_complete": m.get("reconciliation_complete"),
            "total_seconds": m["total_seconds"], "clustering_seconds": m["seconds"], "embedding_seconds": emb.get("seconds"),
            "embedding_cache_hit": emb.get("cache_hit"), "embedding_cold_seconds": emb.get("original_seconds"),
            "llm_seconds_total": j.get("llm_seconds_total", 0.0), "workers": c.get("workers"),
            "logical_batches": sum(b["logical_batches"] for b in bjs) if bjs else 0,
            "llm_logical_judgments": j.get("logical_judgments", 0), "llm_api_requests": j.get("calls", 0),
            "llm_cache_hits": j.get("cached", 0), "llm_retries": j.get("retries", 0),
            "llm_repair_requests": sum(b["repairs"] for b in bjs) if bjs else 0,
            "llm_invalid_answers": sum(b["invalid_answers"] for b in bjs) if bjs else 0,
            "llm_splits": sum(b["splits"] for b in bjs) if bjs else 0,
            "input_tokens": inp, "output_tokens": out, "cost_incremental_usd": j.get("usd", 0.0),
            "cost_equivalent_uncached_usd": j.get("standalone_usd", 0.0),
            "cost_published_price_usd": (inp * PUBLISHED["published"]["input"] + out * PUBLISHED["published"]["output"]) / 1e6,
            "config": json.dumps(c, sort_keys=True), "git_commit": git.get("commit"), "git_dirty": git.get("dirty"),
            "git_status_sha256": git.get("status_sha256"), "source_sha256": m["source_sha256"], "judge_model": (m.get("judge_model") or {}).get("model"),
            "prompt_version": m.get("prompt_version"), "representation_version": m.get("representation_version"), "encoder": m.get("checkpoint"),
            "mention_ids_sha256": m["mention_ids_sha256"], "assignments_sha256": m["outputs"]["assignments.parquet"]["sha256"],
            "seed": m.get("seed"), **diagnostics(st)}


def diagnostics(st: dict) -> dict:
    """Algorithm-level counts from the manifest: pair routing and merging (M3) or local clusters and reconciliation (M1)."""
    if "pairs" in st:
        r, rel, mg = st["routes"], st["relations"], st["merges"]
        return {"pairs": st["pairs"], "pairs_high": r["HIGH"], "pairs_uncertain": r["UNCERTAIN"], "pairs_low": r["LOW"],
                "rel_same": rel["SAME_EVENT"], "rel_related": rel["RELATED_EVENT"], "rel_different": rel["DIFFERENT_EVENT"],
                "rel_uncertain": rel["UNCERTAIN"], "cannot_links": st["cannot_link"], "unresolved_pairs": st["unresolved_pairs"],
                "merges_same": mg["same_merged"], "merges_high": mg["high_merged"], "merges_rejected_cannot_link": mg["rejected_cannot_link"]}
    out = {}
    if "routing" in st:                                   # Hybrid V2: what went to the LLM
        r = st["routing"]
        out = {"routed_mentions": r["routed_mentions"], "routed_share": r["routed_share"], "initial_clusters": r["initial_clusters"],
               "affected_clusters": r["affected_clusters"], "unaffected_clusters": r["unaffected_clusters"],
               "uncertain_pairs": r["uncertain_pairs"], "uncertain_pairs_inside_one_cluster": r["uncertain_pairs_inside_one_cluster"]}
    if "stage1" in st:
        s1, s2 = st["stage1"], st["stage2"]
        out |= {"local_clusters": s1["local_clusters"], "local_singletons": s1["singleton_local_clusters"],
                "stage2_windows": s2["windows"], "stage2_merged_local_clusters": s2["merged_local_clusters"]}
    return out
    return {}


def series_report(a, root: Path, M: list[dict], lk: dict, population: list[str], out: Path) -> dict:
    """Quality and efficiency of every run under <root>/runs, scored with the frozen policy. No run is selected or ranked."""
    refs, protocol, policy, scored = load_protocol(a, root, lk, population)
    if not (scored and policy):
        raise SystemExit("series scoring needs both reference-policy-v1 references and a sufficient frozen policy")
    ctx = scoring_context(refs, policy, population, scored)
    rows, order = [], {r["label"]: n for n, r in enumerate(json.loads((root / "experiment.json").read_text())["runs"])}
    for cur in sorted((root / "runs").glob("*/CURRENT.json")):
        _, m = io.current(cur.parent)
        if m["mention_ids_sha256"] != lk["mention_ids_sha256"] or m.get("smoke_limit"):
            raise SystemExit(f"{cur.parent.name} was not made on the full frozen population")
        P = pd.read_parquet(io.current(cur.parent)[0] / "assignments.parquet")
        pred = dict(zip(P["mention_id"], P["cluster_id"]))
        row = series_row(cur.parent.name, m, pred, population)
        if row["status"] == "completed":
            score_row(row, pred, ctx, population, scored, policy)
            b = evaluate.bcubed_projected(pred, ctx["gold"]["opus"], scored, population)
            row |= {"n_pred_clusters_on_evaluated": b["n_pred_clusters"], "n_pred_singletons_on_evaluated": b["pred_singletons"]}
        rows.append(row)
    rows.sort(key=lambda r: order.get(r["label"], 99))
    for r in rows:                       # optional W&B (WANDB_MODE=offline|online): hashes and numbers only, no text, no annotations
        ident = {k: r[k] for k in ("label", "method", "run_id", "experiment_id", "mention_ids_sha256", "assignments_sha256", "git_commit",
                                   "judge_model", "prompt_version", "representation_version", "encoder", "seed")}
        with track.record(r["method"], "evaluate", ident | {"partition": "validation"}, r["experiment_id"] or "series") as w:
            if w:
                w.log(track.flat({k: v for k, v in r.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}))
    agree = evaluate._b3(ctx["gold"]["opus"], ctx["gold"]["grok"], sorted(scored))
    protocol["opus_vs_grok_agreement"] = {
        "population": "mentions primary-eligible in both references", "n_mentions": len(scored),
        "B3_precision_opus_as_prediction": agree["b3_precision"], "B3_recall_opus_as_prediction": agree["b3_recall"],
        "B3_F1": agree["b3_f1"], "opus_events": agree["n_pred_clusters"], "grok_events": agree["n_events"],
        "note": "B3 F1 is symmetric; precision and recall swap if the roles are exchanged. Neither reference is merged into the other."}
    protocol["reference_coverage"] = {"population": len(population), "common_eligible": len(scored), "common_coverage": len(scored) / len(population),
                                      **{f"{n}_primary_eligible": len(ctx["own"][n]) for n in REFS}}
    protocol["incomplete_runs_not_scored"] = [r["label"] for r in rows if r["status"] != "completed"]
    protocol["runs_without_full_reconciliation"] = [r["label"] for r in rows if r["reconciliation_complete"] is False]
    protocol["runs_with_unresolved_items"] = [r["label"] for r in rows if any((json.loads(r["unresolved"]) or {}).values())]
    out.mkdir(parents=True, exist_ok=True)
    write(out / "comparison.csv", rows)
    (out / "comparison.json").write_text(json.dumps({"protocol": protocol, "runs": rows}, indent=1, default=str))
    f = lambda x, d=3: fmt(x, d)  # noqa: E731
    q = ["| Method | Run | Evaluated | Clusters (all / on evaluated) | Singletons (all / on evaluated) | Opus P | Opus R | Opus F1 | Grok P | Grok R | Grok F1 |",
         "|" + "---|" * 11]
    e = ["| Run | Total s | Embedding s (cold; cache hit) | LLM s (sum of requests) | Workers | Logical batches | API requests | Repairs | Retries | "
         "Invalid answers | Cache hits | Input tokens | Output tokens | Incremental cost | Equivalent uncached | Unresolved | Reconciliation complete |", "|" + "---|" * 17]
    for r in rows:
        if r["status"] != "completed":
            q.append(f"| {r['method']} | {r['label']} | INCOMPLETE |" + " |" * 8)
            continue
        q.append(f"| {r['method']} | {r['label']} | {r['n_evaluated_mentions']} | {r['n_clusters']} / {r['n_pred_clusters_on_evaluated']} | "
                 f"{r['singleton_clusters']} / {r['n_pred_singletons_on_evaluated']} | {f(r['B3_precision_opus'])} | {f(r['B3_recall_opus'])} | "
                 f"{f(r['B3_F1_opus'])} | {f(r['B3_precision_grok'])} | {f(r['B3_recall_grok'])} | {f(r['B3_F1_grok'])} |")
    for r in rows:
        emb = "n/a" if r["embedding_cache_hit"] is None else f"{f(r['embedding_cold_seconds'], 1)}; {'cache hit' if r['embedding_cache_hit'] else 'cold'}"
        e.append(f"| {r['label']} | {f(r['total_seconds'], 1)} | {emb} | {f(r['llm_seconds_total'], 1)} | {r['workers'] or '-'} | "
                 f"{r['logical_batches']} | {r['llm_api_requests']} | {r['llm_repair_requests']} | {r['llm_retries']} | {r['llm_invalid_answers']} | {r['llm_cache_hits']} | "
                 f"{r['input_tokens']} | {r['output_tokens']} | ${f(r['cost_incremental_usd'], 4)} | ${f(r['cost_equivalent_uncached_usd'], 4)} | "
                 f"{r['unresolved']} | {r['reconciliation_complete'] if r['reconciliation_complete'] is not None else 'n/a'} |")
    d = ["| Run | Candidate pairs | HIGH / UNCERTAIN / LOW | SAME / RELATED / DIFFERENT / UNCERTAIN | Cannot-links | Unresolved pairs | Merges (LLM SAME / HIGH) | Merges refused by cannot-link |",
         "|" + "---|" * 8]
    for r in rows:
        if "pairs" in r and r["pairs"] == r["pairs"]:
            d.append(f"| {r['label']} | {r['pairs']} | {r['pairs_high']} / {r['pairs_uncertain']} / {r['pairs_low']} | {r['rel_same']} / {r['rel_related']} / "
                     f"{r['rel_different']} / {r['rel_uncertain']} | {r['cannot_links']} | {r['unresolved_pairs']} | {r['merges_same']} / {r['merges_high']} | "
                     f"{r['merges_rejected_cannot_link']} |")
    v = ["| Run | Mentions routed to the LLM | Initial BGE clusters | Affected / unaffected | Uncertain pairs (inside one cluster) | Local clusters | Merged by reconciliation |",
         "|" + "---|" * 7]
    for r in rows:
        if r.get("routed_mentions") == r.get("routed_mentions") and r.get("routed_mentions") is not None:
            v.append(f"| {r['label']} | {r['routed_mentions']} ({r['routed_share']:.1%}) | {r['initial_clusters']} | {r['affected_clusters']} / "
                     f"{r['unaffected_clusters']} | {r['uncertain_pairs']} ({r['uncertain_pairs_inside_one_cluster']}) | {r['local_clusters']} | "
                     f"{r['stage2_merged_local_clusters']} |")
    ag = protocol["opus_vs_grok_agreement"]
    (out / "tables.md").write_text("\n".join(["## Clustering quality (B3, common eligible mentions of both references)", "", *q, "",
        f"Opus vs Grok on the same {ag['n_mentions']} mentions: B3 P {f(ag['B3_precision_opus_as_prediction'])} / R {f(ag['B3_recall_opus_as_prediction'])} / F1 {f(ag['B3_F1'])}.",
        "", "## Computational efficiency", "", *e, "", "## Pair-based Hybrid (V1, archived) diagnostics", "", *d, "",
                                         "## Cluster-level Hybrid (V2) routing", "", *v, ""]))
    return {"runs": len(rows), "scored": len(rows) - len(protocol["incomplete_runs_not_scored"]), "out": str(out)}


def main(argv=None):
    global USABLE
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--root", default=str(HERE))
    ap.add_argument("--ref-opus")
    ap.add_argument("--ref-grok")
    ap.add_argument("--articles")
    ap.add_argument("--min-coverage", type=int)
    ap.add_argument("--out")
    ap.add_argument("--series", action="store_true", help="score the runs under <root>/runs of a series (root = its directory)")
    ap.add_argument("--policy", help="frozen evaluation policy (default reports/evaluation_policy_frozen.json)")
    ap.add_argument("--usable", default=",".join(USABLE),
                    help="reference statuses that make a mention eligible (the published dual-reference export uses 'silver')")
    a = ap.parse_args(argv)
    USABLE = tuple(a.usable.split(","))
    root = Path(a.root)
    out = Path(a.out) if a.out else root / "reports"
    if not a.series:
        out.mkdir(parents=True, exist_ok=True)
    M, lk = io.mentions(Path(a.data) / "events" / "identity_v2", "validation")
    population = sorted(m["mention_id"] for m in M)
    article = {m["mention_id"]: m["article_id"] for m in M}
    assert len(population) == 663 and len(set(article.values())) == 402, "frozen validation population changed"

    if a.series:
        return series_report(a, root, M, lk, population, Path(a.out) if a.out else root / "reports")
    allruns = [(x, operational(x[0], x[1], x[2], x[3], x[4], population)) for x in runs(root)]
    for (method, name, m, pred, _), row in allruns:
        if m["mention_ids_sha256"] != lk["mention_ids_sha256"]:
            raise SystemExit(f"{method}/{name} was made on another population")
        if set(pred) != set(population):
            row["status"] = "incomplete_assignments"

    refs, protocol, policy, scored = load_protocol(a, root, lk, population)
    if scored:
        ctx = scoring_context(refs, policy, population, scored)
        gold = ctx["gold"]
        incomplete = []
        for (method, name, m, pred, _), row in allruns:
            if row["status"] != "completed":
                incomplete.append(f"{method}/{name}")
                continue
            score_row(row, pred, ctx, population, scored, policy)
        protocol["incomplete_runs_not_scored"] = incomplete
        protocol["runs_total"] = len(allruns)
        protocol["runs_scored"] = len(allruns) - len(incomplete)
        if policy:
            protocol["selection_bias"] = selection_bias(M, scored, refs)
    flat = [r for _, r in allruns]
    protocol["reference_provenance"] = {n: refs[n]["provenance"] for n in refs}
    (out / "evaluation_protocol_and_coverage.json").write_text(json.dumps(protocol, indent=1, default=str))
    write(out / "validation_all_runs.csv", flat)

    def best(method, key=None):
        c = [r for r in flat if r["method"] == method and r["status"] == "completed" and (key is None or r["configuration"] == key)]
        if scored and c:
            return max(sorted(c, key=lambda r: r["configuration"]), key=lambda r: r["B3_F1_mean"])
        return None if scored else (c[0] if len(c) == 1 else None)

    summary = []
    best_h = best("bge_hybrid") if scored else None
    for label, r in (("full_llm", best("full_llm")), ("bge", best("bge"))):
        if r:
            summary.append({**r, "method": label, "configuration": r["configuration"],
                            "selected": "best by B3_F1_mean" if scored and label == "bge" else ""})
    for level in HYBRID_ORDER:
        r = best("bge_hybrid", level)
        if r:
            summary.append({**r, "selected": "best by B3_F1_mean" if best_h and r["configuration"] == best_h["configuration"] else ""})
    cols = ["method", "configuration", "selected", "B3_precision_opus", "B3_recall_opus", "B3_F1_opus", "B3_precision_grok", "B3_recall_grok",
            "B3_F1_grok", "B3_F1_mean", "n_evaluated_mentions", "lenient_B3_F1_mean", "own_B3_F1_opus", "own_B3_F1_grok",
            "judged_pair_precision_opus", "judged_pair_recall_opus", "judged_pair_F1_opus", "judged_pair_precision_grok",
            "judged_pair_recall_grok", "judged_pair_F1_grok", "n_clusters", "prediction_coverage", "llm_calls", "llm_routing_rate",
            "cost_usd", "runtime_seconds"]
    with (out / "validation_summary.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(summary)
    if scored:
        hyb = best("bge_hybrid")
        protocol["best_bge"] = best("bge")["configuration"] if best("bge") else None
        protocol["best_bge_hybrid"] = hyb["configuration"] if hyb else None

    lines = ["# Validation baselines: full_llm, bge, bge_hybrid", "",
             "Scores below are measured against two LLM-generated reference annotations (Opus and Grok), not independently verified "
             "ground truth. B3 uses the jointly eligible mentions only.", ""]
    if scored:
        fp = protocol.get("frozen_policy")
        lines += [f"Evaluation denominator: **{len(scored)} of {len(population)}** validation mentions "
                  f"({len(scored) / len(population):.1%}), identical for every run. Each reference is an independent, partial reference "
                  "partition built by `event_identity.refbuild` (reference-policy-v1): only mentions whose event is fully supported by "
                  "that annotator's own judged pairs are eligible; mentions in components with a contradiction, invalid mentions and "
                  "boundary-uncertain mentions are excluded, never scored as singletons.", ""]
        if fp:
            lines += [f"Frozen before scoring: policy `{fp['policy_sha256'][:12]}…` ({fp['frozen_at']}). "
                      "The excluded mentions are concentrated in the largest events (no eligible event has more than 9 mentions): "
                      "B3 here does not measure behaviour on large events; `judged_pair_*` columns in the CSV cover them.", ""]
        lines += ["| Method | Configuration | Selected | B3 Precision (Opus) | B3 Recall (Opus) | B3 F1 (Opus) | B3 Precision (Grok) | B3 Recall (Grok) | "
                  "B3 F1 (Grok) | B3 F1 (mean) | Clusters | LLM calls | Routing rate | Cost (USD) | Runtime (s) |", "|" + "---|" * 15]
        for r in summary:
            lines.append(f"| {r['method']} | {r['configuration']} | {r.get('selected', '')} | {fmt(r.get('B3_precision_opus'))} | {fmt(r.get('B3_recall_opus'))} | "
                         f"{fmt(r.get('B3_F1_opus'))} | {fmt(r.get('B3_precision_grok'))} | {fmt(r.get('B3_recall_grok'))} | "
                         f"{fmt(r.get('B3_F1_grok'))} | {fmt(r.get('B3_F1_mean'))} | {r['n_clusters']} | {r['llm_calls']} | "
                         f"{fmt(r.get('llm_routing_rate'))} | {fmt(r['cost_usd'])} | {fmt(r['runtime_seconds'], 1)} |")
        lines += ["", f"All {protocol.get('runs_scored', len(flat))} of {protocol.get('runs_total', len(flat))} completed runs are scored in "
                  "`validation_all_runs.csv` (every bge and bge_hybrid configuration is kept)."]
    elif protocol.get("blocker"):
        lines += [f"**No score is published: {protocol['blocker']}.** See evaluation_protocol_and_coverage.json.", ""]
    else:
        lines += ["Reference scores are not available yet: no validation reference has been published for both annotators. "
                  "The table shows operational measurements only.", "",
                  "| Method | Configuration | Clusters | Prediction coverage | LLM calls | Routing rate | Cost (USD) | Runtime (s) |", "|" + "---|" * 8]
        for r in summary:
            lines.append(f"| {r['method']} | {r['configuration']} | {r['n_clusters']} | {fmt(r['prediction_coverage'])} | {r['llm_calls']} | "
                         f"{fmt(r.get('llm_routing_rate'))} | {fmt(r['cost_usd'], 4)} | {fmt(r['runtime_seconds'], 1)} |")
        lines += ["", "For `bge` the best configuration cannot be named before scoring; see validation_all_runs.csv for all 114."]
    lines += ["", "Cost is the incremental recorded cost at list prices ($1.50 / $7.50 per 1M input / output tokens, the budget guard's "
              "assumption); see validation_all_runs.csv for standalone cost and a recomputation at $0.75 / $3.75."]
    (out / "validation_summary.md").write_text("\n".join(lines) + "\n")

    if scored and a.articles:
        if a.min_coverage is None:
            raise SystemExit("--min-coverage must be fixed before the article-level report")
        meta = {r["article_id"]: r for r in csv.DictReader(open(a.articles))}
        group = {x: ("insufficient_coverage" if x not in meta or int(meta[x]["covered_pairs"]) < a.min_coverage
                     else "disagreement" if int(meta[x]["disagreements"]) > 0 else "agreement") for x in set(article.values())}
        per_art, groups = [], []
        for r in summary:
            pred = next(x[3] for x in (y[0] for y in allruns) if x[0] == r["method"] and x[1] == r["configuration"])
            pm = {n: per_mention({i: pred[i] for i in scored}, gold[n], scored) for n in REFS}
            agg = defaultdict(lambda: {n: [] for n in REFS})
            arts = defaultdict(lambda: defaultdict(list))
            for x in sorted({article[i] for i in scored}):
                ids = [i for i in scored if article[i] == x]
                row = {"method": r["method"], "configuration": r["configuration"], "article_id": x, "group": group[x], "n_mentions": len(ids),
                       "covered_pairs": meta.get(x, {}).get("covered_pairs"), "disagreements": meta.get(x, {}).get("disagreements")}
                for n in REFS:
                    p = sum(pm[n][i][0] for i in ids) / len(ids)
                    q = sum(pm[n][i][1] for i in ids) / len(ids)
                    row |= {f"B3_precision_{n}": p, f"B3_recall_{n}": q, f"B3_F1_{n}": f1(p, q)}
                    agg[group[x]][n] += [pm[n][i] for i in ids]
                    arts[group[x]][n].append(f1(p, q))
                per_art.append(row)
            for g in ("agreement", "disagreement", "insufficient_coverage"):
                row = {"method": r["method"], "configuration": r["configuration"], "group": g, "min_coverage": a.min_coverage,
                       "n_articles": sum(v == g for v in group.values() if True), "n_articles_evaluated": len(arts[g][REFS[0]]),
                       "n_mentions": len(agg[g][REFS[0]])}
                for n in REFS:
                    ms = agg[g][n]
                    if ms:
                        p, q = sum(x[0] for x in ms) / len(ms), sum(x[1] for x in ms) / len(ms)
                        row |= {f"B3_F1_{n}_mention_level": f1(p, q), f"B3_F1_{n}_article_macro": sum(arts[g][n]) / len(arts[g][n])}
                groups.append(row)
        write(out / "per_article_metrics.csv", per_art)
        write(out / "article_group_metrics.csv", groups)
    return {"summary_rows": len(summary), "runs": len(flat), "evaluated": scored is not None}


if __name__ == "__main__":
    print(json.dumps(main(), indent=1))
