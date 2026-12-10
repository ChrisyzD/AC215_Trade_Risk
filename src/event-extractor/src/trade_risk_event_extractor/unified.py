"""The extractor's output: event mentions of both types in one table (schema.EVENT_MENTIONS), for event clustering.

    from_run(run_dir)          one extraction run's mentions (either scope) as EVENT_MENTIONS rows
    unify(run_dirs)            several runs' rows, checked: unique ids, every content_sha256 recomputed from the fields
    publish(run_dirs, out)     unify() as an immutable run (event_mentions.parquet + manifest naming every source run)
    check_frozen(...)          the frozen policy mentions (event_identity's mention table) and the reference
                               annotations against the unified rows of the runs they came from

Nothing is re-extracted or renamed: a policy row is its extract-v2 run's row with event_mention_id as mention_id, the
same content_sha256 and null disruption fields. The event type comes from the run (its settings.scope; runs written
before scopes existed are policy runs, prompt extract-v2).
"""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from trade_risk_event_extractor import config, disruption, extraction, runs, schema

TYPE_OF_PROMPT = {extraction.PROMPT_VERSION: extraction.EVENT_TYPE, disruption.PROMPT_VERSION: disruption.EVENT_TYPE}
BODY = {extraction.EVENT_TYPE: [f for f in extraction.LLMEventMention.model_fields if f != "supporting_chunks"],
        disruption.EVENT_TYPE: [f for f in disruption.LLMDisruptionMention.model_fields if f != "supporting_chunks"]}
DISRUPTION_COLUMNS = ["disruption_type", "disruption_status", "place", "countries", "chokepoint"]
FROZEN_FIELDS = {"article_id": "article_id", "mention_index": "mention_index", "description": "description",
                 "modality": "modality", "is_primary": "is_primary", "salience_score": "salience_score",
                 "evidence_confidence": "evidence_confidence", "event_date": "event_date",
                 "effective_date": "effective_date", "chunk_ids": "supporting_chunk_ids", "title": "title",
                 "source_name": "source_name", "crawl_time": "crawl_time"}
DOCKER_DATA = ("/", "data")      # runs made in the containers record PROCESSOR_DATA_DIR as /data


def _plain(v):
    """A parquet value as the JSON value the extractor hashed (numpy scalars and arrays to Python)."""
    if isinstance(v, np.ndarray):
        return [_plain(x) for x in v.tolist()]
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, np.generic):
        return v.item()
    if v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NA:
        return None
    return v


def content_sha(row: dict, event_type: str) -> str:
    """extraction.mentions' content_sha256, recomputed from a stored row: the answered fields but the chunk labels,
    plus the chunk ids."""
    body = {f: _plain(row[f]) for f in BODY[event_type]}
    return hashlib.sha256(json.dumps(body | {"chunks": _plain(row["supporting_chunk_ids"])},
                                     sort_keys=True).encode()).hexdigest()


def run_type(m: dict) -> str:
    s = m["settings"]
    t = s.get("scope") or TYPE_OF_PROMPT.get(s.get("prompt_version"))
    if t not in BODY:
        raise SystemExit(f"run {m['run_id']}: unknown event type (scope {s.get('scope')}, prompt {s.get('prompt_version')})")
    if TYPE_OF_PROMPT.get(s.get("prompt_version")) != t:
        raise SystemExit(f"run {m['run_id']}: scope {t} with prompt {s.get('prompt_version')}")
    return t


def dataset_run(m: dict) -> Path:
    """The dataset run an extraction run was made from, by the link in its manifest (a path recorded inside a
    container, /data/..., is read under config.DATA_DIR), checked against the recorded manifest hash."""
    link = m["dataset_run"]
    p = Path(link["dir"])
    if not p.exists() and p.parts[:2] == DOCKER_DATA:
        p = config.DATA_DIR.joinpath(*p.parts[2:])
    d = runs.run_dir(p, link["run_id"])
    if not (d / runs.MANIFEST).exists() or runs.sha256(d / runs.MANIFEST) != link["manifest_sha256"]:
        raise SystemExit(f"extraction run {m['run_id']}: its dataset run {d} is missing or changed")
    return d


def from_run(run_dir: Path) -> pd.DataFrame:
    """One extraction run's mentions as EVENT_MENTIONS rows (its outputs checked against its manifest first), with
    their articles' title, source and first-seen time from the run's dataset run."""
    run_dir = Path(run_dir)
    m = json.loads((run_dir / runs.MANIFEST).read_text())
    runs.check(run_dir, m)
    t = run_type(m)
    M = pd.read_parquet(run_dir / "event_mentions.parquet")
    A = pd.read_parquet(dataset_run(m) / "articles.parquet", columns=["article_id", "title", "source_name",
                                                                      "crawl_time"])
    A["crawl_time"] = pd.to_datetime(A["crawl_time"], utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    M = M.merge(A, on="article_id", how="left", validate="m:1")
    if M["crawl_time"].isna().any():
        raise SystemExit(f"run {m['run_id']}: mentions of articles not in its dataset run")
    U = M.rename(columns={"event_mention_id": "mention_id"})
    U.insert(2, "event_type", t)
    for c in DISRUPTION_COLUMNS:
        if c not in U:
            U[c] = None
    U["extraction_run"] = m["run_id"]
    return U[schema.EVENT_MENTIONS.names].reset_index(drop=True)


def unify(run_dirs: list[Path]) -> pd.DataFrame:
    """Every run's rows, refused on a repeated mention id or a content_sha256 that does not match the fields."""
    U = pd.concat([from_run(d) for d in run_dirs], ignore_index=True) if run_dirs else \
        pd.DataFrame(columns=schema.EVENT_MENTIONS.names)
    dup = U["mention_id"][U["mention_id"].duplicated()].tolist()
    if dup:
        raise SystemExit(f"{len(dup)} mention ids in more than one row: {dup[:5]}")
    bad = [r["mention_id"] for r in U.to_dict("records") if content_sha(r, r["event_type"]) != r["content_sha256"]]
    if bad:
        raise SystemExit(f"{len(bad)} mentions whose content_sha256 does not match their fields: {bad[:5]}")
    return U.sort_values(["article_id", "event_type", "mention_index"], kind="stable").reset_index(drop=True)


def restrict_policy(U: pd.DataFrame, frozen_run: Path) -> tuple[pd.DataFrame, dict]:
    """Policy rows limited to the frozen mention table's ids (event_identity's mentions run; its source runs hold more
    mentions than were frozen); every frozen id must be there. Other types untouched."""
    frozen_run = Path(frozen_run)
    m = json.loads((frozen_run / runs.MANIFEST).read_text())
    runs.check(frozen_run, m)
    ids = set(pd.read_parquet(frozen_run / "mentions.parquet", columns=["mention_id"])["mention_id"])
    pol = U["event_type"] == extraction.EVENT_TYPE
    missing = ids - set(U.loc[pol, "mention_id"])
    if missing:
        raise SystemExit(f"{len(missing)} frozen policy mentions not in the policy runs: {sorted(missing)[:5]}")
    out = U[~pol | U["mention_id"].isin(ids)].reset_index(drop=True)
    return out, {"dir": str(frozen_run.parents[1]), "run_id": m["run_id"],
                 "manifest_sha256": runs.sha256(frozen_run / runs.MANIFEST), "mentions": len(ids),
                 "policy_rows_dropped": int(pol.sum() - len(ids))}


def publish(run_dirs: list[Path], out_dir: Path, policy_frozen: Path | None = None) -> dict:
    """unify(run_dirs) as a new run under out_dir, selected in CURRENT.json (or the selected run kept when it was made
    from the same source runs). With policy_frozen, policy rows are the frozen mention table's (restrict_policy)."""
    srcs = []
    for d in run_dirs:
        m = json.loads((Path(d) / runs.MANIFEST).read_text())
        srcs.append({"dir": str(Path(d).parents[1]), "run_id": m["run_id"], "event_type": run_type(m),
                     "manifest_sha256": runs.sha256(Path(d) / runs.MANIFEST)})
    frozen_pin = None
    if policy_frozen is not None:
        fm = json.loads((Path(policy_frozen) / runs.MANIFEST).read_text())
        frozen_pin = {"run_id": fm["run_id"], "manifest_sha256": runs.sha256(Path(policy_frozen) / runs.MANIFEST)}
    fp = runs.fingerprint({"sources": srcs, "schema": str(schema.EVENT_MENTIONS)}
                          | ({"policy_frozen": frozen_pin} if frozen_pin else {}))
    cur = runs.current(Path(out_dir))
    if cur and cur[1].get("input_fingerprint") == fp and runs.valid(*cur):
        return cur[1] | {"kept": True}
    U = unify(run_dirs)
    frozen = None
    if policy_frozen is not None:
        U, frozen = restrict_policy(U, policy_frozen)
    run_id = runs.new_run_id()
    tmp = runs.begin(Path(out_dir), run_id)
    try:
        pq.write_table(schema.table(U, schema.EVENT_MENTIONS), tmp / "event_mentions.parquet", compression="zstd")
        by_model = {f"{t} / {m}": int(n) for (t, m), n in U.groupby(["event_type", "model"]).size().items()}
        mixed = sorted(t for t, g in U.groupby("event_type") if g["model"].nunique() > 1)
        manifest = {"dataset": "event_mentions", "run_id": run_id, "created_at": runs.now(),
                    "code_version": config.CODE_VERSION, "sources": srcs, "input_fingerprint": fp,
                    **({"policy_frozen": frozen} if frozen else {}),
                    "counts": {"mentions": len(U), "articles": int(U["article_id"].nunique()),
                               "by_type": {k: int(v) for k, v in U["event_type"].value_counts().items()},
                               "by_type_and_model": by_model},
                    **({"limitations": {"mixed_model_extraction": {
                        "event_types": mixed,
                        "note": "these mentions were extracted by more than one model (same prompt, schema and "
                                "validation; a fallback model answered the articles the primary could not). Each row's "
                                "model column says which; the source runs' response_models give articles, statuses, "
                                "no-event rate, mentions and cost per model. Mention granularity differs by model, "
                                "so stratify or audit by model before comparing counts."}}} if mixed else {}),
                    "outputs": {"event_mentions.parquet": {"rows": len(U),
                                                           "sha256": runs.sha256(tmp / "event_mentions.parquet")}}}
        runs.publish(Path(out_dir), tmp, manifest)
    except BaseException:
        runs.discard(tmp)
        raise
    return manifest | {"kept": False}


# ---------------------------------------------------------------- frozen policy mentions


def find_run(events_dir: Path, run_id: str) -> Path:
    """An extraction run's folder under events_dir by its id (caches skipped)."""
    hits = [p.parent for p in Path(events_dir).glob(f"**/runs/{run_id}/{runs.MANIFEST}") if "cache" not in p.parts]
    if len(hits) != 1:
        raise SystemExit(f"run {run_id}: {len(hits)} folders under {events_dir}")
    return hits[0]


def _ids_in(path: Path) -> set[str]:
    cols = [c for c in pq.read_schema(path).names if c in ("mention_id", "mention_a", "mention_b")]
    if not cols:
        return set()
    T = pd.read_parquet(path, columns=cols)
    return set().union(*(set(T[c].dropna()) for c in cols))


def _is_policy_id(mention_id: str) -> bool:
    _, _, tail = mention_id.rpartition(":")
    return tail[:1] == extraction.ID_PREFIX and tail[1:].isdigit()


def check_frozen(mentions_run: Path, events_dir: Path, reference_dir: Path | None = None) -> dict:
    """The frozen mention table (event_identity mentions run) against the unified rows of the extraction runs its
    manifest names: the same ids, the same fields, content_sha256 recomputed equal to the stored one, and every
    policy mention id (<article_id>:m<NN>) in a reference annotation file under reference_dir (assignments, pairs,
    constraints) among them. The frozen table is policy only, so ids of another scope in a mixed reference (such as
    the Policy + Disruption v3 exports) are counted as other_scope_ids and left to that scope's frozen table.
    Read only."""
    mentions_run = Path(mentions_run)
    mm = json.loads((mentions_run / runs.MANIFEST).read_text())
    runs.check(mentions_run, mm)
    F = pd.read_parquet(mentions_run / "mentions.parquet")
    srcs = {name: find_run(events_dir, pin["run_id"]) for name, pin in mm["extractions"].items()}
    pins_ok = {name: runs.sha256(d / runs.MANIFEST) == mm["extractions"][name]["manifest_sha256"]
               for name, d in srcs.items()}
    U = unify(list(srcs.values()))              # raises on a repeated id or a content hash that does not match
    prompts = {name: json.loads((d / runs.MANIFEST).read_text())["settings"] for name, d in srcs.items()}
    Uf = U[U["mention_id"].isin(set(F["mention_id"]))].set_index("mention_id")
    missing = sorted(set(F["mention_id"]) - set(U["mention_id"]))
    diffs = {}
    Fi = F.set_index("mention_id")
    for fcol, ucol in FROZEN_FIELDS.items():
        n = 0
        for mid in Uf.index:
            a, b = _plain(Fi.at[mid, fcol]), _plain(Uf.at[mid, ucol])
            n += a != b
        diffs[fcol] = n
    ref = {}
    if reference_dir is not None:
        for p in sorted(Path(reference_dir).glob("**/*.parquet")):
            if p.name in ("assignments.parquet", "pairs.parquet", "constraints.parquet"):
                ids = _ids_in(p)
                other = {i for i in ids if not _is_policy_id(i)}
                ids -= other
                ref[str(p.relative_to(reference_dir))] = {"mention_ids": len(ids), "other_scope_ids": len(other),
                                                          "not_in_frozen": len(ids - set(F["mention_id"])),
                                                          "not_in_unified": len(ids - set(U["mention_id"]))}
    ok = (not missing and not any(diffs.values()) and all(pins_ok.values())
          and all(v["not_in_unified"] == 0 for v in ref.values()))
    return {"ok": ok, "mentions_run": mm["run_id"], "frozen_mentions": len(F), "unified_rows_of_source_runs": len(U),
            "matched": int(len(Uf)), "missing_from_unified": missing[:10], "n_missing": len(missing),
            "field_differences": diffs, "source_manifests_match_pins": pins_ok,
            "content_sha256_recomputed_equal": True,
            "prompt_sha256": sorted({s["prompt_sha256"] for s in prompts.values()}),
            "schema_sha256": sorted({s["schema_sha256"] for s in prompts.values()}),
            "reference_files": ref}
