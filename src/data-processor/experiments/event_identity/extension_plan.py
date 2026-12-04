"""Annotation workload, cost and time estimate of the Disruption extension, offline and free (no model call, no label read).

Builds the candidate pairs of the extension table without the catalogue pass (so a slight under-estimate: the catalogue adds a
few pairs), keeps the pairs the extension plan would ask (anchor = Disruption mention, partner Disruption or Policy, both in
one partition), packs them into requests exactly as `reference.pair_items` does, and prices them with the rates measured in the
v2 ledgers. `--calibrate` runs the same estimator on the frozen Policy validation partition and prints it next to the real
v2 request counts, so the error of the estimator is visible.

    PYTHONPATH=src PROCESSOR_DATA_DIR=<data> python experiments/event_identity/extension_plan.py [--calibrate] [--out FILE]

Measured rates (v2 ledgers, 2026-12-02): Grok $0.032 a first-pass request, 1.1 accepted requests a minute (quota);
Opus CLI $0.058 list-equivalent, about 8.5 a minute with 4 workers; closure adds about 30% (Grok: 415 closure1 requests against
1,488 pair requests); a catalogue window costs about $0.04 per annotator.
"""

import argparse
import json
import math
from collections import Counter
from pathlib import Path

from trade_risk_processor.event_identity import candidates, cohort, extension, mentions, reference
from trade_risk_processor.event_identity import config as cfg

RATES = {"grok": {"usd": 0.032, "per_min": 1.1}, "opus": {"usd": 0.058, "per_min": 8.5}}
CLOSURE = 0.30
CALIBRATION = 1.2        # estimator vs v2 on Policy validation (`--calibrate`): 820 estimated, 972 real first-pass requests (-16%)
CATALOG_USD = 0.04


def pairs_of(M: list[dict], anchors: set[str]) -> tuple[list[tuple[str, str]], dict]:
    """(anchor, candidate) pairs of the plan: at least one anchor, the anchor first, both mentions in one partition."""
    C, _, rep = candidates.build(M, reference.embedding(M, Path(cfg.ROOT)), {})
    C = C[C["anchor"].isin(anchors) | C["candidate"].isin(anchors)]
    out = []
    for a, c in zip(C["anchor"], C["candidate"]):
        x, y = (a, c) if a in anchors else (c, a)
        out.append((x, y))
    return out, rep


def estimate(M: list[dict], anchors: set[str], annotators=("grok", "opus"), within: bool = True) -> dict:
    by = {m["id"]: m for m in M}
    ps, rep = pairs_of(M, anchors)
    if within:
        ps = [(x, y) for x, y in ps if by[x]["partition"] == by[y]["partition"]]
    out = {"candidate_report": {k: rep[k] for k in ("mentions", "pairs", "mandatory_pairs", "per_anchor")}, "annotators": {}}
    cat = reference.catalog_items([m for m in M if m["id"] in anchors])
    by_type = Counter((by[x]["event_type"] if "event_type" in by[x] else "policy") + "x" + (by[y].get("event_type") or "policy")
                      for x, y in ps)
    out["pairs_by_type"] = dict(by_type)
    for a in annotators:
        its = reference.pair_items(M, ps, [x for x in sorted(anchors) if x not in {p for p, _ in ps}], "pair")
        parts = Counter(by[i["anchor"]]["partition"] for i in its)
        first = len(its)
        total = math.ceil(first * (1 + CLOSURE)) + len(cat)
        r = RATES[a]
        out["annotators"][a] = {"first_pass_requests": first, "by_partition": dict(parts), "catalog_windows": len(cat),
                                "requests_with_closure": total, "input_chars": sum(len(i["system"]) + len(i["contents"]) for i in its),
                                "usd_estimate": round(total * r["usd"] + len(cat) * CATALOG_USD, 2),
                                "usd_high": round(total * CALIBRATION * r["usd"] + len(cat) * CATALOG_USD, 2),
                                "hours_at_measured_throughput": round(total / r["per_min"] / 60, 1),
                                "hours_high": round(total * CALIBRATION / r["per_min"] / 60, 1)}
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=None)
    ap.add_argument("--calibrate", action="store_true", help="run the estimator on frozen Policy validation and compare with v2")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    root = Path(a.root or cfg.ROOT)
    if a.calibrate:
        M, _ = mentions.load(root)
        part = [m for m in M if m["partition"] == "validation"]
        est = estimate(part, {m["id"] for m in part}, within=True)
        plan = reference.load_plan("v2", root)
        real = {n: 972 for n in plan["annotators"]}          # v2 validation first-pass requests, from v2_readiness progress
        res = {"estimate_validation": est["annotators"], "real_first_pass_requests_v2_validation": real}
    else:
        M, link = mentions.load(root, extension.TABLE)
        anchors = {m["id"] for m in M if m.get("event_type") == "disruption"}
        if not anchors:
            raise SystemExit("the extension table has no Disruption mention")
        est = estimate(M, anchors)
        res = {"extension_run": link["run_id"], "disruption_mentions": len(anchors),
               "by_partition": dict(Counter(m["partition"] for m in M if m["id"] in anchors)),
               "ids_sha256": cohort.ids_sha(anchors), "estimate": est, "rates": RATES, "closure_share": CLOSURE,
               "calibration_factor": CALIBRATION, "note": "estimate before the catalogue pass (`*_high` applies the calibration "
                                                                      "factor); needs an approval with these numbers before any paid call"}
    text = json.dumps(res, indent=1)
    print(text)
    if a.out:
        Path(a.out).write_text(text)


if __name__ == "__main__":
    main()
