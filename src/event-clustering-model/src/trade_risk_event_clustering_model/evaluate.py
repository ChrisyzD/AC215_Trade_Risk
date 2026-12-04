"""Strict B-cubed evaluation of one method on one frozen population.

The same formula as the Milestone 3 event_eval.metrics.bcubed (milestone3 branch, commit 2417367; per-mention precision and recall,
macro-averaged, singletons included), behind a gate that the older function does not have: it scores the intersection of the two sides, which silently drops what a
method did not answer. Here any difference between the populations is an error."""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence

from trade_risk_event_clustering.contracts import METHODS
from trade_risk_event_clustering_model.contracts import VALIDITY


class PopulationError(ValueError):
    """Predictions, reference and frozen population do not hold exactly the same mention ids, once each."""


def table(rows: Iterable[tuple[str, str]] | Mapping[str, str], what: str) -> dict[str, str]:
    """mention id -> label from (id, label) rows; refuses duplicate ids and empty or non-string ids and labels."""
    pairs = list(rows.items()) if isinstance(rows, Mapping) else [tuple(r) for r in rows]
    bad = [p for p in pairs if len(p) != 2 or any(not isinstance(x, str) or not x.strip() for x in p)]
    if bad:
        raise PopulationError(f"{what}: {len(bad)} rows without a mention id or label, e.g. {bad[0]!r}")
    dup = sorted(i for i, n in Counter(i for i, _ in pairs).items() if n > 1)
    if dup:
        raise PopulationError(f"{what}: {len(dup)} mentions assigned more than once, e.g. {dup[:3]}")
    return dict(pairs)


def gate(pred: Mapping[str, str], gold: Mapping[str, str], population: Sequence[str]) -> None:
    """All three must be the same non-empty set of ids."""
    pop = list(population)
    if not pop:
        raise PopulationError("the frozen population is empty")
    if len(set(pop)) != len(pop):
        raise PopulationError("the frozen population has duplicate ids")
    want = set(pop)
    for what, got in (("predictions", set(pred)), ("reference", set(gold))):
        if miss := sorted(want - got):
            raise PopulationError(f"{what}: {len(miss)} of {len(want)} mentions are missing, e.g. {miss[:3]}")
        if extra := sorted(got - want):
            raise PopulationError(f"{what}: {len(extra)} unexpected mentions, e.g. {extra[:3]}")


def _b3(pred: Mapping[str, str], gold: Mapping[str, str], scored: list[str]) -> dict:
    joint = Counter((pred[i], gold[i]) for i in scored)
    ps, gs = Counter(pred[i] for i in scored), Counter(gold[i] for i in scored)
    n = len(scored)
    p = sum(joint[(pred[i], gold[i])] / ps[pred[i]] for i in scored) / n
    r = sum(joint[(pred[i], gold[i])] / gs[gold[i]] for i in scored) / n
    return {"b3_precision": p, "b3_recall": r, "b3_f1": 2 * p * r / (p + r), "n_mentions": n,
            "n_pred_clusters": len(ps), "n_events": len(gs),
            "pred_singletons": sum(v == 1 for v in ps.values()), "gold_singletons": sum(v == 1 for v in gs.values())}


def _errors(pred, gold, ids):
    joint = Counter((pred[i], gold[i]) for i in ids)
    predictions = Counter(pred[i] for i in ids)
    reference = Counter(gold[i] for i in ids)

    def pairs(groups):
        return sum(n * (n - 1) // 2 for n in groups.values())

    def worst(groups, side):
        correct = Counter()
        for pair, n in joint.items():
            correct[pair[side]] += n * (n - 1) // 2
        mistakes = {key: n * (n - 1) // 2 - correct[key] for key, n in groups.items()}
        ranked = sorted((k for k in mistakes if mistakes[k]), key=lambda k: (-mistakes[k], k))
        return [{"id": k, "mentions": groups[k], "incorrect_pairs": mistakes[k]} for k in ranked[:10]]

    tp = pairs(joint)
    predicted, actual = pairs(predictions), pairs(reference)
    return {"pairwise": {"precision": tp / predicted if predicted else None, "recall": tp / actual if actual else None,
                         "f1": 2 * tp / (predicted + actual) if predicted + actual else None,
                         "true_positive": tp, "false_positive": predicted - tp, "false_negative": actual - tp},
            "worst_merges": worst(predictions, 0), "worst_splits": worst(reference, 1)}


def bcubed(pred, gold, population: Sequence[str]) -> dict:
    """B-cubed over the whole frozen population, or PopulationError."""
    p, g = table(pred, "predictions"), table(gold, "reference")
    gate(p, g, population)
    return _b3(p, g, sorted(population))


def bcubed_projected(pred, gold, eligible: Sequence[str], population: Sequence[str]) -> dict:
    """B-cubed on the `eligible` mentions of a frozen `population`, both clusterings projected onto them.

    Denominator = len(eligible), fixed by the reference policy and identical for every method. Predictions must cover the WHOLE
    frozen population (a method that failed on any mention is an error, not a silent exclusion). The reference must label every
    eligible mention; mentions it leaves unresolved are simply absent from `eligible`: they are not singletons and not negatives.
    Projection keeps only the eligible members of each cluster, so a predicted cluster that also holds ineligible mentions is
    scored on its eligible members only. F1 is the harmonic mean of the averaged precision and recall."""
    p, g = table(pred, "predictions"), table(gold, "reference")
    pop, elig = list(population), list(eligible)
    if not pop or len(set(pop)) != len(pop):
        raise PopulationError("the frozen population is empty or has duplicate ids")
    if len(set(elig)) != len(elig) or not elig:
        raise PopulationError("the eligible set is empty or has duplicate ids")
    if outside := sorted(set(elig) - set(pop)):
        raise PopulationError(f"{len(outside)} eligible mentions are not in the frozen population, e.g. {outside[:3]}")
    if miss := sorted(set(pop) - set(p)):
        raise PopulationError(f"predictions: {len(miss)} of {len(pop)} population mentions are missing, e.g. {miss[:3]}")
    if extra := sorted(set(p) - set(pop)):
        raise PopulationError(f"predictions: {len(extra)} unexpected mentions, e.g. {extra[:3]}")
    if miss := sorted(set(elig) - set(g)):
        raise PopulationError(f"reference: {len(miss)} eligible mentions without an event, e.g. {miss[:3]}")
    res = _b3(p, g, sorted(elig))
    return res | {"population": len(pop), "eligible": len(elig), "coverage": len(elig) / len(pop), "excluded": len(pop) - len(elig)}


def evaluate(pred, reference: Sequence[Mapping], population: Sequence[str], method: str, *, diagnostics=False) -> dict:
    """The scores of one method: `primary` (valid and ambiguous mentions), `valid_only`, and `with_invalid` (every mention,
    an invalid one as its own event). `reference` rows hold mention_id, reference_event_id, validity. The same rows decide
    the scored mentions for every method; predictions must still cover all of them."""
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}; one of {', '.join(METHODS)}")
    val = table([(r["mention_id"], r["validity"]) for r in reference], "validity")
    if bad := sorted(set(val.values()) - set(VALIDITY)):
        raise PopulationError(f"reference: unknown validity {bad}")
    p = table(pred, "predictions")
    g = table([(r["mention_id"], r["reference_event_id"]) for r in reference], "reference")
    gate(p, g, population)
    ids = sorted(population)
    primary = [i for i in ids if val[i] != "invalid"]
    valid = [i for i in ids if val[i] == "valid"]
    if not primary:
        raise PopulationError("no scorable mention in the reference")
    own = {i: f"invalid:{i}" if val[i] == "invalid" else g[i] for i in ids}
    result = {"method": method, "population": len(ids), "invalid": len(ids) - len(primary),
              "ambiguous": len(primary) - len(valid), "primary": _b3(p, g, primary),
              "valid_only": _b3(p, g, valid) if valid else None, "with_invalid": _b3(p, own, ids)}
    if diagnostics:
        result["diagnostics"] = _errors(p, g, primary)
    return result


def compare(results: Sequence[Mapping]) -> list[Mapping]:
    """Refuses to put methods side by side that were not scored on one population."""
    if len({(r.get("partition"), r.get("mention_ids_sha256"), r.get("reference_sha256"), r.get("scorer_sha256"),
             r["population"], r["invalid"], r["ambiguous"], r["primary"]["n_mentions"], r["primary"]["n_events"])
            for r in results}) > 1:
        raise PopulationError("methods were scored on different populations")
    return sorted(results, key=lambda r: -r["primary"]["b3_f1"])


def comparison_table(results: Sequence[Mapping]) -> list[dict]:
    """Show all planned methods, retaining separate results for each measured seed."""
    ordered = compare(results)
    by_method = {method: [] for method in METHODS}
    seen = set()
    for r in ordered:
        method, seed = r["method"], r.get("seed", 215)
        if method not in by_method or (method, seed) in seen:
            raise ValueError(f"unknown method or duplicate seed in comparison: {method}, {seed}")
        seen.add((method, seed))
        by_method[method].append({"seed": seed, "run_id": r["run_id"], **r["primary"]})
    return [{"method": method, "status": "measured" if runs else "pending", "runs": sorted(runs, key=lambda r: r["seed"])}
            for method, runs in by_method.items()]
