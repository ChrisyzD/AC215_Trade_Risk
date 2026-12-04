"""Verify the frozen validation input and the published Opus/Grok references BEFORE any run (reads no prediction, no score).

    uv run --no-sync python experiments/validation_baselines/scripts/verify_inputs.py --data ../../data/dev --ref-opus HOME --ref-grok HOME

Checks: mention count and hash against experiment.json, both references hold exactly the validation population (ids align), every
eligible mention has one event id, the eligible populations of the two references and their overlap, and the frozen evaluation
policy (reference hashes, joint population hash). Nothing is regenerated or repaired. Writes policy_validation_v1/inputs_verified.json."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from trade_risk_event_clustering_model import io

from trade_risk_event_clustering_model.paths import LEGACY_EXPERIMENTS
HERE = LEGACY_EXPERIMENTS / "validation_baselines"
SERIES = HERE / "policy_validation_v1"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--ref-opus", required=True)
    ap.add_argument("--ref-grok", required=True)
    a = ap.parse_args(argv)
    exp = json.loads((SERIES / "experiment.json").read_text())
    M, lk = io.mentions(Path(a.data) / "events" / "identity_v2", "validation")
    ids = {m["mention_id"] for m in M}
    frozen = exp["frozen_inputs"]
    out = {"partition": "validation", "mentions": len(M), "articles": len({m["article_id"] for m in M}),
           "mention_ids_sha256": lk["mention_ids_sha256"], "mentions_run": lk["mentions_run"], "passages_run": lk["passages_run"],
           "event_types": "policy only (policy-input-v1); no Disruption mention in this population", "checks": {}}
    ok = out["checks"]
    ok["mention_count_is_663"] = len(M) == frozen["mentions"]
    ok["article_count_is_402"] = out["articles"] == frozen["articles"]
    ok["mention_hash_matches_frozen"] = lk["mention_ids_sha256"] == frozen["mention_ids_sha256"]
    refs = {}
    for name, home in (("opus", a.ref_opus), ("grok", a.ref_grok)):
        rows, prov = io.reference(Path(home), "validation")
        by = {r["mention_id"]: r for r in rows}
        refs[name] = by
        elig = [i for i in by if by[i].get("primary_eligible")]
        events = Counter(by[i]["reference_event_id"] for i in elig)
        out[name] = {"rows": len(rows), "reference_version": prov["reference_version"], "reference_sha256": prov["reference_sha256"],
                     "reference_mentions_run_matches": prov["reference_mentions_run"] == lk["mentions_run"],
                     "status_counts": dict(Counter(r.get("reference_status") for r in rows)), "primary_eligible": len(elig),
                     "primary_eligible_events": len(events), "multi_mention_events": sum(v > 1 for v in events.values()),
                     "largest_event": max(events.values())}
        ok[f"{name}_ids_equal_population"] = set(by) == ids and len(by) == len(rows)
        ok[f"{name}_every_eligible_mention_has_one_event"] = all(by[i]["reference_event_id"] for i in elig)
        ok[f"{name}_mentions_run_matches"] = out[name]["reference_mentions_run_matches"]
    both = {i for i in ids if all(refs[n][i].get("primary_eligible") for n in refs)}
    only = {n: sorted(i for i in ids if refs[n][i].get("primary_eligible") and not refs["grok" if n == "opus" else "opus"][i].get("primary_eligible"))
            for n in refs}
    out["common_primary_eligible"] = {"mentions": len(both), "coverage": len(both) / len(ids),
                                      "opus_only": len(only["opus"]), "grok_only": len(only["grok"]),
                                      "neither": len(ids) - len(both) - len(only["opus"]) - len(only["grok"]),
                                      "mention_ids_sha256": hashlib.sha256("\n".join(sorted(both)).encode()).hexdigest()}
    policy = json.loads((HERE / "reports" / "evaluation_policy_frozen.json").read_text())
    ok["policy_references_match"] = all(policy["references"][n]["reference_sha256"] == out[n]["reference_sha256"] for n in refs)
    ok["policy_population_hash_matches"] = policy["observed_populations"]["primary"]["mention_ids_sha256"] == out["common_primary_eligible"]["mention_ids_sha256"]
    ok["policy_frozen_before_any_score_of_this_series"] = policy.get("frozen_before_any_new_reference_score") is True
    out["frozen_policy"] = {"policy_sha256": policy["policy_sha256"], "frozen_at": policy["frozen_at"], "sufficient": policy["sufficient"]}
    out["all_checks_pass"] = all(ok.values())
    (SERIES / "inputs_verified.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
    if not out["all_checks_pass"]:
        raise SystemExit("input verification failed; no run may start")


if __name__ == "__main__":
    main()
