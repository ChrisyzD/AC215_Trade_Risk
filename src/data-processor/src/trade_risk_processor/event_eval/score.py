"""Score extraction and clustering against the Development silver reference (EVALUATION_PROTOCOL_v1, sections 3-4).

Population: the Development articles the reference annotated (the pilot's 25 of 43 until Development completion).
Errors are separated:
- extraction: missed and spurious mentions, zero-event confusion, and extraction splits (a predicted mention left
  unmatched because another mention of the same article took its reference counterpart);
- clustering alone: the aligned population (matched mentions whose reference status is not uncertain/unresolved);
- end-to-end: E1/E2/E3, plus the oracle clustering of the same extraction (its ceiling: every extraction error kept,
  no clustering error).
"""

from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from trade_risk_processor.event_eval import data, metrics
from trade_risk_processor.event_eval.matching import TAU, match_article

STATUS_NOTE = "silver: model-generated reference, not human-verified; Development, small n; provisional conventions"


def _mentions_by_article(df, id_col: str) -> dict[str, list[dict]]:
    out = defaultdict(list)
    for r in df.itertuples():
        out[r.article_id].append({"id": getattr(r, id_col), "description": r.description,
                                  "chunks": list(r.supporting_chunk_ids)})
    return out


def prepare(data_dir: Path, tau: dict = TAU, overrides: list[dict] | None = None) -> dict:
    """Load the pinned inputs and match predicted to reference mentions, article by article.

    overrides: adjudicated matches, [{"pred": id, "ref": id | null, "status": ..., "by": ...}], applied after the
    lexical matching (a pred set to null is unmatched; a ref given to another pred is taken from its old twin). Only
    records with status "human_approved" count as adjudication; any other status is a labelled sensitivity run."""
    ref = data.load_reference(data_dir)
    ext = data.load_extraction(data_dir, ref["dev_articles"])
    RA, RM, XA, XM = ref["articles"], ref["mentions"], ext["articles"], ext["mentions"]
    pop = sorted(set(RA["article_id"]) & set(XA["article_id"]))
    RM = RM[RM["article_id"].isin(pop)].copy()
    XM = XM[XM["article_id"].isin(pop)].copy()
    rby = _mentions_by_article(RM, "reference_mention_id")
    pby = _mentions_by_article(XM, "event_mention_id")
    twin, adjud, ambig, cands, per_article = {}, [], [], [], {}
    for a in pop:
        res = match_article(pby.get(a, []), rby.get(a, []), tau)
        for m in res["matches"]:
            twin[m["pred"]] = m["ref"]
        adjud += [{**x, "article_id": a} for x in res["adjudicate"]]
        ambig += [{**x, "article_id": a} for x in res["ambiguous"]]
        cands += [{**x, "article_id": a} for x in res["candidates"]]
        per_article[a] = res
    applied = []
    for o in overrides or []:
        p, r = o["pred"], o.get("ref")
        if p not in set(XM["event_mention_id"]) or (r is not None and r not in set(RM["reference_mention_id"])):
            raise SystemExit(f"override {o} names a mention outside the scored population")
        for q in [q for q, rr in twin.items() if r is not None and rr == r and q != p]:
            del twin[q]
        if r is None:
            twin.pop(p, None)
        else:
            twin[p] = r
        applied.append(o)
    return {"ref": ref, "ext": ext, "population": pop, "RM": RM, "XM": XM, "twin": twin, "adjudicate": adjud,
            "ambiguous": ambig, "overrides": applied, "candidates": cands, "tau": dict(tau)}


# ---------------------------------------------------------------- extraction


def _extraction_counts(P: dict, arts: list[str], scope: str) -> dict:
    RM, XM, twin = P["RM"], P["XM"], P["twin"]
    RM = RM[RM["article_id"].isin(arts)]
    XM = XM[XM["article_id"].isin(arts)]
    inscope = set(RM["reference_mention_id"]) if scope == "full" else set(
        RM.loc[RM["in_primary_scope"], "reference_mention_id"])
    allref = set(RM["reference_mention_id"])
    preds = [p for p in XM["event_mention_id"] if not (p in twin and twin[p] in allref - inscope)]
    tp = sum(1 for p in preds if p in twin and twin[p] in inscope)
    return {"tp": tp, "n_pred": len(preds), "n_ref": len(inscope)}


def extraction(P: dict) -> dict:
    RM, XM, twin = P["RM"], P["XM"], P["twin"]
    back = {r: p for p, r in twin.items()}
    out = {}
    for scope in ("full", "primary"):
        c = _extraction_counts(P, P["population"], scope)
        prf = metrics._prf(c["tp"], c["n_pred"], c["n_ref"])

        def f1(arts, scope=scope):
            k = _extraction_counts(P, arts, scope)
            return metrics._prf(k["tp"], k["n_pred"], k["n_ref"])["f1"]

        ref_scope = RM if scope == "full" else RM[RM["in_primary_scope"]]
        # zero-event 2x2 at article level
        n_ref = Counter(ref_scope["article_id"])
        n_pred = Counter(XM["article_id"])
        tab = Counter((n_ref[a] == 0, n_pred[a] == 0) for a in P["population"])
        zz, zn, nz = tab[(True, True)], tab[(True, False)], tab[(False, True)]
        prim = ref_scope[ref_scope["is_primary"]]
        sec = ref_scope[~ref_scope["is_primary"]]
        multi = [a for a, n in n_ref.items() if n >= 2]
        got = {a: sum(1 for r in ref_scope.loc[ref_scope["article_id"] == a, "reference_mention_id"] if r in back)
               for a in multi}
        out[scope] = {
            **c, **prf, "f1_ci95": metrics.bootstrap(P["population"], f1),
            "zero_event": {"ref_zero_pred_zero": zz, "ref_zero_pred_some": zn, "ref_some_pred_zero": nz,
                           "ref_some_pred_some": tab[(False, False)],
                           "precision": zz / (zz + nz) if zz + nz else None,
                           "recall": zz / (zz + zn) if zz + zn else None,
                           "accuracy": (zz + tab[(False, False)]) / len(P["population"])},
            "primary_recall": (prim["reference_mention_id"].isin(back).mean() if len(prim) else None),
            "secondary_recall": (sec["reference_mention_id"].isin(back).mean() if len(sec) else None),
            "multi_event": {"articles": len(multi),
                            "mention_recall": (sum(got.values()) / sum(n_ref[a] for a in multi)) if multi else None,
                            "fully_covered": (sum(got[a] == n_ref[a] for a in multi) / len(multi)) if multi else None},
        }
    # agreement on matched pairs (full scope)
    R = RM.set_index("reference_mention_id")
    X = XM.set_index("event_mention_id")
    mod = [X.at[p, "modality"] == R.at[r, "modality"] for p, r in twin.items()]
    dates = [(X.at[p, "event_date"], R.at[r, "event_date"]) for p, r in twin.items()]
    both = [(a, b) for a, b in dates if isinstance(a, str) and a and isinstance(b, str) and b]
    out["matched_agreement"] = {
        "modality": sum(mod) / len(mod) if mod else None, "n": len(mod),
        "event_date_both_stated": len(both), "event_date_equal": sum(a == b for a, b in both),
        "event_date_pred_only": sum(1 for a, b in dates if isinstance(a, str) and a and not (isinstance(b, str) and b)),
        "event_date_ref_only": sum(1 for a, b in dates if isinstance(b, str) and b and not (isinstance(a, str) and a))}
    out["errors"] = extraction_errors(P)
    return out


def extraction_errors(P: dict) -> dict:
    """Why each unmatched mention is unmatched."""
    twin = P["twin"]
    back = {r: p for p, r in twin.items()}
    best_ref, best_pred = {}, {}
    for c in P["candidates"]:
        if c["score"] > best_ref.get(c["pred"], (None, -1))[1]:
            best_ref[c["pred"]] = (c["ref"], c["score"])
        if c["score"] > best_pred.get(c["ref"], (None, -1))[1]:
            best_pred[c["ref"]] = (c["pred"], c["score"])
    adj = {(x["pred"], x["ref"]) for x in P["adjudicate"]}
    spurious, missed = [], []
    for p in P["XM"]["event_mention_id"]:
        if p in twin:
            continue
        r, s = best_ref.get(p, (None, None))
        if r is not None and r in back and s >= P["tau"]["low"]:
            kind = "extraction_split"          # its counterpart went to another mention of the same article
        elif r is not None and (p, r) in adj:
            kind = "below_match_threshold"     # adjudication item
        elif r is not None:
            kind = "weak_candidate_only"
        else:
            kind = "no_reference_counterpart"
        spurious.append({"pred": p, "kind": kind, "best_ref": r, "best_score": s})
    for r in P["RM"]["reference_mention_id"]:
        if r in back:
            continue
        p, s = best_pred.get(r, (None, None))
        kind = ("below_match_threshold" if p is not None and (p, r) in adj else
                "best_candidate_taken" if p is not None and p in twin else
                "weak_candidate_only" if p is not None else "no_prediction")
        missed.append({"ref": r, "kind": kind, "best_pred": p, "best_score": s})
    return {"spurious": spurious, "missed": missed,
            "spurious_by_kind": dict(Counter(x["kind"] for x in spurious)),
            "missed_by_kind": dict(Counter(x["kind"] for x in missed)),
            "adjudication_pairs": P["adjudicate"], "ambiguous_matches": P["ambiguous"]}


# ---------------------------------------------------------------- clustering


def _gold(P: dict, variant: str, scope: str) -> dict:
    """Reference mention -> event, under a treatment of uncertain/unresolved mentions and a scope."""
    RM = P["RM"] if scope == "full" else P["RM"][P["RM"]["in_primary_scope"]]
    g = {}
    for r in RM.itertuples():
        unsure = r.status in data.UNSCORED_STATUS or pd.isna(r.reference_event_id)
        if unsure and variant == "exclude_uncertain":
            continue
        if unsure and variant == "uncertain_as_singletons":
            g[r.reference_mention_id] = ("single", r.reference_mention_id)
        else:
            g[r.reference_mention_id] = r.reference_event_id
    return g


def clustering(P: dict, assign: dict) -> dict:
    """assign: predicted mention -> canonical_event_id (the run's STUDENT_ASSIGNMENTS)."""
    twin = P["twin"]
    pop_preds = set(P["XM"]["event_mention_id"])
    pred_all = {p: c for p, c in assign.items() if p in pop_preds}
    missing = sorted(pop_preds - pred_all.keys())
    out = {"n_population_mentions": len(pop_preds), "unassigned_population_mentions": missing,
           "aligned": {}, "end_to_end": {}}
    for scope in ("full", "primary"):
        for variant in ("exclude_uncertain", "uncertain_as_singletons", "uncertain_as_assigned"):
            g = _gold(P, variant, scope)
            items = [p for p in pred_all if p in twin and twin[p] in g]
            pred = {p: pred_all[p] for p in items}
            gold = {p: g[twin[p]] for p in items}
            s = metrics.clustering_scores(pred, gold)
            events = sorted({gold[p] for p in items}, key=str)

            def b3(sample, pred=pred, gold=gold):
                pp, gg = {}, {}
                for k, ev in enumerate(sample):
                    for p in (q for q in pred if gold[q] == ev):
                        pp[(p, k)], gg[(p, k)] = pred[p], gold[p]
                return metrics.bcubed(pp, gg)["f1"]

            s["bcubed_f1_ci95"] = metrics.bootstrap(events, b3)
            out["aligned"][f"{scope}/{variant}"] = s
        for variant in ("exclude_uncertain", "uncertain_as_assigned"):
            g = _gold(P, variant, scope)
            RM = P["RM"] if scope == "full" else P["RM"][P["RM"]["in_primary_scope"]]
            dropped_ref = set(RM["reference_mention_id"]) - g.keys()
            out_of_scope = set(P["RM"]["reference_mention_id"]) - set(RM["reference_mention_id"])
            # predicted mentions twinned to a dropped (uncertain) or out-of-scope reference mention leave the population
            pred = {p: c for p, c in pred_all.items()
                    if not (p in twin and twin[p] in (dropped_ref | out_of_scope))}
            tw = {p: twin[p] for p in pred if p in twin}
            e2e = metrics.end_to_end(pred, g, tw)
            oracle = {p: (("ev", g[tw[p]]) if p in tw else ("spurious", p)) for p in pred}
            e2e["oracle_clustering_E2"] = metrics.end_to_end(oracle, g, tw)["E2"]
            out["end_to_end"][f"{scope}/{variant}"] = e2e
    out["merge_errors_by_reference_relation"] = _pair_relations(P, pred_all)
    out["cases"] = _cases(P, pred_all)
    out["same_article"] = _same_article(P, pred_all)
    return out


def _rel_index(P: dict) -> dict:
    rel = {}
    for r in P["ref"]["relations"].itertuples():
        rel[(r.mention_a, r.mention_b)] = rel[(r.mention_b, r.mention_a)] = r.relation
    return rel


def _pair_relations(P: dict, pred: dict) -> dict:
    """Every pair of matched predicted mentions, by (predicted same cluster?, reference relation of the twins)."""
    twin, rel = P["twin"], _rel_index(P)
    ms = sorted(p for p in pred if p in twin)
    tab = Counter()
    for i in range(len(ms)):
        for j in range(i + 1, len(ms)):
            a, b = ms[i], ms[j]
            tab[("merged" if pred[a] == pred[b] else "split", rel.get((twin[a], twin[b]), "not_judged"))] += 1
    return {f"{k[0]}/{k[1]}": v for k, v in sorted(tab.items())}


def _cases(P: dict, pred: dict) -> dict:
    twin, rel = P["twin"], _rel_index(P)
    R = P["RM"].set_index("reference_mention_id")
    X = P["XM"].set_index("event_mention_id")
    ms = sorted(p for p in pred if p in twin)

    def row(p):
        r = twin[p]
        return {"pred": p, "ref": r, "ref_event": R.at[r, "reference_event_id"], "ref_status": R.at[r, "status"],
                "pred_cluster": pred[p], "description": X.at[p, "description"][:160]}

    false_merge, false_split = [], []
    for i in range(len(ms)):
        for j in range(i + 1, len(ms)):
            a, b = ms[i], ms[j]
            ra, rb = twin[a], twin[b]
            same_ref = R.at[ra, "reference_event_id"] == R.at[rb, "reference_event_id"]
            if pred[a] == pred[b] and not same_ref:
                false_merge.append({"a": row(a), "b": row(b), "reference_relation": rel.get((ra, rb))})
            elif pred[a] != pred[b] and same_ref:
                false_split.append({"a": row(a), "b": row(b), "reference_relation": rel.get((ra, rb))})
    return {"false_merge_pairs": false_merge, "false_split_pairs": false_split}


def _same_article(P: dict, pred: dict) -> dict:
    """Audit of the within-article constraint: does the reference ever put two mentions of one article in one event,
    and how many extraction splits does the constraint act on?"""
    RM = P["RM"]
    g = RM.groupby("reference_event_id")["article_id"]
    ref_same_article_events = int((g.size() > g.nunique()).sum())
    rel = P["ref"]["relations"]
    art = rel["mention_a"].str.split(":").str[1] == rel["mention_b"].str.split(":").str[1]
    errs = extraction_errors(P)
    splits = [x for x in errs["spurious"] if x["kind"] == "extraction_split"]
    X = P["XM"].set_index("event_mention_id")
    back = {r: p for p, r in P["twin"].items()}
    detail = []
    for x in splits:
        other = back[x["best_ref"]]
        detail.append({"pred": x["pred"], "split_from": other, "ref": x["best_ref"],
                       "pred_cluster": pred.get(x["pred"]), "other_cluster": pred.get(other),
                       "description": X.at[x["pred"], "description"][:160],
                       "other_description": X.at[other, "description"][:160]})
    return {"reference_events_with_two_mentions_of_one_article": ref_same_article_events,
            "reference_same_article_relations": dict(Counter(rel.loc[art, "relation"])),
            "extraction_splits": detail}


def score(data_dir: Path, run_dir: Path | None = None, tau: dict = TAU, overrides: list[dict] | None = None) -> dict:
    P = prepare(data_dir, tau, overrides)
    rep = {"status": STATUS_NOTE, "pins": data.pin_record(data_dir), "tau": P["tau"],
           "match_overrides": P["overrides"],
           "overrides_human_approved": bool(P["overrides"]) and all(
               o.get("status") == "human_approved" for o in P["overrides"]),
           "population": {"development_articles": len(P["ref"]["dev_articles"]),
                          "reference_annotated_articles": len(P["population"]),
                          "reference_mentions": len(P["RM"]), "predicted_mentions": len(P["XM"]),
                          "matched": len(P["twin"]), "adjudication_pairs": len(P["adjudicate"]),
                          "ambiguous_matches": len(P["ambiguous"]),
                          "reference_uncertain_mentions": int(P["RM"]["status"].isin(data.UNSCORED_STATUS).sum()),
                          "reference_primary_scope_mentions": int(P["RM"]["in_primary_scope"].sum())},
           "extraction": extraction(P)}
    if run_dir is not None:
        S, meta = data.load_assignments(run_dir, P["ref"]["dev_articles"])
        if meta["extraction_run"] not in (None, data.PINS["extraction"]["run_id"]):
            raise SystemExit(f"clustering run uses extraction {meta['extraction_run']}, not the pinned one")
        rep["clustering_run"] = meta
        rep["clustering"] = clustering(P, dict(zip(S["model_mention_id"], S["canonical_event_id"])))
    return rep
