"""Freeze the validation evaluation policy BEFORE any model is scored against the new references.

Reads only the two published references (never a prediction or a score), computes the eligible populations they define and the
sufficiency decision, and writes reports/evaluation_policy_frozen.json plus its SHA-256. evaluate_validation.py refuses to score
if the references it loads differ from the ones recorded here, or if this file is missing.

    uv run --no-sync python experiments/validation_baselines/evaluation/freeze_evaluation_policy.py --data ../../data/dev \
        --ref-opus HOME --ref-grok HOME
"""
import argparse
import hashlib
import json
import time
from pathlib import Path

import pandas as pd

from trade_risk_event_clustering_model import io

from trade_risk_event_clustering_model.paths import LEGACY_EXPERIMENTS
HERE = LEGACY_EXPERIMENTS / "validation_baselines"
CRITERIA = {"min_joint_primary_coverage": 0.50, "min_multi_mention_events_per_reference": 30,
            "note": "fixed after the reference populations were counted and before any prediction was scored"}


def populations(refs: dict, population: list[str]) -> dict:
    out = {}
    for name, flag in (("primary", "primary_eligible"), ("lenient", "lenient_eligible")):
        ok = [i for i in population if all(refs[n][i][flag] for n in refs)]
        rows = {}
        for n in refs:
            ev = pd.Series({i: refs[n][i]["reference_event_id"] for i in ok}).value_counts()
            rows[n] = {"events": int(len(ev)), "multi_mention_events": int((ev > 1).sum()), "largest_event": int(ev.max())}
        out[name] = {"mentions": len(ok), "coverage": len(ok) / len(population), "mention_ids_sha256": hashlib.sha256("\n".join(sorted(ok)).encode()).hexdigest(),
                     "per_reference_after_projection": rows}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--ref-opus", required=True)
    ap.add_argument("--ref-grok", required=True)
    ap.add_argument("--out", default=str(HERE / "reports" / "evaluation_policy_frozen.json"))
    a = ap.parse_args(argv)
    M, lk = io.mentions(Path(a.data) / "events" / "identity_v2", "validation")
    population = sorted(m["mention_id"] for m in M)
    refs, prov = {}, {}
    for n, home in (("opus", a.ref_opus), ("grok", a.ref_grok)):
        rows, p = io.reference(Path(home), "validation")
        if not all("primary_eligible" in r for r in rows) or {r["mention_id"] for r in rows} != set(population):
            raise SystemExit(f"{n}: not a reference-policy-v1 reference over the frozen validation population")
        refs[n] = {r["mention_id"]: r for r in rows}
        prov[n] = {k: p[k] for k in ("reference_version", "reference_run", "reference_sha256", "reference_policy_sha256",
                                      "reference_input_fingerprint", "reference_plan_sha256", "guideline")}
    pops = populations(refs, population)
    ok = (pops["primary"]["coverage"] >= CRITERIA["min_joint_primary_coverage"]
          and all(v["multi_mention_events"] >= CRITERIA["min_multi_mention_events_per_reference"]
                  for v in pops["primary"]["per_reference_after_projection"].values()))
    policy = {
        "version": "validation-evaluation-policy-v1", "frozen_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "frozen_before_any_new_reference_score": True, "partition": "validation", "mentions": len(population),
        "mention_ids_sha256": lk["mention_ids_sha256"], "references": prov,
        "eligibility": {"primary": "reference_status == assigned in BOTH references (reference-policy-v1 primary_eligible)",
                        "sensitivity_lenient": "adds assigned_boundary_uncertain",
                        "own_population": "each reference on the mentions primary-eligible in that reference alone (supplementary)",
                        "not_an_eligibility_criterion": "agreement between Opus and Grok",
                        "unresolved_and_excluded": "dropped from scoring; never singletons or negatives"},
        "population_rule": "both predicted and reference clusters are projected onto the same eligible mentions; predictions must cover "
                           "all 663 mentions or the run is reported incomplete",
        "metrics": "B3 precision and recall averaged per mention; F1 from the averaged values; B3_F1_mean = (opus + grok) / 2",
        "selection": "best bge and best bge_hybrid = max B3_F1_mean on the primary common population; ties by configuration name",
        "supplementary": ["lenient common population", "each reference on its own population",
                          "judged-pair precision/recall/F1 over direct must/cannot constraints (includes mentions in unresolved components)"],
        "event_type": "all mentions are policy by construction (policy-input-v1); no Disruption mention exists, so no per-type scores",
        "sufficiency_criteria": CRITERIA, "observed_populations": pops, "sufficient": bool(ok)}
    blob = json.dumps(policy, sort_keys=True, default=str)
    policy["policy_sha256"] = hashlib.sha256(blob.encode()).hexdigest()
    out = Path(a.out)
    if out.exists():
        raise SystemExit(f"{out} exists: a frozen policy is never overwritten; use another --out for a new version")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(policy, indent=1, default=str) + "\n")
    return policy


if __name__ == "__main__":
    p = main()
    print(json.dumps({k: p[k] for k in ("policy_sha256", "sufficient", "observed_populations")}, indent=1))
