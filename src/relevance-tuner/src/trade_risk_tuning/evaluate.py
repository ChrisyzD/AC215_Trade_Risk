"""How close a model's answers are to the teacher's on the test pairs, and what they cost.

Reported for all test pairs and for the held-out users alone:
- relevance: accuracy and macro F1 over direct / indirect / none;
- alert: precision, recall and F1 of "matters" (direct or indirect) against none, the decision a user feels;
- direct recall: the share of the teacher's direct pairs the model also calls relevant (a missed direct hurts most);
- urgency: agreement on pairs both call relevant;
- valid: the share of calls that returned a valid answer;
- latency and tokens per call.
"""

from __future__ import annotations

import statistics
from collections import Counter

LABELS = ("direct", "indirect", "none")


def _f1(p: float, r: float) -> float:
    return 2 * p * r / (p + r) if p + r else 0.0


def metrics(rows: list[tuple[dict, dict | None]]) -> dict:
    """rows: (teacher's judgment, model's judgment or None when the call gave no valid answer)."""
    n = len(rows)
    if not n:
        return {"n": 0}
    got = [(t, m) for t, m in rows if m]
    acc = sum(t["relevance"] == m["relevance"] for t, m in got) / n   # an invalid answer counts as wrong
    f1s = []
    for lab in LABELS:
        tp = sum(t["relevance"] == lab and bool(m) and m["relevance"] == lab for t, m in rows)
        pred = sum(bool(m) and m["relevance"] == lab for _, m in rows)
        true = sum(t["relevance"] == lab for t, _ in rows)
        f1s.append(_f1(tp / pred if pred else 0.0, tp / true if true else 0.0))
    alert = lambda j: bool(j) and j["relevance"] != "none"
    tp = sum(alert(t) and alert(m) for t, m in rows)
    pp = sum(alert(m) for _, m in rows)
    tt = sum(alert(t) for t, _ in rows)
    prec, rec = (tp / pp if pp else 0.0), (tp / tt if tt else 0.0)
    direct = [(t, m) for t, m in rows if t["relevance"] == "direct"]
    both = [(t, m) for t, m in got if alert(t) and alert(m)]
    return {"n": n, "valid": round(len(got) / n, 4), "relevance_accuracy": round(acc, 4),
            "relevance_macro_f1": round(sum(f1s) / 3, 4),
            "alert_precision": round(prec, 4), "alert_recall": round(rec, 4), "alert_f1": round(_f1(prec, rec), 4),
            "direct_recall": round(sum(alert(m) for _, m in direct) / len(direct), 4) if direct else None,
            "urgency_agreement": round(sum(t["urgency"] == m["urgency"] for t, m in both) / len(both), 4) if both else None,
            "teacher": dict(Counter(t["relevance"] for t, _ in rows)),
            "model": dict(Counter(m["relevance"] if m else "invalid" for _, m in rows))}


def calls(records: list[dict]) -> dict:
    lat = [r["latency_s"] for r in records if r.get("latency_s") is not None]
    u = [r.get("usage", {}) for r in records]
    return {"calls": len(records), "latency_p50_s": round(statistics.median(lat), 3) if lat else None,
            "latency_p90_s": round(sorted(lat)[int(len(lat) * 0.9)], 3) if lat else None,
            "tokens_in_per_call": round(sum(x.get("in", 0) for x in u) / len(u), 1) if u else None,
            "tokens_out_per_call": round(sum(x.get("out", 0) + x.get("thought", 0) for x in u) / len(u), 1) if u else None}
