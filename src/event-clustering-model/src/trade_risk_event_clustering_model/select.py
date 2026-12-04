"""Settings on validation, and nothing else. One grid for pretrained and fine-tuned encoders; the algorithm, the text variant
and the same-article setting are shared (highest summed B-cubed F1), the threshold is each encoder's own."""

from trade_risk_event_clustering_model import evaluate
from trade_risk_event_clustering.methods import embedding

GRID = {"algorithm": ("online_best", "online_mean", "average"), "same_article": (False, True),
        "threshold": tuple(round(0.50 + 0.025 * i, 3) for i in range(19))}


def sweep(M: list[dict], X, ref: list[dict], method: str) -> list[dict]:
    pop = [m["mention_id"] for m in M]
    out = []
    for alg in GRID["algorithm"]:
        for sa in GRID["same_article"]:
            for th in GRID["threshold"]:
                c = {"algorithm": alg, "same_article": sa, "threshold": th, "k": 10}
                r = evaluate.evaluate(embedding.run(M, X, c), ref, pop, method)["primary"]
                out.append({**c, "b3_f1": r["b3_f1"], "b3_precision": r["b3_precision"], "b3_recall": r["b3_recall"]})
    return out


def choose(sweeps: dict[str, list[dict]]) -> dict[str, dict]:
    """The shared (algorithm, same_article) with the highest sum over encoders of their best threshold; ties: first of the
    grid. Per encoder: that setting with its best threshold (ties: the middle of the plateau)."""
    best = {}
    for m, rows in sweeps.items():
        for r in rows:
            k = (r["algorithm"], r["same_article"])
            best.setdefault(k, {}).setdefault(m, []).append(r)
    total = {k: sum(max(r["b3_f1"] for r in v) for v in ms.values()) for k, ms in best.items()}
    order = [(a, s) for a in GRID["algorithm"] for s in GRID["same_article"]]
    key = max(order, key=lambda k: (round(total.get(k, -1), 9), -order.index(k)))
    out = {}
    for m, rows in best[key].items():
        top = max(r["b3_f1"] for r in rows)
        plateau = sorted((r for r in rows if r["b3_f1"] >= top - 1e-9), key=lambda r: r["threshold"])
        out[m] = plateau[len(plateau) // 2]
    return out
