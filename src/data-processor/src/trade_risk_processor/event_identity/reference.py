"""Stages of the reference: plan -> catalog -> candidates -> annotate -> cross -> adjudicate -> publish.

Each partition is annotated, closed, reconciled and published on its own (`part`): its clusters come only from pairs inside
it, so the test labels cannot reach train or validation. Cross-partition pairs are judged too, but only `overlap`, a sealed
report for the event-novel score, reads them. A SAME_EVENT needs two annotators in every partition: on train the second
one judges a seeded share of anchors and, in `cross`, every pair the first called SAME_EVENT or UNCERTAIN.

A reference `tag` (smoke, v2) has a frozen plan.json: the mention table, the mentions and anchors, the annotators and their
scopes and caps. Judgments are never a file of their own: they are replayed from the per-provider response cache, so any
stage can be rerun, and a rerun offline costs nothing. Everything under <ROOT>/reference/<tag>/."""

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from trade_risk_processor import config as proc
from trade_risk_processor import runs
from trade_risk_processor.event_identity import candidates, cohort, engine, mentions, prompts, providers, reconcile
from trade_risk_processor.event_identity import config as cfg
from trade_risk_processor.event_identity.budget import Budget
from trade_risk_processor.event_reference import r2


PARTS = ("validation", "train", "test")        # evaluation-independent labels that training needs come first


class NoBudget:
    """For offline replays: nothing may be spent."""
    limit = 0.0

    def spent(self):
        return 0.0

    def reserve(self, *a, **k):
        raise RuntimeError("offline")


def home(tag: str, root: Path | None = None) -> Path:
    return Path(root or cfg.ROOT) / "reference" / tag


def load_plan(tag: str, root: Path | None = None) -> dict:
    """The frozen plan, with the active execution amendment applied (if `amendments/ACTIVE` names one).

    An amendment never changes the population, mentions, guideline, prompts or candidates. It may only change who judges
    which pairs (scope per annotator and partition), caps and publication rules. It is an immutable, hashed file bound to
    the parent plan hash; the plan file itself is never edited. Cache keys do not depend on plan or amendment, so every
    unchanged request body reuses its answer."""
    p = home(tag, root) / "plan.json"
    if not p.exists():
        raise SystemExit(f"reference {tag} has no plan")
    plan = json.loads(p.read_text())
    active = home(tag, root) / "amendments" / "ACTIVE"
    return apply_amendment(plan, read_amendment(home(tag, root) / "amendments" / f"{active.read_text().strip()}.json"))\
        if active.exists() else plan


AMENDABLE = {"amendment_id", "parent_plan_sha256", "rationale", "annotators", "scope", "samples", "publication",
             "amendment_sha256"}


def amendment_sha(a: dict) -> str:
    return hashlib.sha256(json.dumps({k: v for k, v in a.items() if k != "amendment_sha256"}, sort_keys=True)
                          .encode()).hexdigest()


def read_amendment(path: Path) -> dict:
    a = json.loads(Path(path).read_text())
    if a.get("amendment_sha256") != amendment_sha(a):
        raise SystemExit(f"amendment {path.name} does not match its hash")
    return a


def apply_amendment(plan: dict, a: dict) -> dict:
    if a["parent_plan_sha256"] != plan["plan_sha256"]:
        raise SystemExit("the amendment belongs to another plan")
    if set(a) - AMENDABLE:
        raise SystemExit(f"an amendment may not change {sorted(set(a) - AMENDABLE)}")
    if set(a.get("annotators", {})) - set(plan["annotators"]) or set(a.get("scope", {})) - set(plan["annotators"]):
        raise SystemExit("an amendment may not add annotators")
    for n, over in a.get("annotators", {}).items():
        if set(over) - {"cap_usd"}:
            raise SystemExit("an amendment may change an annotator's cap only")
    for n, sc in a.get("scope", {}).items():
        for part, rule in sc.items():
            if part not in PARTS or not _valid_rule(rule):
                raise SystemExit(f"invalid scope rule for {n}/{part}")
    out = json.loads(json.dumps(plan))
    for n, over in a.get("annotators", {}).items():
        out["annotators"][n] |= over
    out["amendment"] = {"id": a["amendment_id"], "sha256": a["amendment_sha256"], "scope": a.get("scope", {}),
                        "publication": a.get("publication", {})}
    return out


def _valid_rule(rule) -> bool:
    if rule in ("all", "within", "none"):
        return True
    return isinstance(rule, dict) and len(rule) == 1 and next(iter(rule)) in ("anchor_articles", "mentions") \
        and isinstance(next(iter(rule.values())), list)


_RULE_SETS: dict = {}


# extension: {"mentions_table": run folder of the extended mention table, "scope": every annotator's scope per partition
# ("within": only pairs inside the anchor's partition), "catalog": "anchors" (catalogue pass over the anchors only),
# "event_types": the types of the plan's anchors}
EXTENSION_KEYS = {"mentions_table", "scope", "catalog", "event_types", "parent_tag"}


def make_plan(tag: str, ids: list[str], anchors: list[str], annotators: dict[str, dict], adjudicators: list[str],
              overlap_share: float, note: str, root: Path | None = None, mention_link: dict | None = None,
              audit: dict | None = None, adjudication_cap: float = 0.0, extension: dict | None = None) -> dict:
    """annotators: name -> {cap_usd, role: full | dual, transports: [provider names of one model]}. `full` judges every pair;
    `dual` every pair that is not inside train, and a seeded share of train anchors. Frozen once per tag."""
    for a in annotators.values():
        a.setdefault("transports", None)
    annotators = {n: {**a, "transports": a["transports"] or [n]} for n, a in annotators.items()}
    P = cfg.PROVIDERS
    for n, a in annotators.items():
        if len({(P[t]["model"], P[t].get("effort"), P[t].get("thinking")) for t in a["transports"]}) > 1:
            raise SystemExit(f"{n}: the transports are not one model with one reasoning setting")
    if len({P[a["transports"][0]]["family"] for a in annotators.values()}) < len(annotators):
        raise SystemExit("two annotators of one model family are not independent")
    used = {t for a in annotators.values() for t in a["transports"]} | set(adjudicators)
    if any(P[t]["model"] == "gemini-3.8-flash" for t in used):
        raise SystemExit("the evaluated model may not annotate")
    plan = {"version": cfg.VERSION, "tag": tag, "mentions_run": mention_link, "ids": ids,
            "anchors": sorted(anchors), "annotators": annotators, "adjudicators": adjudicators,
            "adjudication_cap_usd": adjudication_cap, "guideline": cfg.GUIDELINE,
            "overlap_share": overlap_share, "note": note, "audit": audit or {"anchors": 0, "next": 0, "random": 0},
            "prompts": prompts.fingerprints(),
            "providers": {t: P[t] for t in sorted(used)},
            "settings": {"candidates": cfg.CANDIDATES, "batch": cfg.BATCH, "catalog": cfg.CATALOG,
                         "closure_rounds": cfg.CLOSURE_ROUNDS, "max_units": cfg.MAX_UNITS_PER_ADJUDICATION}}
    if extension:       # Disruption extension (see EXTENSION_KEYS); a plan without it hashes exactly as before
        bad = set(extension) - EXTENSION_KEYS
        if bad:
            raise SystemExit(f"unknown extension settings {sorted(bad)}")
        plan["extension"] = {**extension, "guideline_disruption": cfg.GUIDELINE_DISRUPTION,
                             "prompts_disruption": prompts.fingerprints("disruption")}
    plan = json.loads(json.dumps(plan))
    plan["plan_sha256"] = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    p = home(tag, root) / "plan.json"
    if p.exists():
        if json.loads(p.read_text())["plan_sha256"] != plan["plan_sha256"]:
            raise SystemExit(f"reference {tag} is planned with other contents")
        return plan
    p.parent.mkdir(parents=True, exist_ok=True)
    runs.write_json(p, plan)
    return plan


def get_mentions(plan: dict, root: Path | None = None) -> list[dict]:
    ext = plan.get("extension")
    M, lk = mentions.load(root, ext["mentions_table"]) if ext else mentions.load(root)
    if plan["mentions_run"] and plan["mentions_run"] != lk:
        raise SystemExit("the mention table differs from the plan's")
    want = set(plan["ids"])
    out = [m for m in M if m["id"] in want]
    if len(out) != len(want):
        raise SystemExit("planned mentions are missing from the mention table")
    return out


def make_engine(plan: dict, name: str, root: Path, live: bool, budget, client=None, settings=None,
                transport: str | None = None) -> engine.Engine:
    """The engine of an annotator, or of the role `adjudicator`. A live run uses one transport; cached answers of the others
    count. A live run refuses prompts other than the plan's (an edited guideline or prompt under a running plan)."""
    ts = plan["adjudicators"] if name == "adjudicator" else plan["annotators"][name]["transports"]
    t = transport or ts[0]
    if t not in ts:
        raise SystemExit(f"{t} is not a transport of {name} ({', '.join(ts)})")
    if plan["prompts"] != json.loads(json.dumps(prompts.fingerprints())):
        raise SystemExit(f"the prompts in this code are not the ones of plan {plan['tag']}")
    ext = plan.get("extension")
    if ext:
        if ext["prompts_disruption"] != json.loads(json.dumps(prompts.fingerprints("disruption"))):
            raise SystemExit(f"the disruption prompts in this code are not the ones of plan {plan['tag']}")
        if live and cfg.GUIDELINE_DISRUPTION.get("status") != "frozen":
            raise SystemExit("guideline v1.3 is a draft: approve it and set GUIDELINE_DISRUPTION status to frozen "
                             "(with its final sha256) before any live Disruption request")
    pc = plan["providers"]
    if live and client is None:
        client = providers.make(t, pc[t])
    pace = None
    q = cfg.QUOTA.get(pc[t]["model"]) or {"rpm": pc[t].get("rpm")}
    if live and q["rpm"]:                      # one quota per model, whatever the stage or the tag
        pace = engine.Pace(Path(root) / f"pace.{t}.json", q["rpm"], tpm=q.get("tpm"),
                           chars_per_token=q.get("chars_per_token", 4.0))
    return engine.Engine(name, home(plan["tag"], root), budget, client=client, settings=settings, pcfg=pc[t], pace=pace,
                         alts=[pc[x] for x in ts if x != t])


# ---------------------------------------------------------------- catalogue


def catalog_windows(M: list[dict]) -> list[tuple[str, list[dict]]]:
    """Overlapping windows of two orders: stream order within a day, and by actors across days."""
    w, o = cfg.CATALOG["window"], cfg.CATALOG["overlap"]
    out = []

    def cut(name, seq):
        i = 0
        while i < len(seq):
            out.append((f"{name}:{i}", seq[i:i + w]))
            if i + w >= len(seq):
                break
            i += w - o
    for d in sorted({m["day"] for m in M}):
        cut(f"day{d}", [m for m in M if m["day"] == d])
    if len({m["day"] for m in M}) > 1:
        def actor(m):
            names = sorted(r2._entities(m) - {"the"})
            return (",".join(m["l3_implementers"][:1]), m["l3_instrument"] or "~", names[0] if names else "", m["id"])
        cut("actors", sorted(M, key=actor))
    return out


def catalog_mentions(plan: dict, M: list[dict]) -> list[dict]:
    """The mentions the catalogue pass reads: all of the plan's, or its anchors only (Disruption extension)."""
    if (plan.get("extension") or {}).get("catalog") == "anchors":
        anchors = set(plan["anchors"])
        return [m for m in M if m["id"] in anchors]
    return M


def catalog_items(M: list[dict]) -> list[dict]:
    sysp = {sc: prompts.system("catalog", sc) for sc in {prompts.scope_of(w) for _, w in catalog_windows(M)}}
    return [{"id": f"catalog:{n}", "system": sysp[prompts.scope_of(w)], "contents": prompts.catalog(w), "schema": prompts.CATALOG_SCHEMA,
             "validate": (lambda x, k=len(w): prompts.check_catalog(x, k)), "ids": [m["id"] for m in w]}
            for n, w in catalog_windows(M)]


def catalog_pairs(results: list[dict], max_group: int = 80) -> tuple[list[tuple[str, str]], list[dict]]:
    pairs, big = set(), []
    for r in results:
        ids = r["item"]["ids"]
        for g in r["answer"]["groups"]:
            ms = sorted({ids[k - 1] for k in g["mentions"]})
            if len(ms) > max_group:
                big.append({"window": r["id"], "size": len(ms), "event": g["event"][:200], "mentions": ms})
                continue
            pairs |= {reconcile.key(ms[i], ms[j]) for i in range(len(ms)) for j in range(i + 1, len(ms))}
    return sorted(pairs), big


# ---------------------------------------------------------------- candidates


def embedding(M: list[dict], root: Path):
    p = root / "embed" / "e5.npz"
    if not p.exists():
        return None
    import numpy as np
    z = np.load(p, allow_pickle=False)
    ids, vec = [str(i) for i in z["ids"]], z["vectors"]
    x = root / "embed" / "e5_ext.npz"          # Disruption rows of the extension table; the frozen policy file stays as it is
    if x.exists():
        zx = np.load(x, allow_pickle=False)
        ids, vec = ids + [str(i) for i in zx["ids"]], np.concatenate([vec, zx["vectors"]])
    pos = {i: k for k, i in enumerate(ids)}
    if any(m["id"] not in pos for m in M):
        raise SystemExit("embeddings do not cover the planned mentions; rebuild them")
    return vec[[pos[m["id"]] for m in M]]


def freeze_candidates(tag: str, root: Path | None = None) -> dict:
    """Candidates after the catalogue pass of every annotator (replayed from cache; all windows must be answered)."""
    root = Path(root or cfg.ROOT)
    plan, H = load_plan(tag, root), home(tag, root)
    M = get_mentions(plan, root)
    items, extra, big = catalog_items(catalog_mentions(plan, M)), {}, []
    for a in plan["annotators"]:
        res = make_engine(plan, a, root, False, NoBudget()).run(items, "catalog-replay")
        if not res["complete"]:
            raise SystemExit(f"{a}: {len(res['failed'])} catalogue windows are not answered")
        extra[f"catalog:{a}"], b = catalog_pairs(res["results"])
        big += [x | {"annotator": a} for x in b]
    C, D, rep = candidates.build(M, embedding(M, root), extra)
    anchors = set(plan["anchors"])
    C = C[C["anchor"].isin(anchors) | C["candidate"].isin(anchors)].reset_index(drop=True)
    flip = ~C["anchor"].isin(anchors)                      # a partial plan asks its own anchors, not their partners
    C.loc[flip, ["anchor", "candidate"]] = C.loc[flip, ["candidate", "anchor"]].values
    au = plan["audit"]
    inside = {m["id"] for m in M if m["id"] in anchors}
    Au = candidates.audit_sample(M, C, au["anchors"], au["random"], au["next"], plan["tag"], only=inside)
    rep |= {"audit_pairs": len(Au), "audited_anchors": int(Au["audited"].nunique())}
    rep |= {"pairs_for_anchors": len(C), "catalog_pairs": {k: len(v) for k, v in extra.items()},
            "catalog_groups_too_large": big}
    fp = runs.fingerprint({"plan": plan["plan_sha256"], "pairs": cohort.ids_sha(C["anchor"] + "|" + C["candidate"])})
    cur = runs.current(H / "candidates")
    if cur:
        if cur[1]["input_fingerprint"] != fp:
            raise SystemExit("candidates are frozen with other contents")
        return cur[1]
    return cohort._publish(H / "candidates", {"candidates.parquet": (C, None), "dropped.parquet": (D, None),
                                               "audit.parquet": (Au, None)},
                           {"stage": "candidates", "input_fingerprint": fp, "plan_sha256": plan["plan_sha256"],
                            "report": rep})


def candidate_table(tag: str, root: Path) -> pd.DataFrame:
    cur = runs.current(home(tag, root) / "candidates")
    if cur is None:
        raise SystemExit(f"{tag}: candidates are not frozen")
    runs.check(*cur)
    C = pd.read_parquet(cur[0] / "candidates.parquet")
    A = pd.read_parquet(cur[0] / "audit.parquet")          # judged exactly like candidates, by every annotator
    A = A.assign(signals="", mandatory="audit:" + A["kind"], score=0.0, cross_day=False, cross_partition=False)
    return pd.concat([C, A[C.columns]], ignore_index=True)


def coverage(tag: str, root: Path, part: str | None = None) -> dict:
    """The audit: SAME_EVENT pairs found outside the candidates of the audited anchors. Random pairs are scaled to all the
    pairs not judged, so the estimate says how many positives the candidates miss; it proves nothing about rarer ones."""
    cur = runs.current(home(tag, root) / "candidates")
    A, s = pd.read_parquet(cur[0] / "audit.parquet"), state(tag, root, part)
    A = A[A["anchor"].isin(s["ids"]) & A["candidate"].isin(s["ids"])]
    N, out = len(s["ids"]), {}
    audited = set(A["audited"])
    for a, r in s["ann"].items():
        rel, cnt = r["rel"], {"candidates": 0, "next_lexical": 0, "random": 0}
        ak = {reconcile.key(x, y): k for x, y, k in zip(A["anchor"], A["candidate"], A["kind"])}
        for k, v in rel.items():
            if v == "SAME_EVENT" and (k[0] in audited or k[1] in audited):
                cnt[ak.get(k, "candidates")] += 1
        nr = int(A["kind"].eq("random").sum())
        rest = max(0, len(audited) * (N - 1) - sum(1 for k in rel if k[0] in audited or k[1] in audited))
        miss = cnt["next_lexical"] + (cnt["random"] * (1 + rest / nr) if nr else 0)
        out[a] = {"audited_anchors": len(audited), "audit_pairs": len(A), "same_event": cnt, "random_pairs": nr,
                  "estimated_recall": cnt["candidates"] / (cnt["candidates"] + miss) if cnt["candidates"] + miss else None}
    return out


# ---------------------------------------------------------------- pair judging


def in_scope(plan: dict, name: str, a: dict, b: dict) -> bool:
    """Whether annotator `name` judges candidate `a` of anchor `b` in its first pass (cross adds SAME/UNCERTAIN pairs).

    With an amendment rule for the annotator and the anchor's partition, the rule decides: `all` (as `full`), `within`
    (candidate in the anchor's partition), `none`, `{"anchor_articles": [...]}` (within, anchor's article sampled) or
    `{"mentions": [...]}` (within, either side sampled). Without one, the plan's role decides as before."""
    rule = ((plan.get("amendment") or {}).get("scope", {}).get(name, {}).get(b["partition"])
            or (plan.get("extension") or {}).get("scope", {}).get(name, {}).get(b["partition"]))
    if rule is not None:
        if rule == "all":
            return True
        if rule == "none" or a["partition"] != b["partition"]:
            return False
        if rule == "within":
            return True
        kind, ids = next(iter(rule.items()))
        k = (plan["amendment"]["sha256"], name, b["partition"])
        if k not in _RULE_SETS:
            _RULE_SETS[k] = frozenset(ids)
        s = _RULE_SETS[k]
        return b["article_id"] in s if kind == "anchor_articles" else (a["id"] in s or b["id"] in s)
    if plan["annotators"][name]["role"] == "full" or not (a["partition"] == b["partition"] == "train"):
        return True
    h = int(cohort.order("overlap", b["id"])[:8], 16) / 0xFFFFFFFF
    return h < plan["overlap_share"]


def pair_items(M: list[dict], pairs: list[tuple[str, str]], lone: list[str], tag: str) -> list[dict]:
    """Work items from (anchor, candidate) pairs, 25 a request, candidates in seeded order (no score, no position cue).
    `lone` anchors have no candidate and are asked for their validity only."""
    by, sysp = {m["id"]: m for m in M}, {}
    g = defaultdict(list)
    for a, c in pairs:
        g[a].append(c)
    for a in lone:
        g.setdefault(a, [])

    def item(a, cs, name):
        sc = prompts.scope_of([by[a], *[by[c] for c in cs]])      # `policy` unless a Disruption mention is involved
        if sc not in sysp:
            sysp[sc] = prompts.system("pair", sc)
        it = {"id": name, "system": sysp[sc], "contents": prompts.pair(by[a], [by[c] for c in cs]),
              "schema": prompts.PAIR_SCHEMA, "validate": lambda x: prompts.check_pair(x, len(cs)),
              "anchor": a, "cands": cs}
        if len(cs) > 1:
            h = len(cs) // 2
            it["split"] = lambda: [item(a, cs[:h], name + ".0"), item(a, cs[h:], name + ".1")]
        return it
    out = []
    for a in sorted(g):
        cs = sorted(g[a], key=lambda c: cohort.order(f"pos:{a}", c))
        chunks = [cs[i:i + cfg.BATCH] for i in range(0, len(cs), cfg.BATCH)] or [[]]
        out += [item(a, ch, f"{tag}:{a}#{i}") for i, ch in enumerate(chunks)]
    return out


def read_pairs(results: list[dict]) -> tuple[dict, dict, dict]:
    """(pair -> relation, pair -> reason, anchor -> validity) of one annotator; a pair answered twice must agree, else
    UNCERTAIN; validity: the worst of an anchor's answers."""
    rank = {"VALID": 0, "AMBIGUOUS": 1, "INVALID": 2}
    rel, why, val = {}, {}, {}
    for r in results:
        a, cs, x = r["item"]["anchor"], r["item"]["cands"], r["answer"]
        v = x["anchor_validity"]
        val[a] = max(val.get(a, v), v, key=rank.get)
        by = {d["candidate"]: d for d in x["decisions"]}
        for i, c in enumerate(cs, 1):
            k, d = reconcile.key(a, c), by[f"C{i}"]
            rel[k] = d["relation"] if rel.get(k, d["relation"]) == d["relation"] else "UNCERTAIN"
            why[k] = d["reason"]
    return rel, why, val


def annotate(plan: dict, name: str, M: list[dict], C: pd.DataFrame, eng: engine.Engine, signals: bool = False,
             part: str | None = None, rounds: int | None = None) -> dict:
    """One annotator over the anchors of `part` (all when None): candidate and audit pairs, then closure over its own
    clusters of pairs inside the part. Resumable: rerun the same. `rel` holds only pairs inside the part; `cross_part`
    the rest."""
    by = {m["id"]: m for m in M}
    inside = (lambda k: True) if part is None else (lambda k: by[k[0]]["partition"] == by[k[1]]["partition"] == part)
    anchors = [a for a in plan["anchors"] if part is None or by[a]["partition"] == part]
    pairs = [(a, c) for a, c in zip(C["anchor"], C["candidate"])
             if (part is None or by[a]["partition"] == part) and in_scope(plan, name, by[c], by[a])]
    used = {a for a, _ in pairs}
    lone = [a for a in anchors if a not in used and in_scope(plan, name, by[a], by[a])]
    first = {p: i for i, p in enumerate(PARTS)}
    items = sorted(pair_items(M, pairs, lone, "pair"), key=lambda i: (first.get(by[i["anchor"]]["partition"], 9), i["id"]))
    sfx = f".{part}" if part else ""
    res = eng.run(items, "pair" + sfx, handle_signals=signals)
    failed, done = list(res["failed"]), []
    rel, why, val = read_pairs(res["results"])
    outside = {k: v for k, v in rel.items() if not inside(k)}
    rel, n = {k: v for k, v in rel.items() if inside(k)}, plan["settings"]["closure_rounds"] if rounds is None else rounds
    stream = {m["id"]: i for i, m in enumerate(M)}
    while res["complete"] and len(done) < n:
        more = reconcile.closure_pairs(sorted({m for k in rel for m in k}), rel)
        if not more:
            break
        more = [(a, b) if stream[a] > stream[b] else (b, a) for a, b in more]
        st = f"closure{len(done) + 1}"
        res = eng.run(pair_items(M, more, [], st), st + sfx)
        failed += res["failed"]
        r2_, w2, _ = read_pairs(res["results"])
        rel |= r2_
        why |= w2
        done.append(len(more))
    left = len(reconcile.closure_pairs(sorted({m for k in rel for m in k}), rel)) if not failed else None
    return {"rel": rel, "why": why, "validity": val, "cross_part": outside, "failed": failed, "complete": not failed,
            "closure_rounds": done, "closure_left": left, "stop_reason": eng.stop_reason,
            "expected": {k for k in (reconcile.key(a, c) for a, c in pairs) if inside(k)}}


def needed(plan: dict, name: str, a: dict, b: dict, others: list[str]) -> bool:
    """Whether this annotator must judge (candidate a, anchor b): in its scope, or another one's SAME_EVENT or UNCERTAIN."""
    return in_scope(plan, name, a, b) or any(v in ("SAME_EVENT", "UNCERTAIN") for v in others)


def _ordered(k, stream):
    b, a = sorted(k, key=stream.get, reverse=True)
    return a, b                                            # (earlier, later)


def cross_pairs(plan: dict, name: str, M: list[dict], ann: dict[str, dict]) -> list[tuple[str, str]]:
    """Pairs another annotator judged that this one must judge too and has not seen."""
    by, stream = {m["id"]: m for m in M}, {m["id"]: i for i, m in enumerate(M)}
    out = []
    for k in sorted({k for a, r in ann.items() if a != name for k in r["rel"]} - set(ann[name]["rel"])):
        a, b = _ordered(k, stream)
        if needed(plan, name, by[a], by[b], [r["rel"][k] for x, r in ann.items() if x != name and k in r["rel"]]):
            out.append((b, a))
    return out


def cross(plan: dict, name: str, M: list[dict], ann: dict[str, dict], eng: engine.Engine, part: str | None = None) -> dict:
    """Judge them, after every annotator has finished `annotate` for the part. Returns this annotator's merged result."""
    res = eng.run(pair_items(M, cross_pairs(plan, name, M, ann), [], "cross"), "cross" + (f".{part}" if part else ""))
    rel, why, _ = read_pairs(res["results"])
    r = ann[name]
    return {**r, "rel": r["rel"] | rel, "why": r["why"] | why, "failed": r["failed"] + res["failed"],
            "complete": r["complete"] and res["complete"], "cross": len(rel), "stop_reason": res["stop_reason"]}


def replay(plan: dict, M: list[dict], C: pd.DataFrame, root: Path, part: str | None = None) -> dict[str, dict]:
    return {a: annotate(plan, a, M, C, make_engine(plan, a, root, False, NoBudget()), part=part)
            for a in plan["annotators"]}


# ---------------------------------------------------------------- adjudication


def adjudication_items(M: list[dict], U: list[list[str]], cs: list[dict], why: dict[str, dict]) -> list[dict]:
    by, sysp, out = {m["id"]: m for m in M}, {}, []

    def system_of(sc: str) -> str:
        if sc not in sysp:
            sysp[sc] = prompts.system("adjudicate", sc)
        return sysp[sc]
    for n, c in enumerate(cs):
        if c["oversize"]:
            continue
        labs = {u: f"U{i}" for i, u in enumerate(sorted(c["units"], key=lambda u: cohort.order("unit", U[u][0])), 1)}
        of = {m: labs[u] for u in c["units"] for m in U[u]}
        ops = []
        for a, b in c["pairs"]:
            for j in sorted(why, key=lambda x: cohort.order(f"op:{a}:{b}", x)):      # names hidden, order seeded
                if (a, b) in why[j]:
                    ops.append(f"{of[a]} ~ {of[b]}: {why[j][(a, b)]}")
        rev = {v: k for k, v in labs.items()}
        out.append({"id": f"case:{n}:{hashlib.sha256('|'.join(m for u in c['units'] for m in U[u]).encode()).hexdigest()[:10]}",
                    "system": system_of(prompts.scope_of([by[m] for u in c["units"] for m in U[u]])),
                    "contents": prompts.adjudicate(
                        [(labs[u], [by[m] for m in U[u]]) for u in sorted(labs, key=lambda u: int(labs[u][1:]))],
                        ops[:120]),
                    "schema": prompts.ADJ_SCHEMA,
                    "validate": (lambda x, ls=sorted(rev): prompts.check_adjudicate(x, ls)), "case": n, "rev": rev})
    return out


def read_adjudication(results: list[dict]) -> dict[int, dict]:
    return {r["item"]["case"]: {"groups": [[r["item"]["rev"][u] for u in g] for g in r["answer"]["groups"]],
                                "uncertain": {r["item"]["rev"][u] for u in r["answer"]["uncertain_units"]},
                                "rationale": r["answer"]["rationale"]} for r in results}


def state(tag: str, root: Path, part: str | None = None) -> dict:
    """Replay every annotator from its cache and build consensus, units and cases of a partition."""
    plan = load_plan(tag, root)
    M, C = get_mentions(plan, root), candidate_table(tag, root)
    base = replay(plan, M, C, root, part)
    ann = base
    if not any(r["failed"] for r in base.values()):
        ann = {a: cross(plan, a, M, base, make_engine(plan, a, root, False, NoBudget()), part) for a in base}
    bad = {a: len(r["failed"]) for a, r in ann.items() if r["failed"]}
    judged = {a: r["rel"] for a, r in ann.items()}
    by, stream = {m["id"]: m for m in M}, {m["id"]: i for i, m in enumerate(M)}
    expected = {}
    for k in {k for r in ann.values() for k in set(r["rel"]) | r["expected"]}:
        x, y = _ordered(k, stream)
        expected[k] = {a for a in ann if k in ann[a]["expected"] or needed(
            plan, a, by[x], by[y], [r["rel"][k] for n, r in ann.items() if n != a and k in r["rel"]])}
    here = [m["id"] for m in M if part is None or m["partition"] == part]
    ids = here if set(plan["anchors"]) == set(plan["ids"]) else \
        sorted({m for j in judged.values() for k in j for m in k} | set(plan["anchors"]))
    pairs = reconcile.consensus(judged, expected)
    U, cs = reconcile.cases(ids, pairs)
    return {"plan": plan, "M": M, "C": C, "ann": ann, "pairs": pairs, "ids": ids, "U": U, "cases": cs, "unfinished": bad,
            "part": part}


def adjudicate(tag: str, root: Path, live: bool, budget=None, client=None, settings=None, part: str | None = None,
               transport: str | None = None) -> dict:
    s = state(tag, root, part)
    if s["unfinished"]:
        raise SystemExit(f"annotators are not complete: {s['unfinished']}")
    eng = make_engine(s["plan"], "adjudicator", root, live, budget or NoBudget(), client, settings, transport)
    items = adjudication_items(s["M"], s["U"], s["cases"], {a: r["why"] for a, r in s["ann"].items()})
    return eng.run(items, "adjudicate" + (f".{part}" if part else "")) | {
        "cases": len(s["cases"]), "oversize": sum(c["oversize"] for c in s["cases"])}


def out_dir(tag: str, root: Path, part: str | None) -> Path:
    return home(tag, root) / ("published" if part is None else f"published_{part}")


def publish(tag: str, root: Path | None = None, part: str | None = None, allow_unresolved: bool = True) -> dict:
    root = Path(root or cfg.ROOT)
    s = state(tag, root, part)
    if s["unfinished"]:
        raise SystemExit(f"annotators are not complete: {s['unfinished']}")
    plan = s["plan"]
    items = adjudication_items(s["M"], s["U"], s["cases"], {a: r["why"] for a, r in s["ann"].items()})
    res = make_engine(plan, "adjudicator", root, False, NoBudget()).run(items, "adjudicate-replay")
    answers = read_adjudication(res["results"])
    group_of, status, unresolved = reconcile.assign(s["U"], s["cases"], answers)
    errs = reconcile.check(s["ids"], group_of, status, s["pairs"])
    if errs:
        raise SystemExit(f"reference is inconsistent ({len(errs)}): {errs[:3]}")
    if unresolved and not allow_unresolved:
        raise SystemExit(f"{len(unresolved)} unresolved cases")
    g = defaultdict(list)
    for m, x in group_of.items():
        g[x].append(m)
    ev = {m: r2.event_id(v) for v in g.values() for m in v}
    by = {m["id"]: m for m in s["M"]}
    vote = defaultdict(list)
    for r in s["ann"].values():
        for m, v in r["validity"].items():
            vote[m].append(v)

    def validity(m):
        v = set(vote[m])
        return "unjudged" if not v else "valid" if v == {"VALID"} else "invalid" if v == {"INVALID"} else "ambiguous"
    rows = [{"mention_id": m, "reference_event_id": ev[m], "status": status[m], "validity": validity(m),
             "partition": by[m]["partition"], "article_id": by[m]["article_id"], "day": by[m]["day"],
             "event_size": len(g[group_of[m]]), "n_annotators": len(vote[m]),
             "label_status": "silver", "human_approved": False} for m in sorted(s["ids"])]
    A = pd.DataFrame(rows)
    Pq = pd.DataFrame([{"mention_a": a, "mention_b": b, "decision": p["decision"], "relation": p["relation"], "why": p["why"],
                        **{f"vote_{n}": p["votes"].get(n) for n in plan["annotators"]},
                        **{f"reason_{n}": s["ann"][n]["why"].get((a, b)) for n in plan["annotators"]}}
                       for (a, b), p in sorted(s["pairs"].items())])
    Ev = pd.DataFrame([{"reference_event_id": r2.event_id(v), "size": len(v), "members": sorted(v),
                        "articles": len({by[m]["article_id"] for m in v}), "days": sorted({by[m]["day"] for m in v}),
                        "partitions": sorted({by[m]["partition"] for m in v})} for v in g.values()]).sort_values(
                            "reference_event_id", ignore_index=True)
    Un = pd.DataFrame([{"case": u["case"], "why": u["why"], "units": json.dumps(u["units"])} for u in unresolved],
                      columns=["case", "why", "units"])
    names = list(plan["annotators"])
    agr = reconcile.agreement(s["ann"][names[0]]["rel"], s["ann"][names[1]]["rel"]) if len(names) == 2 else None
    if agr:
        own = [reconcile.own_clusters(s["ids"], s["ann"][n]["rel"])[0] for n in names]
        agr["b3_between_annotators"] = reconcile.bcubed(*own)
    span = Ev["partitions"].map(len)
    if any(len(p["votes"]) < 2 for p in s["pairs"].values() if p["decision"] == "SAME") and len(names) > 1:
        raise SystemExit("a SAME_EVENT pair rests on one annotator")
    prov = {}
    for a in [*plan["annotators"], "adjudicator"]:
        d = home(tag, root) / "cache" / a / "responses"
        recs = [json.loads(f.read_text()) for f in d.glob("*.json")] if d.exists() else []
        prov[a] = cohort._vc(pd.Series([f"{r.get('model')} via {r.get('transport')} effort={r.get('effort')} thinking="
                                        f"{r.get('thinking')} served={r['response'].get('model_version')}" for r in recs],
                                       dtype=object))
    m = {"stage": "reference", "part": part, "provenance": prov, "guideline": plan["guideline"],
         "reference_version": f"{cfg.VERSION}-{tag}" + (f"-{part}" if part else ""), "plan_sha256": plan["plan_sha256"],
         "amendment": {k: plan["amendment"][k] for k in ("id", "sha256", "publication")} if plan.get("amendment") else None,
         "mentions_run": plan["mentions_run"], "prompts": plan["prompts"], "providers": plan["providers"],
         "label_status": "silver: LLM-annotated, not human-verified",
         "stats": {"mentions": len(A), "events": len(Ev), "multi_article_events": int((Ev["articles"] > 1).sum()),
                   "cross_day_events": int(Ev["days"].map(len).gt(1).sum()),
                   "cross_partition_events": int(span.gt(1).sum()), "status": cohort._vc(A["status"]),
                   "validity": cohort._vc(A["validity"]), "pair_decisions": cohort._vc(Pq["decision"]),
                   "same_by_votes": cohort._vc(pd.Series([len(p["votes"]) for p in s["pairs"].values()
                                                          if p["decision"] == "SAME"], dtype=int)),
                   "contradictory_triangles": len(reconcile.contradictions(s["ids"], s["pairs"])),
                   "cases": len(s["cases"]), "unresolved_cases": len(unresolved),
                   "adjudicator_overrides": len(reconcile.overrides(group_of, s["pairs"])),
                   "unjudged_pairs_inside_events": reconcile.unjudged(group_of, s["pairs"]),
                   "closure": {a: {"rounds": r["closure_rounds"], "left": r["closure_left"]} for a, r in s["ann"].items()},
                   "agreement": agr}}
    fp = runs.fingerprint({"plan": plan["plan_sha256"], "assign": sorted(ev.items()), "status": sorted(status.items())}
                          | ({"amendment": plan["amendment"]["sha256"]} if plan.get("amendment") else {}))
    cur = runs.current(out_dir(tag, root, part))
    if cur and cur[1]["input_fingerprint"] == fp:
        return cur[1] | {"kept": True}
    return cohort._publish(out_dir(tag, root, part),
                           {"assignments.parquet": (A, None), "pairs.parquet": (Pq, None), "events.parquet": (Ev, None),
                            "unresolved.parquet": (Un, None)}, m | {"input_fingerprint": fp})


def scope_budget(plan: dict, name: str, root: Path, cap: float | None = None) -> Budget:
    cap = cap if cap is not None else plan["annotators"].get(name, {}).get("cap_usd")
    if not cap:
        raise SystemExit(f"{name} has no approved cap in the plan of {plan['tag']}")
    return Budget(home(plan["tag"], root), name, cap)


def workload(tag: str, root: Path | None = None) -> dict:
    """Requests and input sizes per annotator, offline."""
    root = Path(root or cfg.ROOT)
    plan = load_plan(tag, root)
    M, C = get_mentions(plan, root), candidate_table(tag, root)
    by, out = {m["id"]: m for m in M}, {}
    for a in plan["annotators"]:
        ps = [(x, y) for x, y in zip(C["anchor"], C["candidate"]) if in_scope(plan, a, by[y], by[x])]
        used = {x for x, _ in ps}
        its = pair_items(M, ps, [x for x in plan["anchors"] if x not in used and in_scope(plan, a, by[x], by[x])], "pair")
        ch = [len(i["system"]) + len(i["contents"]) for i in its]
        out[a] = {"requests": len(its), "pairs": len(ps), "input_chars": sum(ch),
                  "by_partition": dict(Counter(by[i["anchor"]]["partition"] for i in its))}
    return out


def data_dir() -> Path:
    return Path(proc.DATA_DIR)
