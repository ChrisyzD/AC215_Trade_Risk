"""Pairwise annotations -> one independent reference partition per annotator (reference policy `reference-policy-v1`).

Pure functions plus one export entry point. Nothing here calls a model, reads a score or merges annotators.

Constraint mapping (the only place relations become constraints):

    SAME_EVENT                                  must-link    (confirmed same event)
    RELATED_EVENT, SAME_TOPIC, UNRELATED        cannot-link  (confirmed different events; relatedness never merges)
    UNCERTAIN, contradictory duplicate labels,
    any pair touching an INVALID mention,
    any pair nobody judged                      unknown      (never a negative)

Construction, per annotator and partition, independent of input order:

1. Nodes are the partition's mentions that the annotator did not judge INVALID. Labels are canonicalised to unordered pairs;
   cross-partition endpoints are dropped and counted; `cross_answer` labels (given conditioned on the other annotator) never
   count. Several labels for one pair that agree are one label; several that disagree make the pair unknown and are listed.
   An adjudicated pair label, when supplied, replaces the annotator's label and carries its provenance.
2. Components are the connected components of the must-link graph (Union-Find, representative = smallest id).
3. A component of two or more mentions is `resolved` only if every pair inside it was judged and judged SAME_EVENT (a clique
   of direct labels, closure labels included). Otherwise the whole component stays unresolved and keeps its conflicting
   constraints: `unresolved_contradiction` (a cannot-link or UNCERTAIN pair inside it) or `unresolved_unverified` (a pair
   inside it was never judged; transitive SAME_EVENT is recorded as `inferred`, never used to assign). No negative edge is
   dropped, no merge forced, no conflict decided here.
4. A mention without must-link edges is a singleton. It is a `supported_singleton` only if it has at least
   `min_singleton_pairs` judged cross-article pairs (otherwise `unsupported_singleton`: nothing says it has no partner).
   A singleton is never confirmed beyond the candidate pairs that were judged: pairs outside the candidate set are unknown.
5. A resolved component or supported singleton that has an UNCERTAIN (or conflicting) pair to a mention outside it is
   `assigned_boundary_uncertain`: its cluster may be too small. All other resolved ones are `assigned`.

`primary_eligible` = status `assigned`; `lenient_eligible` adds `assigned_boundary_uncertain`. Unresolved mentions have no
reference_event_id (null), never a singleton id. Event ids are `refev-` + SHA-256 of the sorted member ids (the id function
of event_reference.r2), so identical clusters of two annotators share an id; the annotator column tells them apart.

The result is a PARTIAL reference partition over a candidate-graph coverage: complete for the judged candidate pairs,
silent about every non-candidate pair, which are unknown rather than different.
"""

import hashlib
import itertools
import json
from collections import defaultdict
from pathlib import Path

import pandas as pd

from trade_risk_processor.event_reference import r2

POLICY = {
    "version": "reference-policy-v1",
    "constraint": {"SAME_EVENT": "must", "RELATED_EVENT": "cannot", "SAME_TOPIC": "cannot", "UNRELATED": "cannot",
                   "UNCERTAIN": "unknown"},
    "counted_sources": ["candidate_pass", "closure_round", "adjudication"],
    "ignored_sources": ["cross_answer"],
    "invalid_mention": "excluded",
    "ambiguous_mention": "eligible_flagged",
    "multi_mention_component": "resolved only if every internal pair was judged SAME_EVENT; else unresolved, no partial split",
    "min_singleton_pairs": 1,
    "boundary_uncertain": "lenient_only",
    "primary_eligible_status": ["assigned"],
    "lenient_eligible_status": ["assigned", "assigned_boundary_uncertain"],
    "joint_population": "mentions primary-eligible in every reference scored together (not agreement-based)",
}
STATUSES = ("assigned", "assigned_boundary_uncertain", "unresolved_contradiction", "unresolved_unverified",
            "unsupported_singleton", "excluded_invalid")
UNRESOLVED_REASON = {
    "unresolved_contradiction": "component joined by SAME_EVENT contains a cannot-link or UNCERTAIN pair; no adjudication",
    "unresolved_unverified": "component joined by SAME_EVENT has a pair nobody judged (transitive link only)",
    "unsupported_singleton": "too few judged cross-article pairs to support a singleton",
    "excluded_invalid": "annotator judged the mention INVALID"}
VALIDITY = {"VALID": "valid", "AMBIGUOUS": "ambiguous", "INVALID": "invalid", "valid": "valid", "ambiguous": "ambiguous",
            "invalid": "invalid"}


def policy_sha(policy: dict = POLICY) -> str:
    return hashlib.sha256(json.dumps(policy, sort_keys=True).encode()).hexdigest()


def key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a < b else (b, a)


def _components(nodes: list[str], edges) -> dict[str, str]:
    """node -> smallest id of its component (Union-Find; the result does not depend on edge or node order)."""
    root = {n: n for n in nodes}

    def find(x):
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x
    for a, b in edges:
        ra, rb = find(a), find(b)
        if ra != rb:
            root[max(ra, rb)] = min(ra, rb)
    return {n: find(n) for n in nodes}


def resolve_pairs(labels: list[dict], adjudications: dict | None = None) -> tuple[dict, dict]:
    """canonical pair -> {relation | None, constraint, status, sources, n_labels, reasons} and accounting counters.

    labels: rows with mention_a, mention_b, relation, source and optionally reason. Ignored sources are counted, not used."""
    adjudications = {key(*k): v for k, v in (adjudications or {}).items()}
    by, acct = defaultdict(list), {"labels": len(labels), "ignored_cross_answer": 0, "unknown_relation": 0}
    for r in labels:
        if r["source"] in POLICY["ignored_sources"]:
            acct["ignored_cross_answer"] += 1
            continue
        if r["source"] not in POLICY["counted_sources"]:
            raise ValueError(f"unknown label source {r['source']!r}")
        if r["relation"] not in POLICY["constraint"]:
            acct["unknown_relation"] += 1
            raise ValueError(f"unknown relation {r['relation']!r}")
        if r["mention_a"] == r["mention_b"]:
            raise ValueError(f"self pair {r['mention_a']!r}")
        by[key(r["mention_a"], r["mention_b"])].append(r)
    out = {}
    for k in sorted(set(by) | set(adjudications)):
        rows = by.get(k, [])
        rels = sorted({r["relation"] for r in rows})
        sources = sorted({r["source"] for r in rows})
        reasons = sorted({r.get("reason") for r in rows if r.get("reason")})
        if k in adjudications:
            rel, status = adjudications[k], "adjudicated"
            sources = sorted(set(sources) | {"adjudication"})
        elif len(rels) == 1:
            rel, status = rels[0], "labeled"
        else:
            rel, status = None, "conflicting_annotation"
        out[k] = {"relation": rel, "constraint": POLICY["constraint"].get(rel, "unknown"), "status": status,
                  "sources": sources, "n_labels": len(rows), "reasons": reasons, "relations_seen": rels}
    return out, acct


def build(mentions: list[dict], labels: list[dict], validity: dict, *, partition: str, annotator: str,
          adjudications: dict | None = None, min_singleton_pairs: int = POLICY["min_singleton_pairs"]) -> dict:
    """One annotator's reference over one partition. mentions: dicts with mention_id, article_id, partition and optionally
    event_type, day. validity: mention id -> valid | ambiguous | invalid | unjudged (this annotator's own judgement)."""
    M = {m["mention_id"]: m for m in mentions if m["partition"] == partition}
    ids = sorted(M)
    if not ids:
        raise ValueError(f"no mention in partition {partition!r}")
    inside = [r for r in labels if r["mention_a"] in M and r["mention_b"] in M]
    unknown_ends = [r for r in labels if (r["mention_a"] in M) != (r["mention_b"] in M)]
    dropped = len(labels) - len(inside)
    pairs, acct = resolve_pairs(inside, {k: v for k, v in (adjudications or {}).items() if k[0] in M and k[1] in M})
    acct |= {"cross_partition_or_foreign_labels_dropped": dropped, "labels_with_one_endpoint_inside": len(unknown_ends)}
    kind = {i: M[i].get("event_type") for i in ids}
    for (a, b), p in pairs.items():           # guideline v1.3 X7: a policy and a disruption mention are never one event
        if p["constraint"] == "must" and kind.get(a) and kind.get(b) and kind[a] != kind[b]:
            p["constraint"], p["status"] = "unknown", "cross_type_same"
    val = {i: VALIDITY.get(validity.get(i), "unjudged") for i in ids}
    invalid = {i for i in ids if val[i] == "invalid"}
    nodes = [i for i in ids if i not in invalid]
    live = {k: p for k, p in pairs.items() if k[0] not in invalid and k[1] not in invalid}
    must = [k for k, p in live.items() if p["constraint"] == "must"]
    comp = _components(nodes, must)
    members = defaultdict(list)
    for n in nodes:
        members[comp[n]].append(n)
    art = {i: M[i]["article_id"] for i in ids}

    # per-mention judged-pair counts and unknown (UNCERTAIN / conflicting) neighbours
    judged_cross, unknown_nb = defaultdict(int), defaultdict(set)
    for (a, b), p in live.items():
        if art[a] != art[b]:
            judged_cross[a] += 1
            judged_cross[b] += 1
        if p["constraint"] == "unknown":
            unknown_nb[a].add(b)
            unknown_nb[b].add(a)

    comp_rows, conflict_rows, inferred_rows = [], [], []
    status, why = {}, {}
    for root in sorted(members):
        ms = sorted(members[root])
        n = len(ms)
        cid = "comp-" + hashlib.sha256("|".join(ms).encode()).hexdigest()[:12]
        internal = [key(x, y) for x, y in itertools.combinations(ms, 2)]
        cannot = [k for k in internal if k in live and live[k]["constraint"] == "cannot"]
        unk = [k for k in internal if k in live and live[k]["constraint"] == "unknown"]
        missing = [k for k in internal if k not in live]
        if n == 1:
            m = ms[0]
            if judged_cross[m] < min_singleton_pairs:
                st = "unsupported_singleton"
            else:
                st = "assigned_boundary_uncertain" if unknown_nb[m] else "assigned"
            kind = "singleton"
        elif cannot or unk:
            st, kind = "unresolved_contradiction", "contradictory"
        elif missing:
            st, kind = "unresolved_unverified", "unverified_transitivity"
        else:
            outside = {y for x in ms for y in unknown_nb[x]} - set(ms)
            st, kind = ("assigned_boundary_uncertain" if outside else "assigned"), "clique"
        if st.startswith("unresolved") or st == "unsupported_singleton":
            event = None
        else:
            event = r2.event_id(ms)
        for m in ms:
            status[m], why[m] = st, (UNRESOLVED_REASON.get(st) if event is None else None)
        for k in cannot + unk:
            p = live[k]
            conflict_rows.append({"component_id": cid, "annotator": annotator, "kind": "cannot_link_inside" if k in cannot else "unknown_inside",
                                  "mention_a": k[0], "mention_b": k[1], "relation": p["relation"], "sources": ",".join(p["sources"]),
                                  "resolution": "unresolved: no adjudication evidence"})
        for k in missing:
            inferred_rows.append({"mention_a": k[0], "mention_b": k[1], "component_id": cid, "constraint": "must",
                                  "directness": "inferred", "used_for_assignment": st in ("assigned", "assigned_boundary_uncertain")})
        comp_rows.append({"component_id": cid, "annotator": annotator, "reference_event_id": event, "n_mentions": n,
                          "n_articles": len({art[m] for m in ms}), "kind": kind, "status": st, "internal_pairs": len(internal),
                          "internal_same": len(internal) - len(cannot) - len(unk) - len(missing), "internal_cannot": len(cannot),
                          "internal_unknown": len(unk), "internal_unjudged": len(missing), "members": ms})

    event_of = {m: r["reference_event_id"] for r in comp_rows for m in r["members"]}
    A = pd.DataFrame([{
        "mention_id": i, "article_id": art[i], "reference_event_id": None if i in invalid else event_of[i],
        "partition": partition, "annotator": annotator, "event_type": M[i].get("event_type"),
        "article_tier": M[i].get("article_tier"), "reference_status": "excluded_invalid" if i in invalid else status[i], "validity": val[i],
        "exclusion_reason": UNRESOLVED_REASON["excluded_invalid"] if i in invalid else why.get(i),
        "day": M[i].get("day")} for i in ids])
    A["status"] = A["reference_status"]          # the REFERENCE_CLUSTERS contract name (docs/event-protocol/CONTRACTS_v1.md)
    A["primary_eligible"] = A["reference_status"].isin(POLICY["primary_eligible_status"])
    A["lenient_eligible"] = A["reference_status"].isin(POLICY["lenient_eligible_status"])
    cid_of = {m: r["component_id"] for r in comp_rows for m in r["members"]}
    A["component_id"] = A["mention_id"].map(cid_of)
    size = A.groupby("reference_event_id")["mention_id"].transform("count")
    narts = A.groupby("reference_event_id")["article_id"].transform("nunique")
    A["cluster_size"] = size.where(A["reference_event_id"].notna())
    A["cluster_articles"] = narts.where(A["reference_event_id"].notna())
    A["judged_cross_article_pairs"] = A["mention_id"].map(lambda i: judged_cross.get(i, 0))
    A["unknown_pair_partners"] = A["mention_id"].map(lambda i: len(unknown_nb.get(i, ())))

    C = pd.DataFrame(comp_rows)
    ev = A[A["reference_event_id"].notna()].groupby("reference_event_id").agg(
        annotator=("annotator", "first"), size=("mention_id", "count"), articles=("article_id", "nunique"),
        members=("mention_id", lambda s: sorted(s)), status=("reference_status", "first")).reset_index()
    rows = []
    for k, p in sorted(pairs.items()):
        invalid_end = k[0] in invalid or k[1] in invalid
        rows.append({"mention_a": k[0], "mention_b": k[1], "annotator": annotator, "relation": p["relation"],
                     "constraint": "unknown" if invalid_end else p["constraint"], "directness": "direct",
                     "label_status": p["status"], "sources": ",".join(p["sources"]), "n_labels": p["n_labels"],
                     "relations_seen": ",".join(p["relations_seen"]), "reason": " | ".join(p["reasons"])[:400] or None,
                     "invalid_endpoint": invalid_end, "same_article": art[k[0]] == art[k[1]],
                     "in_resolved_component": status.get(k[0]) in ("assigned", "assigned_boundary_uncertain") and cid_of.get(k[0]) == cid_of.get(k[1])})
    P = pd.DataFrame(rows, columns=["mention_a", "mention_b", "annotator", "relation", "constraint", "directness", "label_status",
                                    "sources", "n_labels", "relations_seen", "reason", "invalid_endpoint", "same_article",
                                    "in_resolved_component"])
    if inferred_rows:
        I = pd.DataFrame(inferred_rows).assign(annotator=annotator, relation=None, label_status="inferred",
                                               sources="", n_labels=0, relations_seen="", reason=None, invalid_endpoint=False,
                                               same_article=lambda d: [art[a] == art[b] for a, b in zip(d.mention_a, d.mention_b)],
                                               in_resolved_component=lambda d: d.used_for_assignment).drop(columns=["component_id", "used_for_assignment"])
        P = pd.concat([P, I[P.columns]], ignore_index=True)
    F = pd.DataFrame(conflict_rows, columns=["component_id", "annotator", "kind", "mention_a", "mention_b", "relation", "sources", "resolution"])
    stats = summarize(A, C, P, F, acct, live, comp)
    return {"assignments": A, "events": ev, "components": C, "constraints": P, "conflicts": F, "stats": stats}


def summarize(A: pd.DataFrame, C: pd.DataFrame, P: pd.DataFrame, F: pd.DataFrame, acct: dict, live: dict, comp: dict) -> dict:
    assigned = A[A["reference_event_id"].notna()]
    ev = assigned.groupby("reference_event_id").agg(n=("mention_id", "count"), a=("article_id", "nunique"))
    n = len(A)
    direct = P[P["directness"] == "direct"]
    st = A["reference_status"].value_counts().to_dict()
    # coverage of cross-cluster separation among primary-eligible mentions: judged cannot pairs / all cross-cluster pairs
    prim = A[A["primary_eligible"]]
    k = len(prim)
    total = k * (k - 1) // 2 - int((prim.groupby("reference_event_id").size() * (prim.groupby("reference_event_id").size() - 1) // 2).sum())
    pe = set(prim["mention_id"])
    sep = sum(1 for (a, b), p in live.items() if a in pe and b in pe and p["constraint"] == "cannot" and comp[a] != comp[b])
    return {
        "mentions": n, "articles": int(A["article_id"].nunique()),
        "status": {s: int(st.get(s, 0)) for s in STATUSES},
        "assigned_mentions": int(len(assigned)), "unresolved_or_excluded_mentions": int(n - len(assigned)),
        "primary_eligible_mentions": int(A["primary_eligible"].sum()), "lenient_eligible_mentions": int(A["lenient_eligible"].sum()),
        "primary_coverage": float(A["primary_eligible"].mean()), "lenient_coverage": float(A["lenient_eligible"].mean()),
        "validity": {k: int(v) for k, v in A["validity"].value_counts().items()},
        "events": int(len(ev)), "singleton_events": int((ev["n"] == 1).sum()), "multi_mention_events": int((ev["n"] > 1).sum()),
        "multi_article_events": int((ev["a"] > 1).sum()), "multi_mention_single_article_events": int(((ev["n"] > 1) & (ev["a"] == 1)).sum()),
        "event_size_distribution": {str(s): int(c) for s, c in ev["n"].value_counts().sort_index().items()},
        "largest_events": sorted(ev["n"].tolist(), reverse=True)[:10],
        "primary_events": int(prim["reference_event_id"].nunique()),
        "primary_multi_mention_events": int((prim.groupby("reference_event_id").size() > 1).sum()),
        "constraints": {"direct_pairs": int(len(direct)),
                        "must": int((direct["constraint"] == "must").sum()), "cannot": int((direct["constraint"] == "cannot").sum()),
                        "unknown": int((direct["constraint"] == "unknown").sum()),
                        "inferred_must_pairs": int((P["directness"] == "inferred").sum()),
                        "inferred_used_for_assignment": int(P.loc[P["directness"] == "inferred", "in_resolved_component"].sum()),
                        "by_relation": {str(k): int(v) for k, v in direct["relation"].value_counts(dropna=False).items()},
                        "by_source": {str(k): int(v) for k, v in direct["sources"].value_counts().items()}},
        "contradictions": {"components": int((C["status"] == "unresolved_contradiction").sum()),
                           "mentions": int(A["reference_status"].eq("unresolved_contradiction").sum()),
                           "conflicting_constraints": int(len(F)), "resolved_by_adjudication": int((P["label_status"] == "adjudicated").sum()),
                           "unresolved": int((C["status"] == "unresolved_contradiction").sum())},
        "unverified_components": int((C["status"] == "unresolved_unverified").sum()),
        "conflicting_pair_annotations": int((direct["label_status"] == "conflicting_annotation").sum()),
        "separation_coverage_primary": {"cross_cluster_mention_pairs": int(total), "judged_cannot_link_pairs": int(sep),
                                        "share_judged": sep / total if total else None,
                                        "note": "all other cross-cluster pairs are unknown, not negative: they rest on candidate recall"},
        "event_type": {str(k): int(v) for k, v in A["event_type"].fillna("unknown").value_counts().items()},
        "accounting": acct,
        "reference_kind": "partial reference partition over candidate-graph coverage (non-candidate pairs unknown)"}


# ---------------------------------------------------------------- export (offline replay of the annotators' caches)

SCHEMA = "event-identity-reference-v2"
EVENT_TYPE_OF_TIER = {"A_core": "policy", "B_adjacent": "policy"}     # policy-input-v1 keeps layer-3 category policy only
SEALED = ("test",)


def labels_sha(rows: list[dict]) -> str:
    canon = sorted((*key(r["mention_a"], r["mention_b"]), r["relation"], r["source"]) for r in rows)
    return hashlib.sha256(json.dumps(canon).encode()).hexdigest()


def annotator_inputs(rep: dict) -> tuple[list[dict], dict]:
    """(label rows, validity) of one annotator from exports.replay_part: its own candidate pass and closure rounds only."""
    rows = [{"mention_a": k[0], "mention_b": k[1], "relation": rel, "reason": rep["why"].get(k),
             "source": "candidate_pass" if k in rep["direct"] else "closure_round"} for k, rel in sorted(rep["rel"].items())]
    return rows, dict(rep["validity"])


def merge_reps(reps: list[dict[str, dict]]) -> dict[str, dict]:
    """One replay per annotator from several plans (Policy x Policy plan, Disruption extension plan). The plans judge disjoint
    pairs and anchors; a pair or validity answered by two plans must agree."""
    out = {}
    for a in sorted({a for r in reps for a in r}):
        parts = [r[a] for r in reps if a in r]
        m = {"rel": {}, "why": {}, "direct": set(), "validity": {}, "cross_rel": {}, "closure_left": 0, "closure_rounds": [],
             "expected": set(), "complete": True, "cross_complete": None}
        for p in parts:
            for k in ("rel", "why", "validity", "cross_rel"):
                for key, v in p[k].items():
                    if key in m[k] and m[k][key] != v and k in ("rel", "validity"):
                        raise SystemExit(f"{a}: {key} is answered differently by two plans")
                    m[k][key] = v
            m["direct"] |= set(p["direct"])
            m["expected"] |= set(p["expected"])
            m["complete"] = m["complete"] and bool(p["complete"])
            m["closure_left"] += p["closure_left"] or 0
            m["closure_rounds"] += list(p["closure_rounds"])
        out[a] = m
    return out


def export_reference(root: Path, partition: str, export_id: str, *, allow_test: bool = False, allow_incomplete: bool = False,
                     adjudications: dict | None = None, tags: tuple[str, ...] | None = None) -> dict:
    """Build and publish one reference per annotator for `partition` from the cached answers (no provider call).

    A sealed partition (test) is built only with allow_test and returns aggregate counts, never per-mention data. A partition
    whose annotation is incomplete is refused unless allow_incomplete. Existing exports are never touched: a new export id."""
    from trade_risk_processor import runs
    from trade_risk_processor.event_identity import cohort, exports, reference
    from trade_risk_processor.event_identity import config as cfg
    root = Path(root)
    if partition in SEALED and not allow_test:
        raise SystemExit(f"{partition} is sealed: building its reference needs allow_test and belongs to the annotation workflow")
    tags = tuple(tags or (exports.reference_tag(),))
    plans = [reference.load_plan(t, root) for t in tags]
    plan = plans[-1]                      # the extension plan carries the extended mention table; its tag names the export
    M = reference.get_mentions(plan, root)
    inv = pd.read_parquet(next((root / "inventory").glob("runs/*/inventory.parquet"))) if (root / "inventory").exists() else None
    tier = dict(zip(inv["article_id"], inv["tier"])) if inv is not None else {}
    extended = len(tags) > 1
    mentions = [{"mention_id": m["id"], "article_id": m["article_id"], "partition": m["partition"], "day": m["day"],
                 "article_tier": tier.get(m["article_id"]),
                 "event_type": (m.get("event_type") or "policy") if extended else EVENT_TYPE_OF_TIER.get(tier.get(m["article_id"]))}
                for m in M]
    ids = sorted(m["mention_id"] for m in mentions if m["partition"] == partition)
    reps = merge_reps([exports.replay_part(pl, M, reference.candidate_table(t, root), root, partition, with_cross=False)
                       for t, pl in zip(tags, plans)]) if extended else exports.replay_part(
        plan, M, reference.candidate_table(tags[0], root), root, partition, with_cross=False)
    incomplete = {a: r["complete"] for a, r in reps.items() if not r["complete"]}
    if incomplete and not allow_incomplete:
        raise SystemExit(f"{partition}: annotation is not complete for {sorted(incomplete)}; nothing published")
    version = f"{POLICY['version']}-{'+'.join(tags) if extended else exports.reference_tag()}-{partition}-{export_id}"
    home = exports.exports_home(root, export_id)
    out, summary = {}, {}
    for a in sorted(reps):
        rows, validity = annotator_inputs(reps[a])
        res = build(mentions, rows, validity, partition=partition, annotator=a, adjudications=(adjudications or {}).get(a))
        fp = runs.fingerprint({"plan": plan["plan_sha256"] if not extended else [pl["plan_sha256"] for pl in plans],
                               "policy": policy_sha(), "ids": cohort.ids_sha(ids),
                               "labels": labels_sha(rows), "validity": sorted(validity.items()),
                               "adjudications": sorted((list(k), v) for k, v in ((adjudications or {}).get(a) or {}).items())})
        manifest = {"stage": "reference_build", "schema": SCHEMA, "export_id": export_id, "partition": partition, "annotator": a,
                    "reference_version": f"{version}-{a}", "plan_sha256": plan["plan_sha256"], "guideline": plan["guideline"],
                    "mentions_run": plan["mentions_run"], "mention_ids_sha256": cohort.ids_sha(ids),
                    "policy": POLICY, "policy_sha256": policy_sha(), "labels_sha256": labels_sha(rows),
                    "label_rows": len(rows), "annotation_complete": not incomplete, "input_fingerprint": fp,
                    "source_code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                    "label_status": "silver: single LLM annotator, not human-verified", "independent": True,
                    "consensus_with_other_annotators": False,
                    "supersedes": "validation-dual-v1 (kept unchanged; its constrained-merge assignments carry status silver/uncertain)",
                    "provenance": {t: {k: plan["providers"][t][k] for k in ("kind", "model", "effort", "thinking", "location") if k in plan["providers"][t]}
                                   for t in plan["annotators"][a]["transports"]},
                    "sealed": partition in SEALED, "stats": res["stats"]}
        if extended:
            manifest["extension"] = {"tags": list(tags), "plan_sha256s": {t: pl["plan_sha256"] for t, pl in zip(tags, plans)},
                                     "guideline_disruption": cfg.GUIDELINE_DISRUPTION,
                                     "event_type_source": "extracted (mention table), not derived from the article tier"}
        d = home / a / f"published_{partition}"
        cur = runs.current(d)
        m = cur[1] if cur and cur[1]["input_fingerprint"] == fp and runs.valid(*cur) else cohort._publish(
            d, {f"{n}.parquet": (df, None) for n, df in res.items() if n != "stats"}, manifest)
        out[a], summary[a] = res, {"path": str(d), "run_id": m["run_id"], "stats": res["stats"]}
    return {"export_id": export_id, "home": str(home), "partition": partition, "references": summary}


PROVENANCE = ["provider", "model", "manifest_id", "shard", "prompt_version", "guideline", "round"]


def export_shards(root: Path, mids: list[str], export_id: str, *, partition: str = "test", allow_test: bool = False,
                  allow_incomplete: bool = False) -> dict:
    """ONE reference of `partition` from the sharded annotation (shards.merged: first pass of every shard, fallback shards, closure
    rounds computed on the merged labels). Every direct label row keeps provider, model, manifest, shard, prompt version, guideline
    and round (`constraints.parquet`); a pair answered by two shards with different relations is a conflict, not a vote. No provider
    call. The export id is a new data version: an existing one is never rewritten (a different content under it is refused)."""
    from trade_risk_processor import runs
    from trade_risk_processor.event_identity import cohort, exports, reference, shards
    root = Path(root)
    if partition in SEALED and not allow_test:
        raise SystemExit(f"{partition} is sealed: building its reference needs allow_test and belongs to the annotation workflow")
    plan = reference.load_plan(shards.TAG, root)
    M = reference.get_mentions(plan, root)
    C = reference.candidate_table(shards.TAG, root)
    mg = shards.merged(root, mids, partition)
    req = shards.required_pairs(plan, M, C, partition)
    missing = req - set(mg["labels"])
    if (mg["missing"] or missing) and not allow_incomplete:
        raise SystemExit(f"{partition}: {len(mg['missing'])} requests unanswered, {len(missing)} required pairs without a label; nothing published")
    inv = pd.read_parquet(next((root / "inventory").glob("runs/*/inventory.parquet"))) if (root / "inventory").exists() else None
    tier = dict(zip(inv["article_id"], inv["tier"])) if inv is not None else {}
    mentions = [{"mention_id": m["id"], "article_id": m["article_id"], "partition": m["partition"], "day": m["day"],
                 "article_tier": tier.get(m["article_id"]), "event_type": EVENT_TYPE_OF_TIER.get(tier.get(m["article_id"]))} for m in M]
    ids = sorted(m["mention_id"] for m in mentions if m["partition"] == partition)
    rows, prov = [], {}
    for k, labs in sorted(mg["labels"].items()):
        for lab in labs:
            rows.append({"mention_a": k[0], "mention_b": k[1], "relation": lab["relation"], "reason": lab["reason"], "source": lab["source"]})
        prov[k] = labs
    res = build(mentions, rows, mg["validity"], partition=partition, annotator="unified")
    P = res["constraints"]
    for col in PROVENANCE:
        def cell(a, b, col=col):
            vals = [str(x["manifest_id"] if col == "manifest_id" else x["provider"] if col == "shard" else x[col])
                    for x in prov.get(key(a, b), [])]
            return ";".join(sorted(set(vals))) or None
        P[col] = [cell(a, b) for a, b in zip(P["mention_a"], P["mention_b"])]
    P["annotator"] = P["provider"].where(P["provider"].notna(), "unified")
    res["constraints"] = P
    fp = runs.fingerprint({"plan": plan["plan_sha256"], "policy": policy_sha(), "ids": cohort.ids_sha(ids), "manifests": sorted(
        (m, shards.load_manifest(root, m)["manifest_sha256"]) for m in mids),
        "labels": labels_sha(rows), "validity": sorted(mg["validity"].items()),
        "provenance": sorted((list(k), sorted((x["provider"], x["manifest_id"], x["round"]) for x in v)) for k, v in prov.items())})
    base = [shards.load_manifest(root, m) for m in mids]
    manifest = {"stage": "reference_build", "schema": SCHEMA, "export_id": export_id, "partition": partition, "annotator": "unified",
                "reference_version": f"{POLICY['version']}-{exports.reference_tag()}-{partition}-{export_id}-unified",
                "plan_sha256": plan["plan_sha256"], "guideline": plan["guideline"], "mentions_run": plan["mentions_run"],
                "mention_ids_sha256": cohort.ids_sha(ids), "policy": POLICY, "policy_sha256": policy_sha(),
                "labels_sha256": labels_sha(rows), "label_rows": len(rows), "annotation_complete": not (mg["missing"] or missing),
                "unanswered_requests": len(mg["missing"]), "required_pairs_without_label": len(missing),
                "input_fingerprint": fp, "source_code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "label_status": "silver: each pair judged by one LLM annotator (sharded), not human-verified", "independent": True,
                "consensus_with_other_annotators": False,
                "shards": {m["manifest_id"]: {"manifest_sha256": m["manifest_sha256"], "round": m.get("round", 0),
                                              "providers": m["providers"], "prompt_version": m["prompt_version"],
                                              "guideline": m["guideline"], "base_manifest": m.get("base_manifest")} for m in base},
                "provenance_columns": PROVENANCE, "sealed": partition in SEALED, "stats": res["stats"]}
    d = exports.exports_home(root, export_id) / "unified" / f"published_{partition}"
    cur = runs.current(d)
    if cur and not (cur[1]["input_fingerprint"] == fp and runs.valid(*cur)):
        raise SystemExit(f"{d} already holds another version of this export id; use a new export id (published data is never replaced)")
    m = cur[1] if cur else cohort._publish(d, {f"{n}.parquet": (df, None) for n, df in res.items() if n != "stats"}, manifest)
    return {"export_id": export_id, "partition": partition, "path": str(d), "run_id": m["run_id"], "stats": res["stats"],
            "unanswered_requests": len(mg["missing"]), "required_pairs_without_label": len(missing)}


def main(argv=None) -> None:
    import argparse
    import os
    ap = argparse.ArgumentParser(description="publish independent per-annotator references (offline replay, no provider call)")
    ap.add_argument("--root", default=os.environ.get("PROCESSOR_DATA_DIR", "data/dev") + "/events/identity_v2")
    ap.add_argument("--partition", required=True, choices=["train", "validation", "test"])
    ap.add_argument("--export-id", required=True)
    ap.add_argument("--allow-test", action="store_true", help="annotation workflow only; prints aggregates, never per-mention data")
    ap.add_argument("--allow-incomplete", action="store_true")
    ap.add_argument("--manifests", default=None, help="comma list of shard manifest ids (first pass, fallbacks, closure rounds): "
                                                    "publish ONE unified reference with shard provenance instead of per-annotator ones")
    ap.add_argument("--tags", default=None, help="comma list of reference tags to combine, e.g. v2,v3 (Policy plan, Disruption "
                                                 "extension plan); the last one carries the extended mention table")
    a = ap.parse_args(argv)
    if a.manifests:
        res = export_shards(Path(a.root), a.manifests.split(","), a.export_id, partition=a.partition, allow_test=a.allow_test,
                            allow_incomplete=a.allow_incomplete)
        print(json.dumps(res, indent=1, default=str))
        return
    res = export_reference(Path(a.root), a.partition, a.export_id, allow_test=a.allow_test, allow_incomplete=a.allow_incomplete,
                           tags=tuple(a.tags.split(",")) if a.tags else None)
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
