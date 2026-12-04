"""Label-free routing analysis of Hybrid V2: how many mentions the LLM would receive, per reject_lo. Reads no reference, calls no LLM.
Compares the original whole-cluster routing with the selective mention routing (design revision 2026-12-02) and estimates the
workload from the measured tokens and costs of the Full LLM run on the same population (an estimate, not a measurement; the
confirmation round of the selective design is listed separately as an upper bound).

    uv run --no-sync python experiments/validation_baselines/scripts/routing_analysis.py --data ../../data/dev
Uses the cached validation vectors (written by the BGE run) and the BGE configuration of the series (M2)."""
import argparse
import json
from pathlib import Path

import pandas as pd

from trade_risk_event_clustering import encoder, mention, represent
from trade_risk_event_clustering_model import io
from trade_risk_event_clustering.methods import hybrid_clusters

from trade_risk_event_clustering_model.paths import LEGACY_EXPERIMENTS
HERE = LEGACY_EXPERIMENTS / "validation_baselines"
SERIES = HERE / "policy_validation_v1"


def per_unit():
    """Measured Full LLM batch run on the same 663 mentions (standalone = equivalent uncached cost): stage 1 per mention, stage 2 per local cluster."""
    runs = sorted((SERIES / "runs" / "m1_llm_batch" / "runs").glob("*/manifest.json"))
    m = json.loads(runs[-1].read_text())
    st, j = m["stats"], m["judge"]
    s2 = st["stage2"]["batch_judge"]
    s1_usd = j["standalone_usd"] - s2["usd"]
    n, lc = m["n_mentions"], st["stage1"]["local_clusters"]
    return {"stage1_usd_per_mention": s1_usd / n, "stage2_usd_per_local_cluster": s2["usd"] / lc, "local_clusters_per_mention": lc / n,
            "stage2_input_tokens_per_local_cluster": s2["input_tokens"] / lc, "full_llm_standalone_usd": j["standalone_usd"],
            "source_run": m["run_id"], "batch": st["stage1"]["requests_logical_batches"]}


def workload(u, mentions, reps, batch=40):
    lc = mentions * u["local_clusters_per_mention"]
    main = mentions * u["stage1_usd_per_mention"] + lc * u["stage2_usd_per_local_cluster"]
    conf = reps * u["stage1_usd_per_mention"] + reps * u["local_clusters_per_mention"] * u["stage2_usd_per_local_cluster"]
    return {"stage1_batches": -(-mentions // batch), "stage2_requests": 1 if mentions > 1 else 0, "est_usd": round(main, 4),
            "est_input_tokens_stage2": round(lc * u["stage2_input_tokens_per_local_cluster"]),
            "confirmation_upper_bound": {"representatives": reps, "stage1_batches": -(-reps // batch), "est_usd": round(conf, 4)}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    a = ap.parse_args()
    M, _ = io.mentions(Path(a.data) / "events" / "identity_v2", "validation")
    N = mention.validate(M)
    bge = json.loads((SERIES / "configs" / "m2_bge.json").read_text())
    X = represent.vectors(None, N, bge["variant"], encoder.fingerprint(None), HERE / "artifacts" / "vector_cache")
    u = per_unit()
    out = {"population": len(N), "bge_config": bge, "k": 10, "accept_hi": 0.85, "unit_costs_from_full_llm": u, "configs": {}}
    for name, lo in (("A", 0.65), ("B", 0.70), ("C", 0.75)):
        row = {"reject_lo": lo}
        for mode in ("cluster", "mention"):
            r = hybrid_clusters.route(N, X, {**hybrid_clusters.DEFAULTS, **bge, "reject_lo": lo, "accept_hi": 0.85, "routing": mode})
            n = len(r["routed"])
            ids = {m["mention_id"] for m in r["routed"]}
            touched = {r["initial"][i] for i in ids}
            sizes = pd.Series(list(r["initial"].values())).value_counts()
            reps = int(sum(min(int(sizes[c]), hybrid_clusters.DEFAULTS["rep_n"]) for c in touched))
            row[mode] = {"uncertain_pairs": r["uncertain_pairs"], "uncertain_pairs_inside_one_cluster": r["uncertain_pairs_inside_one_cluster"],
                         "uncertain_pairs_across_clusters": r["uncertain_pairs"] - r["uncertain_pairs_inside_one_cluster"],
                         "cluster_pairs_joined_by_uncertain_pairs": r["cross_cluster_cluster_pairs"],
                         "routed_mentions": n, "routed_share": n / len(N), "not_routed_mentions": len(N) - n,
                         "initial_clusters": r["initial_clusters"], "clusters_with_routed_mentions": len(touched),
                         **workload(u, n, reps if mode == "mention" else 0)}
        out["configs"][name] = row
    (SERIES / "reports" / "v2_selective_routing_analysis.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
