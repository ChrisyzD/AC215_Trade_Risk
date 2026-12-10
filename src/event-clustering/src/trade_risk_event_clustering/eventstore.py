"""Persistent events on top of the rolling 7-day BGE clustering (`event-store-v1`).

    python -m trade_risk_event_clustering.eventstore --data DATA --grouping-dir G --as-of D \
        --scope policy=RUN [--scope disruption=RUN] [--carry disruption] --stories STORIES.jsonl.gz \
        --vector-cache DIR --out-dir DIR

The rolling job re-clusters the last seven days from scratch, so its cluster ids change whenever a mention joins or
leaves. This step runs after it and before publication and gives each cluster a persistent event id:

1. A new cluster takes the event it shares the most mentions with (greedy, one cluster per event). The mentions of an
   event stay in the store after they leave the window.
2. A cluster that shares no mention with any event may continue a stored event whose representative vector (the
   normalised mean of its in-window mention vectors) is very close: same scope, compatible identity fields, a cosine
   above `hist_threshold`, a clear margin over the runner-up, and the cluster is also that event's best cluster.
   Anything less certain founds a new event.
3. A cluster that overlaps several events, or an event that overlaps several clusters, is a merge or a split. Only
   the minimum is done: the best match keeps the id, the others are linked (`merge_candidate`, `split_from`), nothing is
   fused and no alias table exists. The current snapshot decides which event holds a mention.

An event id is `evt-` plus a hash of the founding mention id, so it never depends on later members. The step is a
function of (previous store, this snapshot): running it again over the same snapshot changes nothing.

Lifecycle: `activity` is `quiet` once the newest mention is `quiet_days` old (derived, never stored as resolved).
`lifecycle` is `ongoing`, `resolved` or `unknown`. Disruption takes it from `disruption_status` and calls an event
resolved only when the latest known status is resolved and most of the last three known statuses agree. Policy has no
end evidence in the extraction output and stays `unknown`. A resolved event is dropped `resolved_retention_days` after
`resolved_at`; there is no other expiry.

Outputs (gzip JSONL and npz, written to --out-dir, then published as exports of a grouping revision):

    event-store-v1             line 1 {"meta": ...}; then {"kind": "event", ...} and {"kind": "member", ...} rows
    event-store-vectors-v1     per scope: ids__<scope>, vec__<scope> (event representative vectors; internal state)

The previous store is read from the newest published revision that carries both exports with matching hashes. A
failed or refused run therefore never resets event ids: the next run reads the last good state.

Exit codes: 0 written; 2 refused (input or contract error); 1 unexpected error. Nothing is written unless 0.
"""

from __future__ import annotations

import argparse
import copy
import gzip
import hashlib
import io as _io
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

SCHEMA = "event-store-v1"
VECTORS = "event-store-vectors-v1"
SCOPES = ("policy", "disruption")
# hist_threshold 0.90: on the seven-day data (3-day sliding windows) matches at 0.82-0.90 joined unrelated stories under
# one persistent event about as often as not, while all 14 at 0.90 or above were the same event; a miss only founds a new one
PARAMS = {"hist_threshold": 0.90, "hist_margin": 0.03, "related_threshold": 0.72, "related_per_event": 3,
          "quiet_days": 7, "resolved_retention_days": 30}


class Refused(ValueError):
    """An input or contract error: no store file may be written."""


# ---------------------------------------------------------------- small helpers


def event_id(scope: str, founder_mention_id: str, n: int = 0) -> str:
    """`evt-` + hash of the founding mention. `n` > 0 only when that id is already taken (the founder moved elsewhere)."""
    body = f"{scope}|{founder_mention_id}" + (f"|{n}" if n else "")
    return "evt-" + hashlib.sha256(body.encode()).hexdigest()[:12]


def _day(stamp: str) -> datetime:
    return datetime.strptime(stamp[:10].replace("-", ""), "%Y%m%d")


def _unit(v):
    n = float(np.linalg.norm(v))
    return (v / n).astype("float32") if n > 0 else v.astype("float32")


def _status(stamp, as_of_day: datetime, quiet_days: int) -> str:
    return "quiet" if (as_of_day - _day(stamp)).days >= quiet_days else "active"


def _compatible(a: dict, b: dict) -> bool:
    """Identity constraint for a match without shared mentions. Only fields both sides actually have can disagree."""
    for key in ("countries", "disruption_types"):
        x, y = set(a.get(key) or ()), set(b.get(key) or ())
        if x and y and not (x & y):
            return False
    return True


# ---------------------------------------------------------------- lifecycle


CONFLICT_WINDOW = 5     # recent known statuses checked for a resolved -> not-resolved flip (a chained cluster does this)


def _flipped(statuses: list[str]) -> bool:
    seen = False
    for st in statuses:
        if st == "resolved":
            seen = True
        elif seen:
            return True
    return False


def lifecycle(scope: str, members: list[dict], prior: dict | None) -> tuple[str, str | None, str]:
    """(lifecycle, resolved_at, basis). Policy has no end evidence: unknown. Disruption: resolved needs the latest known
    status to be resolved and at least two of the last three known statuses (or the only one) to agree, and no
    resolved -> ongoing/threatened flip among the last five (that is conflicting evidence: unknown)."""
    if scope != "disruption":
        return "unknown", None, "none"
    known = sorted((m for m in members if m.get("disruption_status") in ("threatened", "ongoing", "resolved")),
                   key=lambda m: (m["crawl_time"], m["mention_id"]))
    if not known:
        return "unknown", None, "none"
    last = known[-3:]
    resolved = [m for m in last if m["disruption_status"] == "resolved"]
    if last[-1]["disruption_status"] == "resolved" and (len(last) == 1 or len(resolved) >= 2):
        if _flipped([m["disruption_status"] for m in known[-CONFLICT_WINDOW:]]):
            return "unknown", None, "conflicting_status"     # reported over, then ongoing again: the whole event is not known to be over
        if prior and prior.get("lifecycle") == "resolved" and prior.get("resolved_at"):
            return "resolved", prior["resolved_at"], "disruption_status"
        return "resolved", last[-1]["crawl_time"], "disruption_status"
    return "ongoing", None, "disruption_status"


# ---------------------------------------------------------------- the reconciliation


def reconcile(prior: dict | None, clusters: list[dict], as_of: str, scope: str, params: dict | None = None) -> tuple[dict, dict]:
    """Give each cluster of this snapshot a persistent event, update the store, apply lifecycle and retention.

    prior:    {"events": {id: event}, "members": {mention_id: member}, "vectors": {id: ndarray}} or None
    clusters: [{"cluster_id", "members": [member dicts], "vectors": ndarray (n, d), aligned with members}]
    Returns (state, report); `prior` is not modified."""
    P = {**PARAMS, **(params or {})}
    events = copy.deepcopy(prior["events"]) if prior else {}
    members = copy.deepcopy(prior["members"]) if prior else {}
    vecs = {k: v.copy() for k, v in prior["vectors"].items()} if prior else {}
    end = _day(as_of)
    rep = Counter({k: 0 for k in ("matched_by_overlap", "matched_by_similarity", "ambiguous_matches", "new_events",
                                  "moved_mentions", "splits", "merge_candidates", "absorbed_events", "reopened",
                                  "removed_resolved")})
    conflicts = []                                   # what the minimal split/merge handling decided, for the manifest
    m2e = {mid: m["event_id"] for mid, m in members.items()}
    for m in members.values():
        m["in_window"], m["snapshot_cluster_id"] = False, None
    for e in events.values():
        e["snapshot_cluster_id"] = None

    # 1. shared mentions: greedy, largest overlap first, one cluster per event
    pairs = []
    for ci, c in enumerate(clusters):
        for eid, n in Counter(m2e[m["mention_id"]] for m in c["members"] if m["mention_id"] in m2e).items():
            pairs.append((n, ci, eid))
    pairs.sort(key=lambda p: (-p[0], events[p[2]]["first_seen"], p[2], p[1]))
    c2e, e2c, skipped = {}, {}, []
    for n, ci, eid in pairs:
        if ci in c2e or eid in e2c:
            skipped.append((n, ci, eid))
            continue
        c2e[ci], e2c[eid] = eid, ci
    rep["matched_by_overlap"] = len(c2e)
    by_overlap = set(c2e)

    # 2. no shared mention: a stored event whose representative vector is very close, with a clear margin
    centroid = [_unit(c["vectors"].mean(axis=0)) if len(c["members"]) else None for c in clusters]
    open_c = [ci for ci in range(len(clusters)) if ci not in c2e and centroid[ci] is not None]
    open_e = sorted(e for e in events if e not in e2c and e in vecs)
    ambiguous = []
    if open_c and open_e:
        S = np.stack([centroid[ci] for ci in open_c]) @ np.stack([vecs[e] for e in open_e]).T
        M = np.where(S >= P["hist_threshold"] - P["hist_margin"], S, -1.0)      # a runner-up further away cannot matter
        for i, j in np.argwhere(M > -1.0):
            ci = open_c[int(i)]
            ident = {"countries": {x for m in clusters[ci]["members"] for x in (m.get("countries") or ())},
                     "disruption_types": {m["disruption_type"] for m in clusters[ci]["members"] if m.get("disruption_type")}}
            if not _compatible(ident, events[open_e[int(j)]]):
                M[i, j] = -1.0
        taken_c, taken_e = set(), set()
        order = sorted(((M[i, j], i, j) for i in range(len(open_c)) for j in range(len(open_e))
                        if M[i, j] >= P["hist_threshold"]), key=lambda t: (-t[0], t[1], t[2]))
        for sim, i, j in order:
            if i in taken_c or j in taken_e:
                continue
            row = np.sort(M[i])[::-1]
            col = np.sort(M[:, j])[::-1]
            clear = (len(row) < 2 or sim - row[1] >= P["hist_margin"]) and (len(col) < 2 or sim - col[1] >= P["hist_margin"])
            mutual = int(np.argmax(M[:, j])) == i and int(np.argmax(M[i])) == j
            if clear and mutual:
                c2e[open_c[i]], e2c[open_e[j]] = open_e[j], open_c[i]
                taken_c.add(i)
                taken_e.add(j)
                rep["matched_by_similarity"] += 1
                conflicts.append({"type": "similarity_match", "event_id": open_e[j], "score": round(float(sim), 4)})
            else:
                ambiguous.append((open_c[i], open_e[j], float(sim)))
                conflicts.append({"type": "ambiguous_match", "event_id": open_e[j], "score": round(float(sim), 4)})
                rep["ambiguous_matches"] += 1

    # 3. everything else founds an event, named after its earliest mention
    created = {}
    for ci, c in enumerate(clusters):
        if ci in c2e or not c["members"]:
            continue
        founder = min(c["members"], key=lambda m: (m["crawl_time"], m["mention_id"]))["mention_id"]
        n = 0
        while event_id(scope, founder, n) in events:
            n += 1
        eid = event_id(scope, founder, n)
        created[ci] = eid
        c2e[ci] = eid
        events[eid] = {"event_id": eid, "scope": scope, "founder_mention_id": founder, "links": [],
                       "first_seen": None, "countries": [], "disruption_types": []}
        rep["new_events"] += 1

    # 4. memberships: the current snapshot decides; a mention that changes event is counted, never duplicated
    for ci, c in enumerate(clusters):
        eid = c2e.get(ci)
        if eid is None:
            continue
        events[eid]["snapshot_cluster_id"] = c["cluster_id"]
        for m in c["members"]:
            old = m2e.get(m["mention_id"])
            if old and old != eid:
                rep["moved_mentions"] += 1
            members[m["mention_id"]] = {**{k: v for k, v in m.items() if k != "vector"}, "event_id": eid,
                                        "in_window": True, "snapshot_cluster_id": c["cluster_id"]}
            m2e[m["mention_id"]] = eid

    # conflicts become links between events; nothing is merged or renamed
    def link(a, b, kind, score):
        if a == b:
            return
        for x, y in ((a, b), (b, a)):
            L = events[x]["links"]
            if not any(r["event_id"] == y and r["type"] == kind for r in L):
                L.append({"event_id": y, "type": kind, "score": round(float(score), 4)})
    for n, ci, eid in skipped:
        mine = c2e.get(ci)
        if mine is None or mine == eid or eid not in events:
            continue
        kind = "merge_candidate" if ci in by_overlap else "split_from"
        link(mine, eid, kind, n / max(1, len(clusters[ci]["members"])))
        rep["merge_candidates" if kind == "merge_candidate" else "splits"] += 1
        conflicts.append({"type": kind, "event_id": mine, "other_event_id": eid, "shared_mentions": n})
    for ci, eid, sim in ambiguous:
        if c2e.get(ci) and c2e[ci] != eid:
            link(c2e[ci], eid, "continues", sim)

    # 5. recompute each event from its members, then lifecycle and retention
    by_event = {}
    for m in members.values():
        by_event.setdefault(m["event_id"], []).append(m)
    cvec = {}
    for ci, c in enumerate(clusters):
        if ci in c2e and len(c["members"]):
            cvec[c2e[ci]] = c
    for eid in sorted(events):
        e, ms = events[eid], by_event.get(eid, [])
        if not ms:                                   # every mention moved to another event: it was absorbed
            del events[eid]
            vecs.pop(eid, None)
            rep["absorbed_events"] += 1
            conflicts.append({"type": "absorbed", "event_id": eid})
            continue
        c = cvec.get(eid)
        if c is not None:
            V = c["vectors"]
            vecs[eid] = _unit(V.mean(axis=0))
            near = int(np.argmax(V @ vecs[eid]))
            r = c["members"][near]
            e["representative"] = {k: r.get(k) for k in ("mention_id", "article_id", "story_id", "title", "url", "source", "date")}
        stamps = sorted(m["crawl_time"] for m in ms)
        e["first_seen"], e["last_seen"] = stamps[0], stamps[-1]
        e["n_mentions_total"] = len(ms)
        e["n_articles_total"] = len({m["article_id"] for m in ms})
        e["n_stories"] = len({m["story_id"] for m in ms if m.get("story_id")})
        e["countries"] = sorted({x for m in ms for x in (m.get("countries") or ())})
        e["disruption_types"] = sorted({m["disruption_type"] for m in ms if m.get("disruption_type")})
        was = e.get("lifecycle")
        e["lifecycle"], e["resolved_at"], e["lifecycle_basis"] = lifecycle(scope, ms, e)
        if was == "resolved" and e["lifecycle"] != "resolved":
            rep["reopened"] += 1
        e["activity"] = _status(e["last_seen"], end, P["quiet_days"])
        e["status"] = ("closed" if e["lifecycle"] == "resolved" else "dormant" if e["activity"] == "quiet" else "active")
        e["in_window"] = any(m["in_window"] for m in ms)
        if e["lifecycle"] == "resolved" and (end - _day(e["resolved_at"])).days > P["resolved_retention_days"]:
            for m in ms:
                members.pop(m["mention_id"], None)
            del events[eid]
            vecs.pop(eid, None)
            rep["removed_resolved"] += 1
    for e in events.values():
        e["links"] = [r for r in e["links"] if r["event_id"] in events]

    # 6. related events: centroid similarity between retained events (recomputed), plus the links above
    ids = sorted(e for e in events if e in vecs)
    computed = {e: [] for e in ids}
    if len(ids) > 1:
        V = np.stack([vecs[e] for e in ids])
        S = V @ V.T
        np.fill_diagonal(S, -1.0)
        for i, e in enumerate(ids):
            top = np.argsort(-S[i], kind="stable")[: P["related_per_event"]]
            for j in top:
                if S[i, j] >= P["related_threshold"]:
                    computed[e].append({"event_id": ids[j], "type": "related", "score": round(float(S[i, j]), 4)})
    edges = {}                                       # an edge either side chose is shown on both ends
    for e, L in computed.items():
        for r in L:
            k = tuple(sorted((e, r["event_id"])))
            edges[k] = max(edges.get(k, -1.0), r["score"])
    adj: dict[str, list] = {}
    for (a, b), sc in edges.items():
        adj.setdefault(a, []).append({"event_id": b, "type": "related", "score": sc})
        adj.setdefault(b, []).append({"event_id": a, "type": "related", "score": sc})
    for eid, e in events.items():
        seen = {(r["event_id"], r["type"]) for r in e["links"]}
        extra = [r for r in adj.get(eid, []) if (r["event_id"], "related") not in seen]
        e["related"] = sorted(e["links"] + extra, key=lambda r: (-r["score"], r["event_id"], r["type"]))
    rep["events"], rep["members"] = len(events), len(members)
    return {"events": events, "members": members, "vectors": vecs}, {**rep, "conflicts": conflicts[:50]}


# ---------------------------------------------------------------- files


def _gz_lines(path: Path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def _event_row(e: dict) -> dict:
    keys = ("event_id", "scope", "snapshot_cluster_id", "status", "lifecycle", "activity", "lifecycle_basis", "first_seen",
            "last_seen", "resolved_at", "n_articles_total", "n_mentions_total", "n_stories", "in_window",
            "founder_mention_id", "countries", "disruption_types", "representative", "related")
    return {"kind": "event", **{k: e.get(k) for k in keys}}


MEMBER_KEYS = ("event_id", "mention_id", "story_id", "article_id", "title", "url", "source", "date", "crawl_time",
               "in_window", "snapshot_cluster_id", "disruption_status", "disruption_type", "countries")


def write(out_dir: Path, states: dict[str, dict], meta: dict, stamp: str) -> dict:
    """Write both files, deterministically ordered; returns paths, sha256 and row counts."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    main, side = out_dir / f"event-store-{stamp}.jsonl.gz", out_dir / f"event-store-vectors-{stamp}.npz"
    buf = _io.BytesIO()
    rows = 0
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as g:
        g.write((json.dumps({"meta": meta}, sort_keys=True) + "\n").encode())
        for scope in sorted(states):
            st = states[scope]
            for eid in sorted(st["events"], key=lambda k: (st["events"][k]["first_seen"], k)):
                g.write((json.dumps(_event_row(st["events"][eid]), sort_keys=True) + "\n").encode())
                rows += 1
            for m in sorted(st["members"].values(), key=lambda m: (m["event_id"], m["crawl_time"], m["mention_id"])):
                g.write((json.dumps({"kind": "member", **{k: m.get(k) for k in MEMBER_KEYS}}, sort_keys=True) + "\n").encode())
                rows += 1
    tmp = main.with_name(main.name + ".tmp")
    tmp.write_bytes(buf.getvalue())
    tmp.replace(main)
    arrays = {}
    for scope, st in states.items():
        ids = sorted(st["vectors"])
        arrays[f"ids__{scope}"] = np.array(ids, dtype=str)
        arrays[f"vec__{scope}"] = (np.stack([st["vectors"][i] for i in ids]).astype("float32") if ids
                                   else np.zeros((0, 0), dtype="float32"))
    tmp = side.with_name(side.name + ".tmp.npz")
    np.savez(tmp, **arrays)
    tmp.replace(side)
    return {"out": str(main), "vectors_out": str(side), "rows": rows, "sha256": _sha(main), "vectors_sha256": _sha(side)}


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_state(main: Path, side: Path | None) -> dict[str, dict]:
    """{scope: state} from a written pair. A missing vectors file leaves the events without a vector (no similarity match)."""
    out: dict[str, dict] = {}
    vecs = {}
    if side is not None and Path(side).exists():
        with np.load(side, allow_pickle=False) as z:
            for k in z.files:
                if k.startswith("ids__"):
                    sc = k[5:]
                    vecs[sc] = dict(zip([str(i) for i in z[k]], z[f"vec__{sc}"]))
    for r in _gz_lines(Path(main)):
        if "meta" in r:
            continue
        sc = r.get("scope") or None
        if r["kind"] == "event":
            st = out.setdefault(r["scope"], {"events": {}, "members": {}, "vectors": vecs.get(r["scope"], {})})
            e = {k: v for k, v in r.items() if k != "kind"}
            e["links"] = [x for x in (r.get("related") or []) if x["type"] != "related"]
            st["events"][r["event_id"]] = e
    owner = {eid: sc for sc, st in out.items() for eid in st["events"]}
    for r in _gz_lines(Path(main)):
        if r.get("kind") == "member" and r["event_id"] in owner:
            out[owner[r["event_id"]]]["members"][r["mention_id"]] = {k: v for k, v in r.items() if k != "kind"}
    return out


def read_prior(grouping: Path) -> tuple[dict[str, dict], str | None]:
    """The store of the newest published revision that carries both exports and whose files match their hashes."""
    from trade_risk_event_clustering import grouping as G
    cur = G.pointer(Path(grouping))
    revs = [cur["revision"]] if cur else []
    revs += [r for r in reversed(G.revisions(Path(grouping))) if r not in revs]
    for rev in revs:
        try:
            man = G.verify(Path(grouping), rev)
            ex = man.get("exports") or {}
            if SCHEMA not in ex or VECTORS not in ex:
                continue
            base = Path(grouping) / "revisions" / rev
            return read_state(base / ex[SCHEMA]["path"], base / ex[VECTORS]["path"]), rev
        except (G.Refused, OSError, ValueError, KeyError):
            continue
    return {}, None


# ---------------------------------------------------------------- the step


def _stories(path: Path | None) -> dict[str, dict]:
    if not path:
        return {}
    op = gzip.open if str(path).endswith(".gz") else open
    with op(path, "rt", encoding="utf-8") as f:
        return {r["id"]: r for r in (json.loads(x) for x in f if x.strip())}


def _clusters(data: Path, run: Path, scope: str, vector_cache: Path | None, stories: dict) -> tuple[list[dict], dict]:
    """The clusters of a selected run with their mentions and vectors, from the run and the cached vector store."""
    import pandas as pd
    from trade_risk_event_clustering import production, represent
    man = json.loads((run / "manifest.json").read_text())
    if man.get("scope") != scope:
        raise Refused(f"{run.name}: a {man.get('scope')} run is not a {scope} run")
    A = pd.read_parquet(run / "assignments.parquet")
    window = man["window"]
    M, _, _ = production.load_window(Path(data), window["days"], scope, allow_missing=True, accept_partial=True)
    ids = {m["mention_id"] for m in M}
    if ids != set(A.mention_id) or hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest() != man["mention_ids_sha256"]:
        raise Refused(f"{run.name}: the daily inputs changed since this run; cluster again first")
    enc = (man.get("config") or {}).get("encoder") or {}
    try:
        X = represent.vectors(None, M, enc.get("variant", "desc"), man["checkpoint"],
                              Path(vector_cache) if vector_cache else None)
    except LookupError as e:
        raise Refused(f"{run.name}: vectors are not cached ({e})") from e
    pos = {m["mention_id"]: i for i, m in enumerate(M)}
    A = A.sort_values(["crawl_time", "article_id", "mention_index", "mention_id"], kind="stable")
    out, by = [], {}
    for r in A.to_dict("records"):
        m = M[pos[r["mention_id"]]]
        st = stories.get(r["story_id"]) or {}
        row = {"mention_id": r["mention_id"], "story_id": r["story_id"], "article_id": r["article_id"],
               "title": r["title"], "url": st.get("url"), "source": r["source_name"], "date": r["day"],
               "crawl_time": str(m["crawl_time"]), "disruption_status": m.get("disruption_status"),
               "disruption_type": m.get("disruption_type"),
               "countries": [str(x) for x in (m.get("countries") if m.get("countries") is not None else [])]}
        by.setdefault(r["cluster_id"], []).append((row, pos[r["mention_id"]]))
    for cid in sorted(by):
        out.append({"cluster_id": cid, "members": [r for r, _ in by[cid]],
                    "vectors": np.stack([X[i] for _, i in by[cid]]).astype("float32")})
    return out, man


def run(data: Path, grouping: Path, as_of: str, scopes: dict[str, str], carry: list[str], out_dir: Path, *,
        stories: Path | None = None, vector_cache: Path | None = None, outputs: Path = Path("/outputs"),
        method: str = "bge-pretrained", params: dict | None = None) -> dict:
    prior, base = read_prior(grouping)
    stories_by_id = _stories(stories)
    states, report = {}, {}
    for scope, run_id in scopes.items():
        if scope not in SCOPES:
            raise Refused(f"unknown scope {scope!r}")
        rdir = Path(outputs) / scope / method / "runs" / run_id
        if not (rdir / "manifest.json").is_file():
            raise Refused(f"no clustering run {rdir}")
        vc = Path(str(vector_cache).replace("{scope}", scope)) if vector_cache else None
        clusters, man = _clusters(Path(data), rdir, scope, vc, stories_by_id)
        end = man["window"]["end"]
        if end != as_of:
            raise Refused(f"{scope}: the run's window ends {end}, not {as_of}")
        states[scope], rp = reconcile(prior.get(scope), clusters, as_of, scope, params)
        report[scope] = {"source": "reconciled", "run": run_id, **rp}
    for scope in carry:
        if scope in prior and scope not in states:
            states[scope] = prior[scope]
            report[scope] = {"source": "carried_forward", "events": len(prior[scope]["events"]),
                             "members": len(prior[scope]["members"])}
    if not states:
        raise Refused("nothing to write: no scope was reconciled or carried")
    now = datetime.now(timezone.utc)
    meta = {"schema": SCHEMA, "as_of": as_of, "created_at": now.isoformat(timespec="seconds"),
            "base_revision": base, "params": {**PARAMS, **(params or {})}, "scopes": report}
    done = write(out_dir, states, meta, now.strftime("%Y%m%dT%H%M%S"))
    return {**done, "base_revision": base, "scopes": report}


def main(argv=None):
    p = argparse.ArgumentParser(prog="eventstore", description=__doc__.split("\n\n")[0])
    p.add_argument("--data", type=Path, default=Path("/data"))
    p.add_argument("--grouping-dir", type=Path, required=True)
    p.add_argument("--as-of", required=True)
    p.add_argument("--scope", action="append", default=[], metavar="SCOPE=RUN_ID")
    p.add_argument("--carry", action="append", default=[], metavar="SCOPE")
    p.add_argument("--stories", type=Path)
    p.add_argument("--vector-cache", type=Path, help="the vector store folder of the clustering job; {scope} is replaced")
    p.add_argument("--outputs", type=Path, default=Path("/outputs"))
    p.add_argument("--method", default="bge-pretrained")
    p.add_argument("--out-dir", type=Path, required=True)
    a = p.parse_args(argv)
    try:
        scopes = dict(s.split("=", 1) for s in a.scope)
        res = run(a.data, a.grouping_dir, a.as_of, scopes, a.carry, a.out_dir, stories=a.stories,
                  vector_cache=a.vector_cache, outputs=a.outputs, method=a.method)
    except (Refused, ValueError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
