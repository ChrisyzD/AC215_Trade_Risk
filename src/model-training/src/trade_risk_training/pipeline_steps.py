"""What the pipeline's steps do beyond train/evaluate/register (src/ml-workflow runs these in the cpu image)."""

import numpy as np

from trade_risk_training import config, registry, snapshot, storage

TRAIN_KEPT_SHARE = (0.10, 0.15)     # layer 2 keeps 10-14% of a week at 0.605 (its weekly monitoring band), with margin
PROB_SUM = (0.98, 1.02)             # Jev's category probabilities are on a 0.01 grid and sum to 0.99-1.00


def check_snapshot(uri: str) -> dict:
    """Load the snapshot (every file against its manifest's sha256) and check that the data is what the student
    expects: a Jev answer for every training row, probabilities that sum to 1, the training weeks keeping what layer
    2 keeps, labels and a retention sample for the validation week. Raises on any failure."""
    snap = snapshot.load(uri)
    T = snap.split("train")
    V = snap.split("val")
    problems = []
    if T["score"].isna().any():
        problems.append(f"{int(T['score'].isna().sum())} training rows have no Jev answer")
    s = T[[f"p_{c}" for c in config.CATEGORIES]].sum(axis=1)
    if not s.between(*PROB_SUM).all():
        problems.append(f"Jev's category probabilities sum to {s.min():.3f}-{s.max():.3f}")
    kept = {w: float((g["score"] >= 0.605).mean()) for w, g in T.groupby("week")}
    if not all(TRAIN_KEPT_SHARE[0] <= k <= TRAIN_KEPT_SHARE[1] for k in kept.values()):
        problems.append(f"the training weeks keep {kept} at 0.605, outside {TRAIN_KEPT_SHARE}")
    if snap.labels is None or snap.retention is None or not len(snap.labels):
        problems.append("the validation week has no labels or retention sample")
    if problems:
        raise SystemExit("snapshot check failed: " + "; ".join(problems))
    numbers = {"rows_train": len(T), "rows_val": len(V), "teacher_rows_val": int(V["score"].notna().sum()),
               "labels": len(snap.labels), "labelled_l1_pass": int(snap.labels["l1"].sum()),
               "retention_rows": len(snap.retention), "prob_sum_min": float(s.min()), "prob_sum_max": float(s.max()),
               **{f"kept_at_0.605_{w}": k for w, k in kept.items()}}
    return {"snapshot": snap.id, "numbers": numbers}


def choose(run_uris: list[str]) -> dict:
    """The run with the higher recall at the budget on the validation week, and whether it passes the gate."""
    cands = {}
    for uri in run_uris:
        m = storage.read_json(storage.join(uri, "metrics_val.json"))
        cands[uri] = m
    best = max(cands, key=lambda u: cands[u]["student"]["recall"])
    now, _ = registry.current()
    ok, why = registry.gate(cands[best], now)
    return {"run_uri": best, "run_id": cands[best]["run_id"], "recall": cands[best]["student"]["recall"],
            "passed": ok, "reason": why,
            "candidates": {cands[u]["run_id"]: cands[u]["student"]["recall"] for u in cands},
            "jev_recall": float(np.mean([m["jev"]["recall"] for m in cands.values()]))}
