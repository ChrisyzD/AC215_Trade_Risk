"""Export event membership for the API: which served story belongs to which BGE event (`event-membership-v1`).

    python -m trade_risk_event_clustering.membership --stories STORIES.jsonl[.gz] \
        --policy RUN --disruption RUN --data DATA --out membership.jsonl.gz

A RUN is a snapshot run folder (`<root>/<scope>/<method>/runs/<id>`) or its method folder with `CURRENT.json`; every
output is checked against its manifest. `--data` is the daily data root the snapshot was built from: each run's
`inputs.parquet` pins the unified `event_mentions` run, which carries `is_primary` and `salience_score` (the snapshot
does not). The story file must be the exact export the API serves; the API refuses a file whose story ids differ.

Output: gzip JSONL. Line 1 is `{"meta": {...}}` (story fingerprint, runs, coverage, largest clusters); every other line
is one mention of a served story:

    {"story_id", "scope", "cluster_id", "mention_id", "article_id", "mention_index", "is_primary", "salience_score",
     "description", "modality", "via": "gkg"}

The join is `assignments.story_id == story.id` (GDELT GKGRECORDID). Mentions whose story is not served (another
report won the dedupe key, or the story file is a different window) are counted in `coverage` and left out. Oversized
clusters are reported in `guards`, never split or dropped. The API reads the file with the standard library, so this
step keeps Parquet out of the serving process.

Exit codes: 0 written; 2 refused (an input or contract error); 1 unexpected error. Nothing is written unless 0.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from trade_risk_event_clustering import io, production, snapshot

SCHEMA = "event-membership-v1"
SCOPES = ("policy", "disruption")
ASSIGNMENT_COLUMNS = {"mention_id", "cluster_id", "story_id", "article_id", "mention_index", "description", "modality"}
MENTION_COLUMNS = {"mention_id", "is_primary", "salience_score"}
LARGEST = 5


class Refused(ValueError):
    """An input or contract error: no membership file may be written."""


def _plain(v):
    v = production._plain(v)
    if hasattr(v, "item"):
        v = v.item()
    return v


def read_stories(path: Path) -> list[dict]:
    op = gzip.open if str(path).endswith(".gz") else open
    with op(path, "rt", encoding="utf-8") as fh:
        rows = [json.loads(x) for x in fh if x.strip()]
    rows = [r for r in rows if "meta" not in r]
    if not rows:
        raise Refused(f"{path}: no stories")
    ids = [r.get("id") for r in rows]
    if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
        raise Refused(f"{path}: story ids must be unique non-empty strings")
    return rows


def ids_sha256(ids) -> str:
    """The fingerprint the API compares with the stories it loaded (order and compression do not matter)."""
    return hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()


def snapshot_run(path: Path) -> tuple[Path, dict, str]:
    """A verified snapshot run: (run folder, manifest, manifest sha256)."""
    path = Path(path)
    try:
        if (path / "CURRENT.json").is_file():
            run, m = io.current(path)
        else:
            run = path
            m = json.loads((run / "manifest.json").read_text())
            for name, out in m["outputs"].items():
                if Path(name).name != name or io.sha256(run / name) != out["sha256"]:
                    raise Refused(f"{run / name}: does not match its manifest")
    except SystemExit as exc:          # io.current reports a mismatch this way
        raise Refused(str(exc)) from exc
    except (OSError, KeyError, json.JSONDecodeError) as exc:
        raise Refused(f"{path}: not a readable snapshot run ({type(exc).__name__}: {exc})") from exc
    if m.get("schema") != snapshot.SCHEMA:
        raise Refused(f"{run}: schema {m.get('schema')!r}, expected {snapshot.SCHEMA!r}")
    return run, m, io.sha256(run / "manifest.json")


def unified_mentions(inputs: pd.DataFrame, data: Path, scope: str) -> pd.DataFrame:
    """is_primary and salience_score of every mention, from the unified runs the snapshot's days pinned."""
    frames = []
    for prov in inputs.provenance_json:
        p = json.loads(prov)
        if p.get("status") == "missing" or not p.get("unified"):
            continue
        link = p["unified"]
        try:
            run, _ = production._run(production.directory(link["dir"], Path(data)), link["run_id"], link["manifest_sha256"])
        except (production.InputError, OSError, KeyError) as exc:
            raise Refused(f"{p.get('day')}: pinned event_mentions run unreadable ({exc})") from exc
        U = pd.read_parquet(run / "event_mentions.parquet")
        if missing := (MENTION_COLUMNS | {"event_type"}) - set(U):
            raise Refused(f"{run}: event_mentions missing columns {sorted(missing)}")
        frames.append(U[U.event_type.eq(scope)][sorted(MENTION_COLUMNS)])
    if not frames:
        return pd.DataFrame(columns=sorted(MENTION_COLUMNS))
    U = pd.concat(frames, ignore_index=True).drop_duplicates("mention_id")
    return U


def build(stories_path: Path, runs: dict[str, Path], data: Path) -> tuple[dict, list[dict]]:
    if not runs:
        raise Refused("no snapshot run given")
    stories = read_stories(stories_path)
    served = {r["id"]: r for r in stories}
    by_category = Counter(r.get("category") for r in stories)
    meta = {"schema": SCHEMA, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "stories": {"path": str(stories_path), "sha256": io.sha256(stories_path), "n": len(stories),
                        "ids_sha256": ids_sha256(served), "by_category": dict(by_category),
                        "days": sorted({str(r.get("crawl_time", ""))[:10] for r in stories})},
            "runs": {}, "coverage": {}, "guards": {"oversized_policy": "report_only", "largest": []}}
    out: list[dict] = []
    for scope, path in runs.items():
        run, m, msha = snapshot_run(path)
        if m.get("scope") != scope:
            raise Refused(f"{run}: scope {m.get('scope')!r} given as --{scope}")
        A = pd.read_parquet(run / "assignments.parquet")
        I = pd.read_parquet(run / "inputs.parquet")
        if missing := ASSIGNMENT_COLUMNS - set(A):
            raise Refused(f"{run}: assignments missing columns {sorted(missing)}")
        U = unified_mentions(I, data, scope).set_index("mention_id")
        if lost := set(A.mention_id) - set(U.index):
            raise Refused(f"{run}: {len(lost)} mentions not in the pinned event_mentions, e.g. {sorted(lost)[:2]}")
        meta["runs"][scope] = {k: _plain(m.get(k)) if not isinstance(m.get(k), (dict, list)) else m.get(k)
                               for k in ("run_id", "method", "model_version", "window", "complete_window",
                                         "accept_partial", "n_mentions", "clusters", "created_at")}
        meta["runs"][scope]["manifest_sha256"] = msha
        meta["runs"][scope]["partial_days"] = [str(d) for d, s in zip(I.day, I.status) if s == "partial"]
        meta["runs"][scope]["missing_days"] = [str(d) for d, s in zip(I.day, I.status) if s == "missing"]
        unmatched, mismatch, rows = 0, 0, []
        for r in A.sort_values(["story_id", "mention_index", "mention_id"], kind="stable").itertuples(index=False):
            sid = _plain(r.story_id)
            if sid is None or sid not in served:
                unmatched += 1
                continue
            mismatch += served[sid].get("category") != scope
            u = U.loc[r.mention_id]
            rows.append({"story_id": sid, "scope": scope, "cluster_id": r.cluster_id, "mention_id": r.mention_id,
                         "article_id": r.article_id, "mention_index": int(r.mention_index),
                         "is_primary": bool(_plain(u.is_primary)) if _plain(u.is_primary) is not None else None,
                         "salience_score": _plain(u.salience_score), "description": _plain(r.description),
                         "modality": _plain(r.modality), "via": "gkg"})
        if len(A) and not rows:
            raise Refused(f"{run}: none of {len(A)} mentions joins the story file; wrong story export?")
        clusters = defaultdict(set)
        per_story = defaultdict(set)
        for x in rows:
            clusters[x["cluster_id"]].add(x["story_id"])
            per_story[x["story_id"]].add(x["cluster_id"])
        in_scope = by_category.get(scope, 0)
        assigned = sum(1 for s in per_story if served[s].get("category") == scope)
        meta["coverage"][scope] = {"stories": in_scope, "assigned": assigned, "unassigned": in_scope - assigned,
                                   "multi_cluster": sum(len(c) > 1 for c in per_story.values()),
                                   "mentions": len(A), "exported": len(rows), "unmatched_mentions": unmatched,
                                   "category_mismatch": mismatch, "clusters": len(clusters)}
        mention_n = Counter(x["cluster_id"] for x in rows)
        meta["guards"]["largest"] += [{"scope": scope, "cluster_id": c, "mentions": mention_n[c], "stories": len(s)}
                                      for c, s in sorted(clusters.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:LARGEST]]
        out += rows
    return meta, out


def write(path: Path, meta: dict, rows: list[dict]) -> dict:
    """Write atomically: a temporary file in the same folder, renamed into place."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=6) as fh:
            fh.write(json.dumps({"meta": meta}, sort_keys=True, ensure_ascii=False) + "\n")
            for r in rows:
                fh.write(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return {"out": str(path), "sha256": io.sha256(path), "bytes": path.stat().st_size, "rows": len(rows)}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m trade_risk_event_clustering.membership", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--stories", type=Path, required=True)
    for s in SCOPES:
        p.add_argument(f"--{s}", type=Path, help=f"{s} snapshot run folder or method folder with CURRENT.json")
    p.add_argument("--data", type=Path, default=io.DATA_DIR, help="daily data root the snapshots were built from")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    try:
        meta, rows = build(a.stories, {s: getattr(a, s) for s in SCOPES if getattr(a, s)}, a.data)
        result = write(a.out, meta, rows)
    except Refused as exc:
        print(json.dumps({"status": "refused", "error": str(exc)}), file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001  (the exit code is the contract)
        print(json.dumps({"status": "error", "error": f"{type(exc).__name__}: {exc}"}), file=sys.stderr)
        return 1
    print(json.dumps({"status": "ok", **result, "coverage": meta["coverage"], "guards": meta["guards"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
