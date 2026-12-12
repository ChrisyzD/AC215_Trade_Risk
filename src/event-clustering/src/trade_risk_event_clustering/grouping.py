"""Publish validated clustering snapshots as the grouping the app reads, atomically, with rollback.

    event-clustering publish  --grouping-dir DIR --as-of D --scope policy [--scope disruption] ...
    event-clustering rollback --grouping-dir DIR [--revision REV]

The clustering job writes immutable runs and moves its own CURRENT.json (production_cli). A consumer must not follow that
pointer: a sparse or failed window could be serving. This module is the gate between the two. It validates the selected
run of each scope, writes a compact membership file per scope, and only then moves <grouping>/CURRENT.json, the one file a
reader needs to stat.

    <grouping>/CURRENT.json                       pointer, replaced atomically; names the revision and its hashes
    <grouping>/revisions/<rev>/manifest.json      everything known about the revision (gates, coverage, provenance)
    <grouping>/revisions/<rev>/mentions.<scope>.jsonl   one JSON object per mention

A revision may also carry exports built elsewhere (for example the story-to-event membership export of the API side),
copied into the folder and hashed by the same manifest: manifest["exports"][name] = {path, sha256, bytes, rows}.

A revision is immutable and self-contained (a scope that could not be refreshed is copied from the revision before it and
marked carried_forward), so a rollback is a pointer move. Cluster ids are member hashes: snapshot-local, not stable
across revisions. A story is a membership row's story_id (the GKGRECORDID the live feed uses as story id).
"""

import hashlib
import json
import os
import secrets
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from trade_risk_event_clustering import io, snapshot

POINTER = "event-grouping-pointer-v1"
REVISION = "event-grouping-revision-v1"
MENTION_COLUMNS = ("mention_id", "cluster_id", "article_id", "story_id", "day", "event_type", "crawl_time",
              "mention_index", "is_primary", "salience_score")
OVERSIZED_SHARE = 0.25          # a cluster holding this share of the covered stories is flagged (not refused)
OVERSIZED_MENTIONS = 100        # or this many mentions
INVALID_TOLERANCE = 0.02        # a closed day whose only unanswered articles are invalid_output (the model answered, and
                                # kept answering, outside the schema: a retry gives the same) may publish when they are
                                # at most this share of its eligible articles; api_error / budget_stopped never may


class Refused(ValueError):
    """A gate failed: nothing was published and CURRENT is as it was."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _write_json(path: Path, obj) -> None:
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(3)}.tmp")
    tmp.write_text(json.dumps(obj, indent=1, sort_keys=True, default=str) + "\n")
    os.replace(tmp, path)


def pointer(grouping: Path) -> dict | None:
    """The current pointer, or None when nothing was published (or it cannot be read)."""
    try:
        return json.loads((Path(grouping) / "CURRENT.json").read_text())
    except (OSError, ValueError):
        return None


def _batches_between(older: str | None, newer: str | None) -> int | None:
    """How many 15-minute batches newer is ahead of older (batch names are UTC timestamps), or None if unknown."""
    try:
        a, b = (datetime.strptime(x, "%Y%m%d%H%M%S") for x in (older, newer))
    except (TypeError, ValueError):
        return None
    return max(0, round((b - a).total_seconds() / 900))


def _days(as_of: str, n: int) -> list[str]:
    last = datetime.strptime(as_of, "%Y%m%d")
    return [(last - timedelta(days=i)).strftime("%Y%m%d") for i in range(n - 1, -1, -1)]


def _unified(data: Path, day: str, ids: set[str]) -> pd.DataFrame | None:
    """is_primary and salience_score of the day's mentions, from its unified event_mentions run (None if unreadable)."""
    home = Path(data) / "events/l3_event" / day / "event_mentions"
    try:
        cur = json.loads((home / "CURRENT.json").read_text())
        U = pd.read_parquet(home / "runs" / cur["run_id"] / "event_mentions.parquet",
                            columns=["mention_id", "is_primary", "salience_score"])
        return U[U.mention_id.isin(ids)]
    except (OSError, ValueError, KeyError):
        return None


def _served(data: Path, day: str, scope: str) -> set[str] | None:
    """The stories the live feed served for the day in this scope (category), or None without the day's file."""
    f = Path(data) / "live/stories" / f"{day}.jsonl"
    if not f.exists():
        return None
    out = set()
    for line in f.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if r.get("category") == scope:
                out.add(r["id"])
    return out


def _invalid_only(info: dict) -> bool:
    """A partial day whose unanswered articles are all invalid_output and few (INVALID_TOLERANCE of the eligible ones)."""
    open_ = {k: int(v) for k, v in (info.get("article_status") or {}).items() if k not in ("ok", "no_events") and v}
    n = int(info.get("eligible_articles") or 0)
    return bool(open_) and set(open_) == {"invalid_output"} and open_["invalid_output"] <= max(1, int(INVALID_TOLERANCE * n))


def _scope(data: Path, out: Path, scope: str, method: str, as_of: str, *, pipeline_start: str | None,
           partial_days: set[str], allow_empty: bool) -> tuple[pd.DataFrame, dict]:
    """Gate and describe one scope's selected clustering run. Returns its membership frame and manifest block."""
    root = Path(out) / scope / method
    try:
        run, m = io.current(root)
    except (OSError, ValueError, KeyError, SystemExit) as e:
        raise Refused(f"{scope}: no valid selected clustering run in {root}: {e}") from e
    try:
        snapshot.validate(run, m)
    except ValueError as e:
        raise Refused(f"{scope}: snapshot does not validate: {e}") from e
    w = m["window"]
    if w["end"] != as_of:
        raise Refused(f"{scope}: the selected run ends {w['end']}, not {as_of}: the clustering step did not produce it")
    if m["assignment_coverage"] != 1.0:
        raise Refused(f"{scope}: assignment coverage {m['assignment_coverage']}, not 1.0")
    if m["n_mentions"] == 0 and not allow_empty:
        raise Refused(f"{scope}: the window has no mentions (pass allow_empty if a quiet window is expected)")
    missing = [i["day"] for i in m["inputs"] if i["status"] == "missing"]
    late = [d for d in missing if pipeline_start is None or d >= pipeline_start]
    if late:
        raise Refused(f"{scope}: days with no extraction run after the pipeline started"
                      f"{'' if pipeline_start else ' (no pipeline start given)'}: {late}")
    partial = [i["day"] for i in m["inputs"] if i["status"] == "partial"]
    terminal = [i["day"] for i in m["inputs"] if i["status"] == "partial" and _invalid_only(i)]
    stale = [d for d in partial if d not in partial_days and d not in terminal]
    if stale:
        raise Refused(f"{scope}: partial extraction on days that should be final: {stale}")

    A = pd.read_parquet(run / "assignments.parquet")
    flags = []
    parts = []
    for day, g in A.groupby("day"):
        U = _unified(data, day, set(g.mention_id))
        g = g.merge(U, on="mention_id", how="left") if U is not None else g.assign(is_primary=None, salience_score=None)
        parts.append(g)
    A = pd.concat(parts) if parts else A.assign(is_primary=None, salience_score=None)
    A = A.sort_values(["crawl_time", "article_id", "mention_index", "mention_id"], kind="stable")
    F = A[list(MENTION_COLUMNS)].copy()
    F["crawl_time"] = F["crawl_time"].astype(str)
    F["is_primary"] = F["is_primary"].map(lambda v: None if pd.isna(v) else bool(v))
    F["salience_score"] = F["salience_score"].map(lambda v: None if pd.isna(v) else int(v))

    # coverage: the stories the feed served in this scope, and how many the clusters hold
    served, have = set(), {}
    for day in w["days"]:
        s = _served(data, day, scope)
        if s is not None:
            served |= s
            have[day] = len(s)
    in_clusters = set(A.story_id.dropna())
    coverage = None
    if have:
        covered = served & in_clusters
        coverage = {"served": len(served), "covered": len(covered), "uncovered": len(served - covered),
                    "days_with_stories": sorted(have)}
    per = A.groupby("cluster_id").agg(n_mentions=("mention_id", "size"), n_stories=("story_id", "nunique"))
    denom = (coverage["covered"] if coverage else int(per.n_stories.sum())) or 1
    big = per[(per.n_stories / denom >= OVERSIZED_SHARE) | (per.n_mentions >= OVERSIZED_MENTIONS)]
    oversized = [{"cluster_id": cid, "n_mentions": int(r.n_mentions), "n_stories": int(r.n_stories),
                  "share_of_covered_stories": round(float(r.n_stories) / denom, 4)} for cid, r in
                 big.sort_values("n_mentions", ascending=False).iterrows()]
    if oversized:
        flags.append("oversized_cluster")
    if partial:
        flags.append("partial_days")
    if set(terminal) & set(partial):
        flags.append("invalid_output_tolerated")
    status: dict = {}
    for i in m["inputs"]:
        for k, v in (i.get("article_status") or {}).items():
            status[k] = status.get(k, 0) + int(v)
    block = {
        "event_type": scope, "method": method, "rows": len(F), "clusters": int(m["clusters"]),
        "singleton_clusters": int(m["singleton_clusters"]), "articles": int(m["articles"]),
        "stories": int(A.story_id.nunique()), "clustering_run": m["run_id"],
        "clustering_manifest_sha256": io.sha256(run / "manifest.json"), "model_version": m.get("model_version"),
        "config_sha256": m.get("config_sha256"), "checkpoint": m.get("checkpoint"),
        "algorithm": m.get("algorithm"), "algorithm_config": m.get("algorithm_config"),
        "window": {"start": w["start"], "end": w["end"], "days": w["days"]},
        "accept_partial": bool(m.get("accept_partial")), "complete_window": bool(m["complete_window"]),
        "missing_days": missing, "partial_days": partial, "invalid_output_days": sorted(set(terminal) & set(partial)),
        "article_status": status,
        "eligible_articles": int(m["eligible_articles"]), "models": m["loading"]["models"],
        "prompt_versions": m["loading"]["prompt_versions"],
        "largest_cluster": {"mentions": int(per.n_mentions.max()) if len(per) else 0,
                            "stories": int(per.n_stories.max()) if len(per) else 0},
        "oversized": oversized, "coverage": coverage, "flags": flags, "carried_forward": False,
    }
    return F, block


def _write_membership(path: Path, F: pd.DataFrame) -> None:
    with path.open("w", encoding="utf-8") as fh:
        for r in F.to_dict("records"):
            fh.write(json.dumps({k: (None if (isinstance(v, float) and pd.isna(v)) else v) for k, v in r.items()},
                                ensure_ascii=False, separators=(",", ":")) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def _pointer(rev: str, man: dict, man_sha: str) -> dict:
    return {"schema": POINTER, "revision": rev, "manifest": f"revisions/{rev}/manifest.json",
            "manifest_sha256": man_sha, "published_at": man["published_at"], "as_of_day": man["as_of_day"],
            "covers_through_batch": man["covers_through_batch"], "l3_runs": man["l3_runs"],
            "exports": {n: {"file": f"revisions/{rev}/{e['path']}", "sha256": e["sha256"]}
                        for n, e in man.get("exports", {}).items()},
            "scopes": {s: {"file": f"revisions/{rev}/{b['file']}", "sha256": b["sha256"], "rows": b["rows"],
                           "clusters": b["clusters"], "carried_forward": b["carried_forward"],
                           "flags": b["flags"], "window": b["window"], "complete_window": b["complete_window"],
                           "clustering_run": b["clustering_run"], "as_of_day": b["source"]["as_of_day"],
                           "covers_through_batch": b["source"]["covers_through_batch"],
                           "built_revision": b["source"]["built_revision"], "stale_batches": b.get("stale_batches")}
                       for s, b in man["scopes"].items()}}


def verify(grouping: Path, rev: str) -> dict:
    """The revision's manifest, with its manifest and membership hashes checked. Raises Refused."""
    d = Path(grouping) / "revisions" / rev
    try:
        man = json.loads((d / "manifest.json").read_text())
        for s, b in man["scopes"].items():
            if _sha(d / b["file"]) != b["sha256"]:
                raise Refused(f"revision {rev}: {b['file']} does not match its manifest")
        for n, e in man.get("exports", {}).items():
            if _sha(d / e["path"]) != e["sha256"]:
                raise Refused(f"revision {rev}: export {n} does not match its manifest")
    except (OSError, ValueError, KeyError) as e:
        raise Refused(f"revision {rev} is unreadable: {e}") from e
    return man


def publish(data: Path, grouping: Path, out: Path, *, as_of: str, scopes: list[str], carry: list[str] = (),
            method: str = "bge-pretrained", covers_through_batch: str | None = None, l3_runs: dict | None = None,
            pipeline_start: str | None = None, partial_days: set[str] | None = None, allow_empty: bool = False,
            allow_regression: bool = False, keep: int = 8, exports: dict | None = None) -> dict:
    """Validate the selected clustering run of every scope, write the revision, then move CURRENT.json. Returns the
    pointer. `exports` maps a name to a file (or {"path": file, "rows": n}) to include in the revision. A scope in `carry` is copied from the current revision (it could not be refreshed this time). Any failed
    gate raises Refused with nothing written under a name a reader follows."""
    data, grouping, out = Path(data), Path(grouping), Path(out)
    if not scopes and not carry:
        raise Refused("no scope to publish")
    if set(scopes) & set(carry):
        raise Refused("a scope is either refreshed or carried forward")
    cur = pointer(grouping)
    cur_man = None
    if cur is not None:
        try:
            cur_man = verify(grouping, cur["revision"])
        except Refused:
            cur_man = None              # a damaged pointer does not block a good new revision
    if not allow_regression and cur is not None:
        if as_of < cur["as_of_day"] or (as_of == cur["as_of_day"] and covers_through_batch is not None
                                        and cur.get("covers_through_batch") is not None
                                        and covers_through_batch < cur["covers_through_batch"]):
            raise Refused(f"older than the published revision: as_of {as_of}/{covers_through_batch} against "
                          f"{cur['as_of_day']}/{cur.get('covers_through_batch')}")
    partial_ok = set(partial_days) if partial_days is not None else set(_days(as_of, 2))
    frames, blocks = {}, {}
    for s in scopes:
        frames[s], blocks[s] = _scope(data, out, s, method, as_of, pipeline_start=pipeline_start,
                                      partial_days=partial_ok, allow_empty=allow_empty)
    for s in carry:
        if cur_man is None or s not in cur_man["scopes"]:
            raise Refused(f"{s}: nothing to carry forward")

    rev = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}-{secrets.token_hex(3)}"
    tmp = grouping / "revisions" / f".{rev}.partial"
    tmp.mkdir(parents=True)
    try:
        published_at = _now()
        for s, F in frames.items():
            name = f"mentions.{s}.jsonl"
            _write_membership(tmp / name, F)
            blocks[s] |= {"file": name, "sha256": _sha(tmp / name), "stale_batches": 0,
                          "source": {"as_of_day": as_of, "covers_through_batch": covers_through_batch,
                                     "l3_runs": dict(l3_runs or {}), "built_revision": rev, "built_at": published_at}}
        for s in carry:
            b = dict(cur_man["scopes"][s])
            shutil.copyfile(Path(grouping) / "revisions" / cur_man["revision"] / b["file"], tmp / b["file"])
            # where this scope's data really comes from: the revision it was built in, not this one. A consumer joins it
            # to story inputs of source.covers_through_batch, not of this revision's covers_through_batch.
            src = b.get("source") or {"as_of_day": cur_man["as_of_day"], "built_revision": cur_man["revision"],
                                      "covers_through_batch": cur_man["covers_through_batch"],
                                      "l3_runs": cur_man["l3_runs"], "built_at": cur_man["published_at"]}
            blocks[s] = b | {"carried_forward": True, "carried_from": cur_man["revision"], "source": src,
                             "carried_since": b.get("carried_since") or cur_man["revision"],
                             "stale_batches": _batches_between(src["covers_through_batch"], covers_through_batch),
                             "flags": sorted(set(b.get("flags", [])) | {"carried_forward"})}
        recorded = {}
        for name, e in (exports or {}).items():
            src, rows = (Path(e["path"]), e.get("rows")) if isinstance(e, dict) else (Path(e), None)
            if not src.is_file():
                raise Refused(f"export {name}: {src} is not a file")
            shutil.copyfile(src, tmp / src.name)
            recorded[name] = {"path": src.name, "sha256": _sha(tmp / src.name), "bytes": (tmp / src.name).stat().st_size,
                              "rows": rows}
        l3 = dict(l3_runs or {})
        man = {"schema": REVISION, "revision": rev, "published_at": published_at, "as_of_day": as_of,
               "covers_through_batch": covers_through_batch, "l3_runs": l3, "scopes": blocks,
               "gates": {"pipeline_start": pipeline_start, "partial_days_allowed": sorted(partial_ok),
                         "allow_empty": allow_empty, "allow_regression": allow_regression},
               "previous_revision": cur["revision"] if cur else None, "exports": recorded,
               "source_sha256": io.source_sha256()}
        _write_json(tmp / "manifest.json", man)
        # read back what a reader will read, before anything names it
        for s, b in blocks.items():
            if _sha(tmp / b["file"]) != b["sha256"]:
                raise Refused(f"{b['file']} changed while writing")
            if sum(1 for _ in (tmp / b["file"]).open(encoding="utf-8")) != b["rows"]:
                raise Refused(f"{b['file']}: row count differs from its manifest")
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    final = grouping / "revisions" / rev
    os.replace(tmp, final)
    ptr = _pointer(rev, man, _sha(final / "manifest.json"))
    _write_json(grouping / "CURRENT.json", ptr)           # last: a reader sees the old revision or the new one
    prune(grouping, keep)
    return ptr


def rollback(grouping: Path, revision: str | None = None) -> dict:
    """Point CURRENT.json at an earlier revision (the one before the current, by default) after verifying it."""
    grouping = Path(grouping)
    cur = pointer(grouping)
    if cur is None:
        raise Refused("nothing is published")
    if revision is None:
        revision = verify(grouping, cur["revision"])["previous_revision"] if _readable(grouping, cur) else None
        if revision is None:
            revision = _previous(grouping, cur["revision"])
        if revision is None:
            raise Refused("there is no earlier revision to return to")
    man = verify(grouping, revision)
    ptr = _pointer(revision, man, _sha(grouping / "revisions" / revision / "manifest.json"))
    ptr |= {"rolled_back_from": cur["revision"], "rolled_back_at": _now()}
    _write_json(grouping / "CURRENT.json", ptr)
    return ptr


def _readable(grouping: Path, cur: dict) -> bool:
    try:
        verify(grouping, cur["revision"])
        return True
    except Refused:
        return False


def revisions(grouping: Path) -> list[str]:
    d = Path(grouping) / "revisions"
    return sorted(p.name for p in d.iterdir() if p.is_dir() and not p.name.startswith(".")) if d.is_dir() else []


def _previous(grouping: Path, rev: str) -> str | None:
    older = [r for r in revisions(grouping) if r < rev]
    return older[-1] if older else None


def prune(grouping: Path, keep: int = 8) -> list[str]:
    """Delete all but the newest `keep` revisions, never the one CURRENT names or its previous revision. Partial
    folders left by a crash are removed too."""
    grouping = Path(grouping)
    cur = pointer(grouping)
    protect = set()
    if cur:
        protect.add(cur["revision"])
        prev = _previous(grouping, cur["revision"])
        if prev:
            protect.add(prev)
    revs = revisions(grouping)
    gone = [r for r in revs[:-keep] if r not in protect] if keep > 0 else []
    for r in gone:
        shutil.rmtree(grouping / "revisions" / r, ignore_errors=True)
    for p in (grouping / "revisions").glob(".*.partial"):
        shutil.rmtree(p, ignore_errors=True)
    return gone
