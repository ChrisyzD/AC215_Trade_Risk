"""Aggregate cross-partition integrity check from the annotators' cached answers (offline replay, no provider call).

For every annotator, the first-pass labels of Validation and Train anchors against mentions of ANOTHER partition (the candidate
table is cross-partition by design: no date window). Only counts are written: no mention id, article id, text or label of a
Test mention is printed or stored. Whether a pair involving a Test mention was judged is reported as a count.

    PYTHONPATH=src/data-processor/src PROCESSOR_DATA_DIR=$PWD/data/dev src/data-processor/.venv/bin/python \
        src/event-clustering-model/experiments/reference_audit/cross_partition_audit.py --root data/dev/events/identity_v2 --out OUT.json
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from trade_risk_processor.event_identity import reference


def main(root, out):
    root = Path(root)
    plan = reference.load_plan("v2", root)
    M, C = reference.get_mentions(plan, root), reference.candidate_table("v2", root)
    by = {m["id"]: m for m in M}
    res = {"candidate_rows_by_partition_pair": dict(Counter(f"{by[a]['partition']}->{by[c]['partition']}" for a, c in zip(C["anchor"], C["candidate"])))}
    for ann in sorted(plan["annotators"]):
        for part in ("validation", "train"):
            eng = reference.make_engine(plan, ann, root, False, reference.NoBudget())
            r = reference.annotate(plan, ann, M, C, eng, part=part, rounds=0)
            cnt, same_mentions = Counter(), {}
            for (a, b), rel in r["cross_part"].items():
                other = by[a]["partition"] if by[a]["partition"] != part else by[b]["partition"]
                mine = a if by[a]["partition"] == part else b
                cnt[f"{other}:{rel}"] += 1
                if rel == "SAME_EVENT":
                    same_mentions.setdefault(other, set()).add(mine)
            res[f"{ann}/{part}"] = {"first_pass_complete": r["complete"], "cross_partition_labels": dict(cnt),
                                    f"{part}_mentions_with_a_SAME_EVENT_label_to_other_partition": {k: len(v) for k, v in same_mentions.items()}}
    Path(out).write_text(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print(json.dumps(main(a.root, a.out), indent=1))
