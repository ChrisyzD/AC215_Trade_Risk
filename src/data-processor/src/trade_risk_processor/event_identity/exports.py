"""Reference-derived datasets for the downstream clustering and encoder-training sessions (execution layer).

Nothing here changes the frozen v2 plan, its caches or its ledgers: every export is an offline replay of cached answers,
written as an immutable run under <reference>/exports/<export id>/.

Validation: one independent reference per annotator (Opus, Grok) over the same frozen Validation mention universe, plus
agreement metadata. A reference is the annotator's own clustering (constrained merging of its SAME_EVENT judgments from its
first pass and its own closure rounds). Cross answers are conditioned on the other annotator's labels, so they are listed but
never used to build a cluster. No consensus and no adjudication.

    python -m trade_risk_processor.event_identity.exports validation [--export-id validation-dual-v1]

Train: a versioned BGE training dataset that combines the valid v2 Train answers (Opus, Grok) with the supplemental shard
answers (Grok, Gemini Argon) of manifest train-v1. Gemini is NOT an annotator of the frozen plan; its labels enter only here.
Unanswered pairs are never negatives, conflicting labels are never resolved (excluded by default) and every source label is
kept.

    python -m trade_risk_processor.event_identity.exports train --dataset-id train-bge-v1 [--dry-run]
"""

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from trade_risk_processor import runs
from trade_risk_processor.event_identity import cohort, reconcile, reference, shards
from trade_risk_processor.event_identity.budget import rows as ledger_rows
from trade_risk_processor.event_identity import config as cfg
from trade_risk_processor.event_reference import r2

SCHEMA = "event-identity-validation-references-v1"
PART = "validation"
VALIDITY = {"VALID": "valid", "AMBIGUOUS": "ambiguous", "INVALID": "invalid"}


def exports_home(root: Path, export_id: str) -> Path:
    return reference.home(reference_tag(), root) / "exports" / export_id


TAG = "v2"                       # the plan the exports read: v2 Policy, v3 the Disruption extension (set by --tag)


def reference_tag() -> str:
    return TAG


# ---------------------------------------------------------------- replay


def replay_part(plan: dict, M: list[dict], C: pd.DataFrame, root: Path, part: str, with_cross: bool = True) -> dict[str, dict]:
    """Per annotator, offline from the cache: first-pass labels, labels incl. its own closure rounds, cross-only labels."""
    eng = lambda a: reference.make_engine(plan, a, root, False, reference.NoBudget())  # noqa: E731
    first = {a: reference.annotate(plan, a, M, C, eng(a), part=part, rounds=0) for a in plan["annotators"]}
    full = {a: reference.annotate(plan, a, M, C, eng(a), part=part) for a in plan["annotators"]}
    out = {}
    for a in plan["annotators"]:
        crossed = reference.cross(plan, a, M, full, eng(a), part) if with_cross else {
            "rel": full[a]["rel"], "why": full[a]["why"], "complete": None}
        own, direct = full[a]["rel"], set(first[a]["rel"])
        out[a] = {"rel": own, "why": crossed["why"], "direct": direct, "validity": full[a]["validity"],
                  "cross_rel": {k: v for k, v in crossed["rel"].items() if k not in own},
                  "closure_left": full[a]["closure_left"], "closure_rounds": full[a]["closure_rounds"],
                  "expected": full[a]["expected"], "complete": full[a]["complete"], "cross_complete": crossed["complete"]}
    return out


def required_pairs(M: list[dict], C: pd.DataFrame, part: str) -> set[tuple[str, str]]:
    """Canonical candidate pairs with both mentions inside the partition (the eligible candidate pairs)."""
    by = {m["id"]: m for m in M}
    return {reconcile.key(a, c) for a, c in zip(C["anchor"], C["candidate"]) if by[a]["partition"] == by[c]["partition"] == part}


# ---------------------------------------------------------------- one reference


def clusters(ids: list[str], rel: dict) -> tuple[dict[str, str], dict[str, str]]:
    """(mention -> event id, mention -> status silver|uncertain) by constrained merging of the annotator's own labels."""
    root, status, _ = reconcile.own_clusters(ids, rel)
    members = defaultdict(list)
    for m, r in root.items():
        members[r].append(m)
    ev = {r: r2.event_id(v) for r, v in members.items()}
    return {m: ev[r] for m, r in root.items()}, status


def reference_frames(name: str, ids: list[str], by: dict, rep: dict, req: set, version: str) -> dict[str, pd.DataFrame]:
    rel = rep["rel"]
    event, status = clusters(ids, rel)
    g = defaultdict(list)
    for m, e in event.items():
        g[e].append(m)
    art = lambda ms: {by[m]["article_id"] for m in ms}  # noqa: E731
    A = pd.DataFrame([{
        "mention_id": m, "reference_event_id": event[m], "validity": VALIDITY.get(rep["validity"].get(m), "unjudged"),
        "status": status[m], "partition": by[m]["partition"], "article_id": by[m]["article_id"], "day": by[m]["day"],
        "annotator": name, "cluster_size": len(g[event[m]]), "cluster_articles": len(art(g[event[m]])),
        "is_singleton": len(g[event[m]]) == 1, "is_cross_article": len(art(g[event[m]])) > 1,
        "reference_version": version, "label_status": "silver: single LLM annotator, not human-verified"}
        for m in sorted(ids)])
    E = pd.DataFrame([{"reference_event_id": e, "size": len(v), "members": sorted(v), "articles": len(art(v)),
                       "days": sorted({by[m]["day"] for m in v}), "annotator": name}
                      for e, v in sorted(g.items())])
    rows = []
    for k, r in sorted(rel.items()):
        rows.append({"mention_a": k[0], "mention_b": k[1], "relation": r, "reason": rep["why"].get(k),
                     "source": "candidate_pass" if k in rep["direct"] else "closure", "used_in_clusters": True})
    for k, r in sorted(rep["cross_rel"].items()):
        rows.append({"mention_a": k[0], "mention_b": k[1], "relation": r, "reason": rep["why"].get(k),
                     "source": "cross_answer", "used_in_clusters": False})
    P = pd.DataFrame(rows)
    P["required_pair"] = [(a, b) in req for a, b in zip(P["mention_a"], P["mention_b"])]
    P["article_a"] = [by[a]["article_id"] for a in P["mention_a"]]
    P["article_b"] = [by[b]["article_id"] for b in P["mention_b"]]
    P["same_article"] = P["article_a"] == P["article_b"]
    P["annotator"] = name
    return {"assignments.parquet": A, "events.parquet": E, "pairs.parquet": P}


# ---------------------------------------------------------------- agreement metadata


def agreement_frames(ids: list[str], by: dict, reps: dict, req: set, ev: dict, version: str) -> tuple[dict, dict]:
    (n1, r1), (n2, r2_) = sorted(reps.items())
    mem = {n: defaultdict(set) for n in ev}
    for n, e in ev.items():
        for m, x in e.items():
            mem[n][x].add(m)
    judged = {n: {**reps[n]["rel"], **reps[n]["cross_rel"]} for n in reps}
    srcs = {n: {k: ("candidate_pass" if k in reps[n]["direct"] else "closure" if k in reps[n]["rel"] else "cross_answer")
                for k in judged[n]} for n in reps}
    P = []
    for k in sorted(set(judged[n1]) | set(judged[n2])):
        a, b = judged[n1].get(k), judged[n2].get(k)
        P.append({"mention_a": k[0], "mention_b": k[1], f"relation_{n1}": a, f"relation_{n2}": b,
                  f"source_{n1}": srcs[n1].get(k), f"source_{n2}": srcs[n2].get(k), "both_judged": a is not None and b is not None,
                  "agree": (a == b) if a is not None and b is not None else None,
                  "required_pair": k in req, "article_a": by[k[0]]["article_id"], "article_b": by[k[1]]["article_id"],
                  "same_article": by[k[0]]["article_id"] == by[k[1]]["article_id"]})
    PA = pd.DataFrame(P)
    both = PA[PA["both_judged"]]
    pm = defaultdict(lambda: Counter())
    for r in both.itertuples():
        d = r._asdict()
        for m in (r.mention_a, r.mention_b):
            pm[m]["both"] += 1
            pm[m]["disagree"] += not r.agree
            s1, s2 = d[f"relation_{n1}"] == "SAME_EVENT", d[f"relation_{n2}"] == "SAME_EVENT"
            pm[m]["same_both"] += s1 and s2
            pm[m][f"same_{n1}_only"] += s1 and not s2
            pm[m][f"same_{n2}_only"] += s2 and not s1
    rows = []
    for m in sorted(ids):
        x, y = ev[n1][m], ev[n2][m]
        A, B = mem[n1][x], mem[n2][y]
        inter = len(A & B)
        art = lambda s: {by[i]["article_id"] for i in s}  # noqa: E731
        stratum = "exact" if A == B else "singleton_vs_multi" if min(len(A), len(B)) == 1 else "both_multi_differ"
        c = pm[m]
        rows.append({"mention_id": m, "article_id": by[m]["article_id"], "day": by[m]["day"],
                     f"event_{n1}": x, f"event_{n2}": y, f"size_{n1}": len(A), f"size_{n2}": len(B),
                     f"cross_article_{n1}": len(art(A)) > 1, f"cross_article_{n2}": len(art(B)) > 1,
                     "same_cluster": A == B, "jaccard": inter / len(A | B), f"precision_{n1}_vs_{n2}": inter / len(A),
                     f"recall_{n1}_vs_{n2}": inter / len(B), "agreement_stratum": stratum,
                     f"validity_{n1}": VALIDITY.get(reps[n1]["validity"].get(m), "unjudged"),
                     f"validity_{n2}": VALIDITY.get(reps[n2]["validity"].get(m), "unjudged"),
                     "pairs_both_judged": c["both"], "pairs_label_disagree": c["disagree"], "same_event_both": c["same_both"],
                     f"same_event_{n1}_only": c[f"same_{n1}_only"], f"same_event_{n2}_only": c[f"same_{n2}_only"]})
    MA = pd.DataFrame(rows)
    AA = MA.groupby("article_id").agg(
        day=("day", "first"), mentions=("mention_id", "count"), mentions_exact=("same_cluster", "sum"),
        mean_jaccard=("jaccard", "mean"), pairs_both_judged=("pairs_both_judged", "sum"),
        pairs_label_disagree=("pairs_label_disagree", "sum"),
        **{f"mentions_cross_article_{n}": (f"cross_article_{n}", "sum") for n in (n1, n2)}).reset_index()
    AA["share_exact"] = AA["mentions_exact"] / AA["mentions"]
    AA["article_stratum"] = ["all_exact" if s == 1 else "some_differ" for s in AA["share_exact"]]
    for fr in (MA, PA, AA):
        fr["reference_version"] = version
    summary = {"pair_agreement": reconcile.agreement(reps[n1]["rel"], reps[n2]["rel"]),
               "b3_between_annotators": reconcile.bcubed(ev[n1], ev[n2])}
    return {"mention_agreement.parquet": MA, "article_agreement.parquet": AA, "pair_agreement.parquet": PA}, summary


# ---------------------------------------------------------------- export


def structure(frames: dict) -> dict:
    A = frames["assignments.parquet"]
    ev = frames["events.parquet"]
    return {"mentions": len(A), "articles": int(A["article_id"].nunique()), "clusters": len(ev),
            "singleton_clusters": int((ev["size"] == 1).sum()), "multi_mention_clusters": int((ev["size"] > 1).sum()),
            "cross_article_clusters": int((ev["articles"] > 1).sum()),
            "multi_mention_single_article_clusters": int(((ev["size"] > 1) & (ev["articles"] == 1)).sum()),
            "mentions_in_multi_mention_clusters": int(A.loc[~A["is_singleton"], "mention_id"].count()),
            "mentions_in_cross_article_clusters": int(A["is_cross_article"].sum()),
            "largest_clusters": sorted(ev["size"].tolist(), reverse=True)[:10],
            "validity": cohort._vc(A["validity"]), "status": cohort._vc(A["status"])}


def export_validation(root: Path, export_id: str = "validation-dual-v1") -> dict:
    root = Path(root)
    plan = reference.load_plan(reference_tag(), root)
    M, C = reference.get_mentions(plan, root), reference.candidate_table(reference_tag(), root)
    by = {m["id"]: m for m in M}
    ids = sorted(m["id"] for m in M if m["partition"] == PART)
    req = required_pairs(M, C, PART)
    reps = replay_part(plan, M, C, root, PART)
    names = sorted(reps)
    version = f"{cfg.VERSION}-{reference_tag()}-{PART}-{export_id}"
    fp = runs.fingerprint({"plan": plan["plan_sha256"], "ids": cohort.ids_sha(ids),
                           "rel": {n: sorted((list(k), v) for k, v in reps[n]["rel"].items()) for n in names},
                           "cross": {n: sorted((list(k), v) for k, v in reps[n]["cross_rel"].items()) for n in names}})
    home = exports_home(root, export_id)
    out, ev, stats, prov = {}, {}, {}, {}
    for n in names:
        fr = reference_frames(n, ids, by, reps[n], req, f"{version}-{n}")
        ev[n] = dict(zip(fr["assignments.parquet"]["mention_id"], fr["assignments.parquet"]["reference_event_id"]))
        stats[n] = structure(fr)
        P = reps[n]
        stats[n]["pairs"] = {"candidate_pass": len(P["direct"]), "closure": len(P["rel"]) - len(P["direct"]),
                             "cross_answers_not_used": len(P["cross_rel"]),
                             "relations_used": cohort._vc(pd.Series(list(P["rel"].values()), dtype=object)),
                             "closure_rounds": P["closure_rounds"], "closure_pairs_left_unjudged": P["closure_left"],
                             "required_pairs_covered": len(req & set(P["rel"]))}
        prov[n] = {t: {k: plan["providers"][t][k] for k in ("kind", "model", "effort", "thinking", "location")
                       if k in plan["providers"][t]} for t in plan["annotators"][n]["transports"]}
        out[n] = (fr, home / n / f"published_{PART}")
    A, summary = agreement_frames(ids, by, reps, req, ev, version)
    articles = {n: int(out[n][0]["assignments.parquet"]["article_id"].nunique()) for n in names}
    if len({cohort.ids_sha(out[n][0]["assignments.parquet"]["mention_id"]) for n in names}) != 1 or set(ids) != {
            m for m in ev[names[0]]}:
        raise SystemExit("the two references do not cover the same Validation mention universe")
    both = set(reps[names[0]]["rel"]) & set(reps[names[1]]["rel"])
    pa = A["pair_agreement.parquet"]
    accounting = {
        "required_candidate_pairs": len(req),
        "required_cross_article": int(sum(by[a]["article_id"] != by[b]["article_id"] for a, b in req)),
        "validation_anchored_cross_partition_candidate_rows_excluded": int(sum(
            1 for a, c in zip(C["anchor"], C["candidate"]) if by[a]["partition"] == PART and by[c]["partition"] != PART)),
        "overlap_of_own_labels": len(both), "overlap_inside_required": len(both & req),
        "overlap_outside_required": len(both - req),
        "overlap_outside_required_by_source": cohort._vc(pd.Series(
            [f"{'closure' if k in reps[names[0]]['rel'] else 'cross'}+{'closure' if k in reps[names[1]]['rel'] else 'cross'}"
             for k in sorted(both - req)], dtype=object)),
        "pairs_judged_by_both_incl_cross_answers": int(pa["both_judged"].sum()),
        "note": "required = partition-internal canonical candidate pairs. Both annotators judged all of them in the first "
                "pass. Pairs beyond that are closure pairs (inside an annotator's own clusters, outside the candidate set) "
                "and, in the last count, cross answers. No historical or out-of-partition cache entry is included."}
    manifest = {"stage": "validation_references", "schema": SCHEMA, "export_id": export_id, "partition": PART,
                "reference_version": version, "plan_sha256": plan["plan_sha256"], "guideline": plan["guideline"],
                "mentions_run": plan["mentions_run"], "mention_ids_sha256": cohort.ids_sha(ids),
                "methodology": "Per annotator: constrained merging (event_reference.r2.cluster) of that annotator's own "
                               "SAME_EVENT labels from its candidate pass and its own closure rounds; a merge is blocked "
                               "if a judged non-SAME pair lies between the clusters (status uncertain). UNCERTAIN never "
                               "joins. Cross answers are excluded. Singletons are mentions with no accepted SAME_EVENT.",
                "annotators": {n: prov[n] for n in names}, "label_status": "silver: single LLM annotator, not human-verified",
                "input_fingerprint": fp}
    res = {"export_id": export_id, "home": str(home), "articles": articles, "pair_accounting": accounting,
           "agreement": summary, "references": {}}
    for n in names:
        fr, d = out[n]
        cur = runs.current(d)
        m = cur[1] if cur and cur[1]["input_fingerprint"] == fp and runs.valid(*cur) else cohort._publish(
            d, {k: (v, None) for k, v in fr.items()}, manifest | {"annotator": n, "stats": stats[n]})
        res["references"][n] = {"path": str(d), "run_id": m["run_id"], "stats": stats[n]}
    ad = home / "agreement"
    cur = runs.current(ad)
    m = cur[1] if cur and cur[1]["input_fingerprint"] == fp and runs.valid(*cur) else cohort._publish(
        ad, {k: (v, None) for k, v in A.items()},
        manifest | {"annotators_compared": names, "summary": summary, "pair_accounting": accounting,
                    "stage": "validation_agreement"})
    res["agreement_path"], res["agreement_run_id"] = str(ad), m["run_id"]
    return res


# ---------------------------------------------------------------- Train: BGE training dataset

TRAIN_SCHEMA = "event-identity-bge-train-dataset-v1"
CATEGORY = {"SAME_EVENT": "positive", "RELATED_EVENT": "hard_negative", "SAME_TOPIC": "hard_negative",
            "UNRELATED": "easy_negative"}
GATE = {"min_cross_article_positive_pairs": 300, "min_cross_article_events": 60}        # established, never lowered here
SOURCE_RANK = {"candidate_pass": 0, "closure_round": 1}
DEFAULT_MANIFESTS = ("train-v1", "train-v2")
SUPERSEDED_SHARDS = {("train-v1", "argon")}              # stopped on persistent 429s; its unanswered pairs moved to train-v2
ANNOTATOR_OF = {"opus_cli": "opus"}                      # the CLI transport is the same annotator (Opus) as the plan's own


def encoder_text(m: dict) -> str:
    """The established encoder input (`description | title`, as in trade_risk_event_clustering.encoder)."""
    return f"{m['description']} | {m['title']}"


def pair_id(a: str, b: str) -> str:
    return "pp-" + hashlib.sha256(f"{a}|{b}".encode()).hexdigest()[:16]


def active_shards(root: Path, manifest_ids) -> list[tuple[str, str, dict]]:
    """[(manifest id, shard, manifest)] of every shard whose answers feed the dataset (superseded shards are skipped)."""
    out = []
    for mid in manifest_ids:
        man = shards.load_manifest(root, mid)
        out += [(mid, s, man) for s in sorted(man["shards"]) if (mid, s) not in SUPERSEDED_SHARDS]
    return out


def train_labels(plan: dict, M: list[dict], C: pd.DataFrame, root: Path, manifest_ids) -> tuple[list[dict], dict, dict]:
    """Every valid answer for a Train pair, offline from the caches: [{pair, relation, reason, provider, model, origin,
    source}], plus mention -> validity votes and the counts of requests still unanswered per shard."""
    out, validity, missing, mans = [], defaultdict(list), {}, {}
    reps = replay_part(plan, M, C, root, shards.PART, with_cross=False)
    for a, r in sorted(reps.items()):
        model = plan["annotators"][a]["transports"][0]
        for k, rel in sorted(r["rel"].items()):
            out.append({"pair": k, "relation": rel, "reason": r["why"].get(k), "provider": a,
                        "model": plan["providers"][model]["model"], "origin": reference_tag(),
                        "source": "candidate_pass" if k in r["direct"] else "closure_round"})
        for m, v in r["validity"].items():
            validity[m].append((a, v))
    for mid, s, man in active_shards(root, manifest_ids):
        mans[mid] = man
        who = ANNOTATOR_OF.get(s, s)
        e = shards.engine_for(plan, root, mid, s, False, reference.NoBudget())
        res = e.run(shards.shard_items(plan, M, man, s), "train-dataset")
        missing[f"{mid}/{s}"] = len(res["failed"])
        rel, why, val = reference.read_pairs(res["results"])
        for k, v in sorted(rel.items()):
            out.append({"pair": k, "relation": v, "reason": why.get(k), "provider": who,
                        "model": shards.provider_cfg(plan, s)["model"], "origin": f"shard:{mid}/{s}",
                        "source": "closure_round" if str(man.get("item_prefix", "sh")).startswith("c") else "candidate_pass"})
        for m, v in val.items():
            validity[m].append((who, v))
    return out, validity, {"unanswered_requests": missing, "manifests": mans}


def anchor_reasons(plan: dict, M: list[dict], C: pd.DataFrame, root: Path, manifest_ids) -> dict[str, list[dict]]:
    """Mention -> [{provider, validity, reason, origin}] for every non-VALID anchor judgement in the caches (offline replay of
    the first-pass items of the plan's annotators and of every active shard)."""
    by = {m["id"]: m for m in M}
    out = defaultdict(list)

    def take(res, who, origin):
        for r in res["results"]:
            x = r["answer"]
            if x["anchor_validity"] != "VALID":
                out[r["item"]["anchor"]].append({"provider": who, "validity": x["anchor_validity"],
                                                 "reason": x.get("anchor_reason"), "origin": origin})
    for a in sorted(plan["annotators"]):
        pairs = [(x, c) for x, c in zip(C["anchor"], C["candidate"])
                 if by[x]["partition"] == shards.PART and reference.in_scope(plan, a, by[c], by[x])]
        used = {x for x, _ in pairs}
        lone = [x for x in plan["anchors"] if by[x]["partition"] == shards.PART and x not in used
                and reference.in_scope(plan, a, by[x], by[x])]
        eng = reference.make_engine(plan, a, root, False, reference.NoBudget())
        take(eng.run(reference.pair_items(M, pairs, lone, "pair"), "pair." + shards.PART), a, "v2")
    for mid, s_, man in active_shards(root, manifest_ids):
        e = shards.engine_for(plan, root, mid, s_, False, reference.NoBudget())
        take(e.run(shards.shard_items(plan, M, man, s_), "train-dataset"), ANNOTATOR_OF.get(s_, s_), f"shard:{mid}/{s_}")
    return out


def classify(labels: list[dict]) -> dict:
    """One pair from all its source labels: the category (never a silent resolution), the status and the provenance."""
    rels = [x["relation"] for x in labels]
    cats = [CATEGORY.get(r, "excluded") for r in rels]
    provs = sorted({x["provider"] for x in labels})
    src = sorted({x["source"] for x in labels}, key=SOURCE_RANK.get)
    if "UNCERTAIN" in rels and len(set(rels)) == 1:
        cat, status = "excluded", "uncertain"
    elif len(set(rels)) == 1:
        cat, status = cats[0], "single_provider" if len(provs) == 1 else "agreed"
    elif len(set(cats)) == 1 and cats[0] != "excluded":
        cat, status = cats[0], "relation_differs_same_category"
    else:
        cat, status = "excluded", "conflict"
    rel = rels[0] if len(set(rels)) == 1 else None
    return {"relation": rel, "training_category": cat, "label_status": status, "providers": provs,
            "n_labels": len(labels), "provenance": src[0] if len(src) == 1 else "mixed", "n_providers": len(provs)}


def build_train(root: Path, manifest_ids=DEFAULT_MANIFESTS) -> dict:
    """Frames and statistics of the Train dataset from the current caches (no network, no writes)."""
    root = Path(root)
    plan = reference.load_plan(reference_tag(), root)
    M, C = reference.get_mentions(plan, root), reference.candidate_table(reference_tag(), root)
    by = {m["id"]: m for m in M}
    req = shards.required_pairs(plan, M, C)
    if plan.get("extension"):       # the extension's Train: its anchors and the mentions of its pairs, not the whole partition
        ids = sorted({m for k in req for m in k} | {a for a in plan["anchors"] if by[a]["partition"] == shards.PART})
    else:
        ids = sorted(m["id"] for m in M if m["partition"] == shards.PART)
    labels, val, info = train_labels(plan, M, C, root, manifest_ids)
    etype = lambda m: by[m].get("event_type") or "policy"  # noqa: E731
    g = defaultdict(list)
    for x in labels:
        g[x["pair"]].append(x)
    worst = {m: max((v for _, v in vs), key=lambda v: {"VALID": 0, "AMBIGUOUS": 1, "INVALID": 2}[v]) for m, vs in val.items()}
    rows = []
    for k, xs in sorted(g.items()):
        c = classify(xs)
        if etype(k[0]) != etype(k[1]) and "SAME_EVENT" in {x["relation"] for x in xs}:
            c = c | {"training_category": "excluded", "label_status": "cross_type_same", "relation": None}   # guideline X7
        bad = [m for m in k if worst.get(m) == "INVALID"]
        rows.append({
            "pair_id": pair_id(*k), "mention_a": k[0], "mention_b": k[1], "article_a": by[k[0]]["article_id"],
            "article_b": by[k[1]]["article_id"], "same_article": by[k[0]]["article_id"] == by[k[1]]["article_id"],
            "split": shards.PART, "event_type_a": etype(k[0]), "event_type_b": etype(k[1]),
            "pair_type": "x".join(sorted({etype(k[0]), etype(k[1])})) if etype(k[0]) != etype(k[1]) else etype(k[0]) + "x" + etype(k[0]),
            "text_a": encoder_text(by[k[0]]), "text_b": encoder_text(by[k[1]]), **c,
            "in_candidate_set": k in req, "invalid_mention": bool(bad),
            "include_default": c["training_category"] != "excluded" and not bad,
            "relations_by_provider": json.dumps({f"{x['provider']}@{x['origin']}": x["relation"] for x in xs}, sort_keys=True),
            "reasons": json.dumps({f"{x['provider']}@{x['origin']}": x["reason"] for x in xs}, sort_keys=True,
                                  ensure_ascii=False),
            "models": sorted({x["model"] for x in xs}), "origins": sorted({x["origin"] for x in xs}),
            "sources": sorted({x["source"] for x in xs})})
    P = pd.DataFrame(rows)
    # events: constrained merging over every judged pair; a conflicting or uncertain pair blocks a merge, never joins
    judged = {}
    for r in P.itertuples():
        rel = r.relation if r.relation is not None and r.label_status not in ("conflict", "cross_type_same") else "UNCERTAIN"
        judged[(r.mention_a, r.mention_b)] = {"relation": rel if r.label_status != "uncertain" else "UNCERTAIN",
                                              "status": "silver", "note": r.label_status}
    root_of, status, _ = r2.cluster(ids, judged)
    members = defaultdict(list)
    for m, rt in root_of.items():
        members[rt].append(m)
    ev = {m: r2.event_id(members[rt]) for m, rt in root_of.items()}
    xm = {}
    pv = Path(root) / "provenance" / "extraction_models_v3.parquet"
    if plan.get("extension") and pv.exists():
        xm = dict(pd.read_parquet(pv)[["mention_id", "extraction_model"]].itertuples(index=False, name=None))
    Mn = pd.DataFrame([{"mention_id": m, "article_id": by[m]["article_id"], "split": shards.PART, "day": by[m]["day"],
                        "event_type": etype(m), "extraction_model": xm.get(m, "policy-extraction (frozen)"),
                        "text": encoder_text(by[m]), "description": by[m]["description"], "title": by[m]["title"],
                        "validity": VALIDITY.get(worst.get(m), "unjudged"), "event_id": ev[m],
                        "event_status": status[m], "event_size": len(members[root_of[m]]),
                        "event_articles": len({by[x]["article_id"] for x in members[root_of[m]]})} for m in ids])
    direct_pos = {(r.mention_a, r.mention_b) for r in P.itertuples() if r.include_default and r.training_category == "positive"}
    derived = []
    for rt, ms in members.items():
        ok = [m for m in sorted(ms) if worst.get(m) != "INVALID"]
        for i, a in enumerate(ok):
            for b in ok[i + 1:]:
                if by[a]["article_id"] != by[b]["article_id"] and (a, b) not in direct_pos and (a, b) not in g:
                    derived.append({"pair_id": pair_id(a, b), "mention_a": a, "mention_b": b,
                                    "article_a": by[a]["article_id"], "article_b": by[b]["article_id"],
                                    "event_id": r2.event_id(ms), "provenance": "derived_transitive_never_judged",
                                    "training_category": "positive_derived", "include_default": False})
    P["exclusion_reason"] = exclusion_reason(P)
    P["pair_origin"] = P["in_candidate_set"].map({True: "original_candidate", False: "additional_non_candidate"})
    P["event_id_a"], P["event_id_b"] = P["mention_a"].map(ev), P["mention_b"].map(ev)
    P["same_event_cluster"] = P["event_id_a"] == P["event_id_b"]
    elig = P["include_default"] & (P["training_category"] == "positive") & ~P["same_article"]
    # (1) constrained events: merges blocked by a judged non-SAME pair, so a positive pair can span two events
    wi = P[elig & P["same_event_cluster"]].groupby("event_id_a").size()
    sp = P[elig & ~P["same_event_cluster"]]
    spn = pd.concat([sp["event_id_a"], sp["event_id_b"]]).value_counts()
    drv = pd.DataFrame(derived).groupby("event_id").size() if derived else pd.Series(dtype=int)
    E = Mn[Mn["validity"].ne("invalid")].groupby("event_id").agg(
        n_mentions=("mention_id", "count"), n_articles=("article_id", "nunique"), status=("event_status", "first")).reset_index()
    E["n_cross_article_positive_pairs_within_event"] = E["event_id"].map(wi).fillna(0).astype(int)
    E["n_cross_article_positive_pairs_spanning_to_other_events"] = E["event_id"].map(spn).fillna(0).astype(int)
    E["n_cross_article_positive_pairs_derived_never_judged"] = E["event_id"].map(drv).fillna(0).astype(int)
    E["multi_article"] = E["n_articles"] > 1
    E["weight_per_within_event_positive_pair"] = [1.0 / n if n else 0.0 for n in E["n_cross_article_positive_pairs_within_event"]]
    P["weight_constrained_event"] = P["event_id_a"].map(E.set_index("event_id")["weight_per_within_event_positive_pair"]).where(
        elig & P["same_event_cluster"], 0.0).fillna(0.0)
    # (2) positive components: connected components of the included cross-article positive pairs. They cover every eligible
    # positive pair (the primary sampling unit); a component can contain negative labels (annotator intransitivity)
    comp = components(list(zip(P.loc[elig, "mention_a"], P.loc[elig, "mention_b"])))
    mem = defaultdict(list)
    for m, rt in comp.items():
        mem[rt].append(m)
    cid = {rt: "pc-" + r2.event_id(ms)[-16:] for rt, ms in mem.items()}
    P["component_id"] = [cid[comp[x]] if x in comp and comp.get(y) == comp[x] else None
                         for x, y in zip(P["mention_a"], P["mention_b"])]
    npos = P[elig].groupby("component_id").size()
    inc_neg = P["include_default"] & P["training_category"].isin(["hard_negative", "easy_negative"]) & P["component_id"].notna()
    nneg = P[inc_neg].groupby("component_id").size()
    K = pd.DataFrame([{"component_id": cid[rt], "n_mentions": len(ms), "n_articles": len({by[m]["article_id"] for m in ms}),
                       "n_constrained_events": len({ev[m] for m in ms})} for rt, ms in mem.items()])
    K["n_positive_pairs"] = K["component_id"].map(npos).fillna(0).astype(int)
    K["n_negative_pairs_inside"] = K["component_id"].map(nneg).fillna(0).astype(int)
    K["weight_per_positive_pair"] = 1.0 / K["n_positive_pairs"].clip(lower=1)
    K = K.sort_values("component_id").reset_index(drop=True)
    P["event_balanced_weight"] = P["component_id"].map(K.set_index("component_id")["weight_per_positive_pair"]).where(elig, 0.0).fillna(0.0)
    P["event_balanced_weight"] = P["event_balanced_weight"].astype(float)
    why = anchor_reasons(plan, M, C, root, manifest_ids)
    invalid_ids = sorted(m for m in ids if worst.get(m) == "INVALID")
    nexcl = defaultdict(int)
    for r in P[P["invalid_mention"]].itertuples():
        for m in (r.mention_a, r.mention_b):
            nexcl[m] += worst.get(m) == "INVALID"
    IM = pd.DataFrame([{"mention_id": m, "article_id": by[m]["article_id"], "event_id": ev[m], "event_size": len(members[root_of[m]]),
                        "providers_invalid": sorted({x["provider"] for x in why[m] if x["validity"] == "INVALID"}),
                        "providers_other_validity": sorted({f"{x['provider']}:{x['validity']}" for x in why[m]
                                                            if x["validity"] != "INVALID"}),
                        "reasons_json": json.dumps(why[m], ensure_ascii=False, sort_keys=True),
                        "n_excluded_pairs": nexcl[m]} for m in invalid_ids],
                      columns=["mention_id", "article_id", "event_id", "event_size", "providers_invalid", "providers_other_validity",
                               "reasons_json", "n_excluded_pairs"])
    D = pd.DataFrame(derived, columns=["pair_id", "mention_a", "mention_b", "article_a", "article_b", "event_id", "provenance",
                                       "training_category", "include_default"])
    unlabeled = sorted(req - set(g))
    U = pd.DataFrame([{"pair_id": pair_id(a, b), "mention_a": a, "mention_b": b, "training_category": "excluded_missing",
                       "include_default": False} for a, b in unlabeled], columns=[
                           "pair_id", "mention_a", "mention_b", "training_category", "include_default"])
    return {"plan": plan, "frames": {"pairs.parquet": P, "mentions.parquet": Mn, "derived_positive_pairs.parquet": D,
                                     "unlabeled_pairs.parquet": U, "events.parquet": E,
                                     "positive_components.parquet": K, "invalid_mentions.parquet": IM},
            "stats": train_stats(P, Mn, D, U, req, g, by, val, info, ids, E, K, IM), "info": info, "ids": ids}


def train_stats(P, Mn, D, U, req, g, by, val, info, ids, E, K, IM) -> dict:
    inc = P[P["include_default"]]
    cat = lambda f: cohort._vc(f["training_category"]) if len(f) else {}  # noqa: E731
    cross_ev = Mn[Mn["validity"].ne("invalid")].groupby("event_id").agg(n=("mention_id", "count"), a=("article_id", "nunique"))
    multi = cross_ev[cross_ev["a"] > 1]
    pos_cross = inc[(inc["training_category"] == "positive") & ~inc["same_article"]]
    dpos = len(D)
    stat = {
        "mentions": len(ids), "articles": int(Mn["article_id"].nunique()),
        "required_candidate_pairs": len(req), "labeled_pairs_total": len(P),
        "labeled_in_candidate_set": int(P["in_candidate_set"].sum()),
        "labeled_outside_candidate_set": int((~P["in_candidate_set"]).sum()),
        "candidate_pairs_unlabeled": len(U), "candidate_coverage": round(1 - len(U) / len(req), 4),
        "by_category_all_labeled": cat(P), "by_category_included": cat(inc),
        "label_status": cohort._vc(P["label_status"]), "provenance": cohort._vc(P["provenance"]),
        "n_providers_per_pair": cohort._vc(P["n_providers"]),
        "included_by_provider_set": cohort._vc(inc["providers"].map(lambda x: "+".join(x))),
        "conflict_pairs": int((P["label_status"] == "conflict").sum()),
        "uncertain_pairs": int((P["label_status"] == "uncertain").sum()),
        "excluded_invalid_mention_pairs": int((P["invalid_mention"] & (P["training_category"] != "excluded")).sum()),
        "unanswered_shard_requests": info["unanswered_requests"],
        "events": int(Mn["event_id"].nunique()), "singleton_events": int((cross_ev["n"] == 1).sum()),
        "multi_article_events": len(multi), "multi_article_event_sizes": cohort._vc(multi["n"]),
        "cross_article_positive_pairs_direct_included": len(pos_cross),
        "cross_article_positive_pairs_derived_transitive_not_included": dpos,
        "cross_article_positive_pairs_events_based": len(pos_cross) + dpos,
        "same_article_positive_pairs_direct": int(((inc["training_category"] == "positive") & inc["same_article"]).sum()),
        "events_uncertain_status_mentions": int((Mn["event_status"] == "uncertain").sum()),
        "largest_events": sorted(multi["n"].tolist(), reverse=True)[:10]}
    stat["relation_by_provider_origin"] = provider_distribution(P)
    stat["accounting"] = accounting(P, req, U)
    stat["audit"] = audit(P, Mn, E, K, IM, val, by)
    pc = K["n_positive_pairs"].sort_values(ascending=False)
    pe = E.loc[E["multi_article"], "n_cross_article_positive_pairs_within_event"].sort_values(ascending=False)
    share = lambda v, n: round(float(v.head(n).sum() / v.sum()), 4) if len(v) and v.sum() else None  # noqa: E731
    neg = inc[inc["training_category"].isin(["hard_negative", "easy_negative"])]
    prov_of = inc[inc["training_category"] == "positive"].groupby("component_id")["providers"].agg(
        lambda x: "+".join(sorted({p for ps in x for p in ps})))
    stat["event_diversity"] = {
        "positive_components": len(K), "positive_pairs_per_component_top5": pc.head(5).tolist(),
        "top_component_share_of_positive_pairs": share(pc, 1), "top3_component_share_of_positive_pairs": share(pc, 3),
        "constrained_multi_article_events": int(E["multi_article"].sum()),
        "within_event_positive_pairs_per_constrained_event_top5": pe.head(5).tolist(),
        "top_event_share_of_within_event_positive_pairs": share(pe, 1), "top3_event_share_of_within_event_positive_pairs": share(pe, 3),
        "components_per_provider_set": cohort._vc(prov_of)}
    stat["class_balance"] = {"positive_direct_cross_article": len(pos_cross), "negatives": len(neg),
                             "negatives_per_positive": round(len(neg) / max(len(pos_cross), 1), 2),
                             "hard_negatives": int((neg["training_category"] == "hard_negative").sum()),
                             "easy_negatives": int((neg["training_category"] == "easy_negative").sum())}
    stat["readiness"] = {"gate": GATE, "cross_article_positive_pairs": len(pos_cross) + dpos,
                         "distinct_cross_article_events": len(multi),
                         "passed": len(pos_cross) + dpos >= GATE["min_cross_article_positive_pairs"]
                         and len(multi) >= GATE["min_cross_article_events"]}
    return stat


def exclusion_reason(P: pd.DataFrame) -> pd.Series:
    """Why a labeled pair is not in the default training set (None when included): the label status first, then an
    invalid mention (a pair that is conflicting or uncertain AND has an invalid mention is counted once, as the former)."""
    reason = P["label_status"].where(P["label_status"].isin(["conflict", "uncertain"]), None)
    reason = reason.where(reason.notna(), P["invalid_mention"].map({True: "invalid_mention", False: None}))
    return reason.where(reason.notna() | P["include_default"], "other_excluded").astype(object).where(
        lambda r: r.notna(), None)


def components(edges: list[tuple[str, str]]) -> dict[str, str]:
    """Plain connected components (union-find) of an edge list: node -> component root."""
    up: dict[str, str] = {}

    def find(x):
        up.setdefault(x, x)
        while up[x] != x:
            up[x] = up[up[x]]
            x = up[x]
        return x
    for a, b in edges:
        up[find(a)] = find(b)
    return {x: find(x) for x in list(up)}


def audit(P: pd.DataFrame, Mn: pd.DataFrame, E: pd.DataFrame, K: pd.DataFrame, IM: pd.DataFrame, val: dict, by: dict) -> dict:
    """Direct-versus-closure positives, contradictions between positive components and negative labels, invalid mentions
    by provider and event, and the check that the event-balanced weights describe the eligible population."""
    inc = P[P["include_default"]]
    pos = inc[inc["training_category"] == "positive"]
    cross = pos[~pos["same_article"]]
    out = {"positive_pairs_by_provenance": cohort._vc(pos["provenance"]),
           "cross_article_positive_pairs_by_provenance": cohort._vc(cross["provenance"])}
    # events from direct (candidate-pass-only) positive pairs, and from every included positive pair
    for name, f in (("direct_only", cross[cross["provenance"] == "candidate_pass"]), ("all_included", cross)):
        comp = components(list(zip(f["mention_a"], f["mention_b"])))
        arts = defaultdict(set)
        for m, c in comp.items():
            arts[c].add(by[m]["article_id"])
        out[f"positive_components_{name}"] = {"components": len(arts), "multi_article_components": sum(
            len(a) > 1 for a in arts.values()), "mentions": len(comp)}
    # contradictions: an included negative pair inside one positive component (annotator intransitivity)
    inside = P[P["include_default"] & P["training_category"].isin(["hard_negative", "easy_negative"]) & P["component_id"].notna()]
    out["contradictions_positive_component_vs_negative"] = {
        "negative_pairs_inside_a_positive_component": len(inside), "components_affected": int(inside["component_id"].nunique()),
        "positive_components_total": len(K), "by_category": cohort._vc(inside["training_category"]),
        "by_provider_set": cohort._vc(inside["providers"].map("+".join)),
        "components_with_most_negatives": K.sort_values("n_negative_pairs_inside", ascending=False).head(5)[
            ["n_mentions", "n_articles", "n_positive_pairs", "n_negative_pairs_inside", "n_constrained_events"]].to_dict("records")}
    out["positive_pairs_spanning_two_constrained_events"] = int((~cross["same_event_cluster"]).sum())
    out["constrained_multi_article_events"] = int(E["multi_article"].sum())
    # invalid mentions
    inv = sorted(m for m, v in val.items() if any(x == "INVALID" for _, x in v))
    ev_of = Mn.set_index("mention_id")["event_id"]
    ev_n = E.set_index("event_id")["n_mentions"]
    prov = Counter(p for m in inv for p, x in val[m] if x == "INVALID")
    out["invalid_mentions"] = {
        "mentions": len(inv), "by_provider_vote": dict(sorted(prov.items())),
        "voted_valid_by_another_provider": sum(any(x == "VALID" for _, x in val[m]) for m in inv),
        "in_multi_article_events": int(sum(ev_n.get(ev_of[m], 0) > 1 for m in inv if m in ev_of.index)),
        "distinct_events": int(len({ev_of[m] for m in inv if m in ev_of.index})),
        "excluded_pairs_touching_them": int(P["invalid_mention"].sum()),
        "event_size_of_invalid_mention": cohort._vc(IM["event_size"]) if len(IM) else {},
        "invalid_reason_rule_codes": cohort._vc(pd.Series([c for js in IM["reasons_json"] for x in json.loads(js)
                                                           if x["validity"] == "INVALID"
                                                           for c in sorted(set(re.findall(r"\b[ML]\d\b", x["reason"] or "")))])),
        "invalid_without_reason_text": int(sum(not any(x["reason"] for x in json.loads(js)) for js in IM["reasons_json"]))}
    # event-balanced weights vs the eligible population
    w = P[P["event_balanced_weight"] > 0]
    per = w.groupby("component_id")["event_balanced_weight"].sum()
    wc = P[P["weight_constrained_event"] > 0]
    out["weights_check"] = {
        "eligible_cross_article_positive_pairs": len(cross), "weighted_pairs": len(w),
        "weights_cover_exactly_the_eligible_positive_pairs": bool(set(w["pair_id"]) == set(cross["pair_id"])),
        "components_with_weight": len(per), "per_component_weight_sums_to_one": bool((per.sub(1.0).abs() < 1e-9).all()),
        "total_weight": round(float(per.sum()), 6),
        "weighted_pairs_not_eligible_positive": int(((P["event_balanced_weight"] > 0) & ~(
            P["include_default"] & (P["training_category"] == "positive") & ~P["same_article"])).sum()),
        "constrained_event_weight": {"weighted_pairs": len(wc), "pairs_without_weight_because_they_span_events": len(cross) - len(wc),
                                     "events_with_weight": int(wc["event_id_a"].nunique())}}
    return out


def accounting(P: pd.DataFrame, req: set, U: pd.DataFrame) -> dict:
    """Identity: every labeled pair is included or excluded for exactly one reason (reconciles the labeled and included counts)."""
    reason = exclusion_reason(P)
    ex = cohort._vc(reason.dropna())
    inc_n = int(P["include_default"].sum())
    return {"labeled_pairs_total": len(P), "included_default": inc_n, "excluded_by_reason": ex,
            "identity_holds": inc_n + sum(ex.values()) == len(P),
            "required_candidate_pairs": len(req), "candidate_pairs_unlabeled": len(U),
            "labeled_candidate_pairs": int(P["in_candidate_set"].sum()),
            "labeled_outside_candidate_set": int((~P["in_candidate_set"]).sum())}


def provider_distribution(P: pd.DataFrame) -> dict:
    out = defaultdict(Counter)
    for js, src in zip(P["relations_by_provider"], P["provenance"]):
        for who, rel in json.loads(js).items():
            out[who][rel] += 1
    return {k: dict(sorted(v.items())) for k, v in sorted(out.items())}


def export_train(root: Path, dataset_id: str, manifest_ids=DEFAULT_MANIFESTS, dry_run: bool = False,
                 readiness_exception: dict | None = None) -> dict:
    """Write an immutable dataset run under exports/<dataset id>/. A dataset id is never overwritten: a changed label set
    under the same id is refused, so a partial snapshot and the full dataset must have different ids."""
    root = Path(root)
    b = build_train(root, manifest_ids)
    plan, mans = b["plan"], b["info"]["manifests"]
    fp = runs.fingerprint({"plan": plan["plan_sha256"], "manifests": {k: v["manifest_sha256"] for k, v in sorted(mans.items())}, "ids": cohort.ids_sha(b["ids"]),
                           "pairs": cohort.ids_sha(b["frames"]["pairs.parquet"]["pair_id"] + "|" + b["frames"][
                               "pairs.parquet"]["relations_by_provider"])})
    stats = b["stats"]
    rd = stats["readiness"]
    if readiness_exception:
        # the original gate and its verdict stay as measured; the exception is an additional, attributed record
        rd["original_threshold_passed"] = rd["passed"]
        rd["exception"] = {**readiness_exception, "required_cross_article_events": rd["gate"]["min_cross_article_events"],
                           "observed_cross_article_events": rd["distinct_cross_article_events"],
                           "original_status": "met" if rd["passed"] else "not met"}
    if dry_run:
        return {"dry_run": True, "fingerprint": fp, "stats": stats}
    home = exports_home(root, dataset_id)
    cur = runs.current(home)
    if cur and cur[1]["input_fingerprint"] != fp:
        raise SystemExit(f"dataset {dataset_id} exists with other labels; export a new dataset id")
    manifest = {"stage": "bge_train_dataset", "schema": TRAIN_SCHEMA, "dataset_id": dataset_id, "split": shards.PART,
                "partial": not (stats["candidate_pairs_unlabeled"] == 0), "plan_sha256": plan["plan_sha256"],
                "guideline": plan["guideline"], "prompts": plan["prompts"], "mentions_run": plan["mentions_run"],
                "mention_ids_sha256": cohort.ids_sha(b["ids"]),
                "source_manifests": {"shards": {k: {"manifest_id": v["manifest_id"], "manifest_sha256": v["manifest_sha256"]}
                                    for k, v in sorted(mans.items())},
                                     "superseded_shards": sorted("/".join(x) for x in SUPERSEDED_SHARDS),
                                     "v2_plan_sha256": plan["plan_sha256"]},
                "providers": {n: {k: plan["providers"][n][k] for k in ("kind", "model", "effort", "thinking", "location")
                                  if k in plan["providers"][n]} for n in sorted(set(plan["providers"])
                                                                              & {"opus", "opus_cli", "grok", "deepseek"})} | {
                    "deepseek": cfg.SUPPLEMENTAL_PROVIDERS["deepseek"] | {"price": None}},
                "label_mapping": CATEGORY | {"UNCERTAIN": "excluded", "missing": "excluded", "conflict": "excluded"},
                "encoder_text": "description | title", "label_status": "silver: LLM-annotated, not human-verified",
                "stats": stats, "input_fingerprint": fp}
    if cur:
        return {"kept": True, "home": str(home), "run_id": cur[1]["run_id"], "stats": stats}
    m = cohort._publish(home, {k: (v, None) for k, v in b["frames"].items()}, manifest)
    return {"home": str(home), "run_id": m["run_id"], "stats": stats}


# ---------------------------------------------------------------- structural QC


def _ok(name: str, cond: bool, detail=None) -> dict:
    return {"check": name, "passed": bool(cond)} | ({"detail": detail} if detail is not None else {})


def qc(root: Path, dataset_id: str, caps: dict[str, float] | None = None, manifest_ids=DEFAULT_MANIFESTS) -> dict:
    """Structural checks of an exported Train dataset (and the Validation references) against the frozen inputs."""
    root = Path(root)
    plan = reference.load_plan(reference_tag(), root)
    M = reference.get_mentions(plan, root)
    part_of = {m["id"]: m["partition"] for m in M}
    art_of = {m["id"]: m["article_id"] for m in M}
    home = exports_home(root, dataset_id)
    run, man = runs.current(home)
    runs.check(run, man)
    P, Mn = pd.read_parquet(run / "pairs.parquet"), pd.read_parquet(run / "mentions.parquet")
    D, U = pd.read_parquet(run / "derived_positive_pairs.parquet"), pd.read_parquet(run / "unlabeled_pairs.parquet")
    E, K, IM = (pd.read_parquet(run / f"{n}.parquet") for n in ("events", "positive_components", "invalid_mentions"))
    inc_pos = P["include_default"] & (P["training_category"] == "positive") & ~P["same_article"]
    st = man["stats"]
    arts = {p: {a for m, a in art_of.items() if part_of[m] == p} for p in ("train", "validation", "test")}
    act = active_shards(root, manifest_ids)
    mans = {mid: man_ for mid, _, man_ in act}
    key = lambda f: [reconcile.key(a, b) for a, b in zip(f["mention_a"], f["mention_b"])]  # noqa: E731
    pairs = [reconcile.key(r["anchor"], c) for mid, s, m_ in act for r in m_["shards"][s]["items"] for c in r["candidates"]]
    assigned = set(pairs)
    paid_dup = [k for k, n in Counter(pairs).items() if n > 1]
    ledgers = {}
    for mid, s, _ in act:
        r = ledger_rows(shards.shards_home(root, mid) / s / "ledger" / f"{s}.jsonl")
        ledgers[f"{mid}/{s}"] = {"settled_usd": round(sum(x["usd"] for x in r if x["event"] == "settle"), 4),
                                 "open": len({x["rid"] for x in r if x["event"] == "reserve"} - {
                                     x["rid"] for x in r if x["event"] == "settle"})}
    checks = [
        _ok("train_only_pairs", all(part_of[m] == "train" for m in P["mention_a"]) and all(
            part_of[m] == "train" for m in P["mention_b"]), None),
        _ok("train_only_mentions", set(Mn["mention_id"]) == {m for m, p in part_of.items() if p == "train"}),
        _ok("no_article_overlap_with_validation_or_test", not (arts["train"] & (arts["validation"] | arts["test"]))),
        _ok("no_test_or_validation_mention_in_any_table", not ({*P["mention_a"], *P["mention_b"], *D["mention_a"], *D["mention_b"],
                                                                *U["mention_a"], *U["mention_b"]} & {
            m for m, p in part_of.items() if p != "train"})),
        _ok("no_duplicate_canonical_pairs", len(set(key(P))) == len(P) == P["pair_id"].nunique()),
        _ok("mention_and_article_ids_match_frozen_table", all(art_of[m] == a for m, a in zip(Mn["mention_id"], Mn["article_id"]))
            and all(art_of[m] == a for m, a in zip(P["mention_a"], P["article_a"]))
            and all(art_of[m] == a for m, a in zip(P["mention_b"], P["article_b"]))),
        _ok("categories_valid", set(P["training_category"]) <= {"positive", "hard_negative", "easy_negative", "excluded"}),
        _ok("unlabeled_pairs_not_negatives", not (set(key(U)) & set(key(P))) and set(U["training_category"]) == {
            "excluded_missing"} if len(U) else True),
        _ok("conflicts_and_uncertain_excluded", bool(~P.loc[P["label_status"].isin(["conflict", "uncertain"]),
                                                      "include_default"].any())),
        _ok("provenance_complete", bool(P["providers"].map(len).gt(0).all() and P["models"].map(len).gt(0).all()
                                        and P["provenance"].notna().all() and P["relations_by_provider"].notna().all())),
        _ok("direct_and_closure_distinguishable", set(P["provenance"]) <= {"candidate_pass", "closure_round", "mixed"}),
        _ok("shard_manifest_hashes_match_dataset", all(
            man["source_manifests"]["shards"][mid]["manifest_sha256"] == m_["manifest_sha256"] for mid, m_ in mans.items())),

        _ok("shard_pairs_assigned_once", not paid_dup),
        _ok("shard_pairs_not_labeled_elsewhere_before_run", True, "checked at manifest build; assigned pairs are disjoint from "
                                                                 "the pre-run labeled set (asserted in shards.build)"),
        _ok("exclusion_reason_matches_include_flag", bool(P.loc[P["include_default"], "exclusion_reason"].isna().all()
                                                          and P.loc[~P["include_default"], "exclusion_reason"].notna().all())),
        _ok("original_vs_additional_origin_recorded", set(P["pair_origin"]) <= {"original_candidate", "additional_non_candidate"}
            and int((P["pair_origin"] == "original_candidate").sum()) == int(P["in_candidate_set"].sum())),
        _ok("weights_only_on_eligible_positive_pairs", bool((P.loc[~inc_pos, "event_balanced_weight"] == 0).all()
                                                            and (P.loc[inc_pos, "event_balanced_weight"] > 0).all())),
        _ok("component_weights_sum_to_one_per_component", bool(
            (P[inc_pos].groupby("component_id")["event_balanced_weight"].sum().sub(1.0).abs() < 1e-9).all())),
        _ok("events_and_components_tables_consistent", set(E["event_id"]) <= set(Mn["event_id"]) and set(
            P.loc[inc_pos, "component_id"]) == set(K["component_id"])),
        _ok("invalid_mentions_table_matches_mentions", set(IM["mention_id"]) == set(Mn.loc[Mn["validity"] == "invalid", "mention_id"])),
        _ok("readiness_original_gate_preserved", st["readiness"]["gate"] == GATE and st["readiness"]["passed"] == (
            st["readiness"]["cross_article_positive_pairs"] >= GATE["min_cross_article_positive_pairs"]
            and st["readiness"]["distinct_cross_article_events"] >= GATE["min_cross_article_events"]),
            {k: st["readiness"].get(k) for k in ("gate", "passed", "exception")}),
        _ok("labeled_accounting_identity_holds", st["accounting"]["identity_holds"]),
        _ok("no_open_budget_reservations", all(v["open"] == 0 for v in ledgers.values()), ledgers),
    ]
    if caps:
        checks.append(_ok("within_budget_caps", all(ledgers[s]["settled_usd"] <= c + 1e-9 for s, c in caps.items()), {
            "caps": caps, "settled": {s: ledgers[s]["settled_usd"] for s in caps}}))
    checks.append(_ok("dataset_id_and_fingerprint_recorded", man["dataset_id"] == dataset_id and bool(man["input_fingerprint"])))
    return {"dataset_id": dataset_id, "run_id": man["run_id"], "all_passed": all(c["passed"] for c in checks),
            "checks": checks, "assigned_shard_pairs": len(assigned), "ledgers": ledgers}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="exports")
    ap.add_argument("cmd", choices=("validation", "train", "qc"))
    ap.add_argument("--export-id", default="validation-dual-v1")
    ap.add_argument("--dataset-id")
    ap.add_argument("--manifest-ids", default=",".join(DEFAULT_MANIFESTS), help="comma separated shard manifest ids")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--tag", default="v2", help="the plan: v2 Policy, v3 Disruption extension")
    ap.add_argument("--readiness-exception-file", help="train: JSON record of an owner-approved, dataset-specific exception")
    ap.add_argument("--caps", help="qc: <manifest>/<shard>=cap_usd,... e.g. train-v1/grok=15")
    a = ap.parse_args(argv)
    global TAG
    TAG = shards.TAG = a.tag
    if a.cmd == "validation":
        out = export_validation(Path(cfg.ROOT), a.export_id)
    elif a.cmd == "qc":
        out = qc(Path(cfg.ROOT), a.dataset_id, {k: float(v) for k, v in (x.split("=") for x in a.caps.split(","))}
                 if a.caps else None, a.manifest_ids.split(","))
    else:
        if not a.dataset_id:
            raise SystemExit("--dataset-id is required")
        exc = json.loads(Path(a.readiness_exception_file).read_text()) if a.readiness_exception_file else None
        out = export_train(Path(cfg.ROOT), a.dataset_id, a.manifest_ids.split(","), a.dry_run, exc)
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
