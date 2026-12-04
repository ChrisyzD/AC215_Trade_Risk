"""Event dataset versions: immutable run folders copied to Cloud Storage, versioned in W&B as dataset artifacts that
reference the gs:// objects (no file content, no article text, goes to W&B).

    python -m trade_risk_processor.event_versions plan [NAME ...]             what would go where; no network
    python -m trade_risk_processor.event_versions push NAME --execute         upload (create only), then log the artifact

A release is one version of one artifact (RELEASES): a list of local run folders (runs/<run_id>/, checked against their
manifests) or single files, under the events folder. Each file goes to
    gs://trade-risk-ml/event-clustering/datasets/<artifact>/<path under the events folder>
which is immutable because every run path holds its run id (a single file gets a sha256-<12 hex> folder). Uploads use
layer2_eval.gcs.upload (never replaces an object); an object already there with the same md5 is kept, a different one is
an error. The release record (every file's size, sha256 and md5, the runs' manifest facts, lineage pins, cost, QC) is
written last to <artifact>/releases/<alias>.json, create only. The W&B artifact (type dataset, alias = the release
alias) holds one gs:// reference per file and that record as metadata; its run declares the upstream artifacts it uses.
Existing data is only read: no run, CURRENT.json, split or annotation is changed.
"""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from trade_risk_processor import config as proc
from trade_risk_processor import runs
from trade_risk_processor.layer2_eval import gcs

ROOT = os.environ.get("EVENT_DATASETS_GCS", "gs://trade-risk-ml/event-clustering/datasets")
ENTITY = os.environ.get("WANDB_ENTITY", "woohorin-harvard-university")
PROJECT = os.environ.get("WANDB_PROJECT", "trade-risk-event-clustering")
GCS_USD_PER_GB_MONTH = 0.020          # Standard storage, us-central1 (the bucket's region), list price
TEXT_COLUMNS = ("text", "full_text", "evidence_text", "passage", "chunk_text")


def events_dir() -> Path:
    return Path(proc.DATA_DIR) / "events"


def _current(rel: str) -> str:
    """runs/<run_id> of the run selected in <rel>/CURRENT.json, relative to the events folder."""
    cur = runs.current(events_dir() / rel)
    if cur is None:
        raise SystemExit(f"no run selected in {rel}")
    return str(cur[0].relative_to(events_dir()))


def _find(run_id: str) -> str:
    hits = [p.parent for p in events_dir().glob(f"**/runs/{run_id}/manifest.json") if "cache" not in p.parts]
    if len(hits) != 1:
        raise SystemExit(f"run {run_id}: {len(hits)} folders under {events_dir()}")
    return str(hits[0].relative_to(events_dir()))


def _manifest(rel: str) -> dict:
    return json.loads((events_dir() / rel / runs.MANIFEST).read_text())


def _inputs_of(extraction_runs: list[str]) -> list[str]:
    """The dataset and full-text runs the extraction runs were made from, and the input runs those were built from."""
    out = []
    for e in extraction_runs:
        m = _manifest(e)
        for link in ("dataset_run", "text_run"):
            d = _find(m[link]["run_id"])
            out.append(d)
            pi = _manifest(d).get("policy_input_run")
            if pi:
                out.append(_find(pi["run_id"]))
    return list(dict.fromkeys(out))


DAYS = ("20261012", "20261026", "20261109", "20261116")


def releases() -> dict:
    """artifact -> alias -> {paths, upstream, text, note}, from the local selected runs (only what exists now)."""
    out: dict = {}

    def add(artifact, alias, paths, upstream=(), note="", role=""):
        out.setdefault(artifact, {})[alias] = {"paths": paths, "upstream": list(upstream), "note": note, "role": role}

    frozen = _current("identity_v2/mentions")
    pins = _manifest(frozen)["extractions"]
    extractions = [_find(p["run_id"]) for p in pins.values()]
    add("policy-mentions", "frozen-policy-v1", [frozen, *extractions], ["event-input:policy-frozen-v1"],
        "the 1,803 frozen policy mentions (extract-v2) and the four extraction runs they were taken from",
        "frozen-mentions: model input, no labels")
    add("event-input", "policy-frozen-v1", _inputs_of(extractions), [],
        "inputs of the frozen policy mentions: policy-input-v1 runs, dataset and full-text runs",
        "source-input: contains article full text")
    ev = [p for d in DAYS for p in (_current(f"event_input/{d}"), _current(f"l3_event/{d}/dataset"),
                                    _current(f"l3_event/{d}/fulltext"))]
    add("event-input", "event-input-v1", ev, [], "event-input-v1 (policy A/B and disruption D/E) and its dataset and "
                                                 "full-text runs, four days",
        "source-input: contains article full text")
    dis = [f"l3_event/{d}/llm_extraction_disruption" for d in DAYS]
    if all((events_dir() / d / runs.CURRENT).exists() for d in dis):
        ledger = "extraction_campaigns/disruption-v1/spend_ledger.jsonl"
        table = [_current("disruption_mentions")] if (events_dir() / "disruption_mentions" / runs.CURRENT).exists() else []
        add("disruption-mentions", "disruption-v1", table + [_current(d) for d in dis] + [ledger],
            ["event-input:event-input-v1"], "extract-disruption-v1 over every eligible D/E article, and the spend ledger",
            "extracted-mentions: model input, no labels")
    if (events_dir() / "event_mentions" / runs.CURRENT).exists():
        add("unified-event-mentions", "unified-v1", [_current("event_mentions")],
            ["policy-mentions:frozen-policy-v1", "disruption-mentions:disruption-v1"], "policy and disruption mentions",
            "extracted-mentions: model input; not a reference or training set")
    ref = "identity_v2/reference/v2/exports/validation-reference-v2"
    add("event-identity-reference", "validation-reference-v2",
        [_current(f"{ref}/grok/published_validation"), _current(f"{ref}/opus/published_validation")],
        ["policy-mentions:frozen-policy-v1", "event-clustering-splits:identity-v2"],
        "validation reference annotations (two annotators), as published",
        "reference-labels: Validation partition only, silver (LLM annotators)")
    add("event-clustering-splits", "identity-v2", ["identity_v2/PARTITIONS.json"], ["policy-mentions:frozen-policy-v1"],
        "the frozen train/validation/test partition of identity_v2",
        "split: partition assignment, no labels")
    add("event-clustering-training", "train-bge-v1", [_current("identity_v2/reference/v2/exports/train-bge-v1")],
        ["policy-mentions:frozen-policy-v1", "event-clustering-splits:identity-v2"],
        "train-bge-v1: silver pairs of the Train partition",
        "silver-training-dataset: Train partition only")
    return out


# ---------------------------------------------------------------- plan


def sha256(p: Path) -> str:
    return runs.sha256(p)


def _verify(rel: str) -> dict:
    """A run folder's manifest outputs re-hashed (whatever the manifest's shape, each output with a sha256)."""
    m = _manifest(rel)
    bad = [n for n, o in (m.get("outputs") or {}).items()
           if isinstance(o, dict) and "sha256" in o and sha256(events_dir() / rel / n) != o["sha256"]]
    if bad:
        raise SystemExit(f"{rel}: outputs do not match the manifest: {bad}")
    return m


def _pins(m: dict, prefix: str = "") -> dict:
    """Every run the manifest names with a run id (lineage), as {path: run_id}."""
    out = {}
    for k, v in m.items():
        if isinstance(v, dict):
            if "run_id" in v and k != "run_id" and prefix + k != "":
                out[prefix + k] = v["run_id"]
            out |= _pins(v, f"{prefix}{k}.")
    return out


def _facts(m: dict) -> dict:
    """What a run's manifest says about how it was made, where present."""
    s = m.get("settings") or {}
    st = m.get("stats") or {}
    f = {"run_id": m.get("run_id"), "dataset": m.get("dataset") or m.get("dataset_id") or m.get("stage"),
         "version": m.get("version"), "created_at": m.get("created_at"), "code_version": m.get("code_version"),
         "model": (s.get("llm") or {}).get("model"), "prompt_version": s.get("prompt_version"),
         "prompt_sha256": s.get("prompt_sha256"), "schema_sha256": s.get("schema_sha256"),
         "rows": {n: o.get("rows") for n, o in (m.get("outputs") or {}).items() if isinstance(o, dict)},
         "counts": m.get("counts"), "status": st.get("status"), "cost_usd": st.get("cost_usd"),
         "lineage": _pins({k: v for k, v in m.items() if k not in ("outputs",)})}
    return {k: v for k, v in f.items() if v not in (None, {}, [])}


def _text_columns(p: Path) -> list[str]:
    """Columns that may hold article or passage text (for the data-handling review; W&B never gets file content)."""
    if p.suffix != ".parquet":
        return []
    import pyarrow.parquet as pq
    return [c for c in pq.read_schema(p).names if c in TEXT_COLUMNS]


def plan(artifact: str, alias: str) -> dict:
    """Every file of the release with its target, sizes and hashes; the runs' facts. Reads local files only."""
    r = releases()[artifact][alias]
    files, runs_ = [], []
    for rel in r["paths"]:
        p = events_dir() / rel
        if p.is_dir():
            runs_.append(_facts(_verify(rel)) | {"path": rel})
            members = sorted(x for x in p.rglob("*") if x.is_file())
            members.sort(key=lambda x: x.name == runs.MANIFEST)            # the manifest last
            targets = [(x, f"{rel}/{x.relative_to(p)}") for x in members]
        else:
            h = sha256(p)
            targets = [(p, f"{Path(rel).parent}/sha256-{h[:12]}/{p.name}")]
        for x, dest in targets:
            files.append({"path": str(x.relative_to(events_dir())), "uri": gcs.join(ROOT, artifact, dest),
                          "bytes": x.stat().st_size, "sha256": sha256(x), "md5": gcs.md5_b64(x),
                          "text_columns": _text_columns(x)})
    n = sum(f["bytes"] for f in files)
    return {"artifact": artifact, "alias": alias, "type": "dataset", "role": r.get("role", ""), "note": r["note"],
            "upstream": r["upstream"],
            "release_uri": gcs.join(ROOT, artifact, "releases", f"{alias}.json"),
            "files": files, "n_files": len(files), "bytes": n,
            "files_with_text_columns": {f["path"].rsplit("/", 1)[-1]: f["text_columns"] for f in files
                                        if f["text_columns"]},
            "runs": runs_, "storage_usd_per_month": round(n / 1e9 * GCS_USD_PER_GB_MONTH, 6),
            "code_version": proc.CODE_VERSION, "wandb": f"{ENTITY}/{PROJECT}/{artifact}:{alias}"}


# ---------------------------------------------------------------- push


def push(artifact: str, alias: str, execute: bool = False, qc: dict | None = None, wandb_module=None) -> dict:
    """Upload the release (create only; matching objects kept) and log its W&B artifact. Refused without execute."""
    p = plan(artifact, alias)
    if not execute:
        raise SystemExit("push uploads to Cloud Storage and logs to W&B: pass --execute")
    if gcs.exists(p["release_uri"]):
        raise SystemExit(f"{p['release_uri']} exists: a release alias is never reused")
    done = {"uploaded": 0, "kept": 0}
    for f in p["files"]:
        s = gcs.stat(f["uri"])
        if s is None:
            gcs.upload(events_dir() / f["path"], f["uri"])
            done["uploaded"] += 1
        elif s["md5"] == f["md5"] and s["size"] == f["bytes"]:
            done["kept"] += 1
        else:
            raise SystemExit(f"{f['uri']} exists with other content")
    for f in p["files"]:                                    # every object re-read after upload: size and md5 as planned
        s = gcs.stat(f["uri"])
        if s is None or s["md5"] != f["md5"] or s["size"] != f["bytes"]:
            raise SystemExit(f"{f['uri']}: stored object does not match the local file")
    done["verified"] = len(p["files"])
    # Lineage in W&B only to upstream releases already published; the others stay as run pins in the record.
    published = [u for u in p["upstream"] if gcs.exists(gcs.join(ROOT, u.split(":")[0], "releases", f"{u.split(':')[1]}.json"))]
    record = {k: v for k, v in p.items() if k != "wandb"} | {"qc": qc or {}, "objects": done,
                                                              "upstream_unpublished": sorted(set(p["upstream"]) - set(published))}
    tmp = events_dir() / ".event_versions" / f"{artifact}-{alias}.json"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(record, indent=1, sort_keys=True))
    gcs.upload(tmp, p["release_uri"])
    wandb = wandb_module or __import__("wandb")
    run = wandb.init(entity=ENTITY, project=PROJECT, job_type="dataset", name=f"{artifact}-{alias}",
                     config={"artifact": artifact, "alias": alias, "release_uri": p["release_uri"]})
    for u in published:
        run.use_artifact(u)
    a = wandb.Artifact(artifact, type="dataset", description=f"[{p['role']}] {p['note']}" if p["role"] else p["note"],
                       metadata={k: v for k, v in record.items() if k != "files"}
                       | {"release_sha256": hashlib.sha256(tmp.read_bytes()).hexdigest()})
    for f in p["files"]:
        a.add_reference(f["uri"], name=f["uri"].removeprefix(gcs.join(ROOT, artifact) + "/"), checksum=True)
    a.add_reference(p["release_uri"], name=f"releases/{alias}.json", checksum=True)
    run.log_artifact(a, aliases=[alias])
    run.finish()
    return {"release_uri": p["release_uri"], **done, "wandb": f"{ENTITY}/{PROJECT}/{artifact}:{alias}"}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="event_versions")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("plan", help="what each release would upload and log; local files only")
    pl.add_argument("names", nargs="*", help="artifact or artifact:alias (default: every release)")
    pl.add_argument("--files", action="store_true", help="list every file")
    pu = sub.add_parser("push", help="upload one release and log its artifact")
    pu.add_argument("name", help="artifact:alias")
    pu.add_argument("--execute", action="store_true")
    pu.add_argument("--qc", type=Path, help="a JSON file of QC results recorded with the release")
    a = ap.parse_args(argv)
    if a.cmd == "push":
        art, _, alias = a.name.partition(":")
        out = push(art, alias, a.execute, json.loads(a.qc.read_text()) if a.qc else None)
    else:
        R = releases()
        want = a.names or [f"{k}:{al}" for k, v in R.items() for al in v]
        out = []
        for n in want:
            art, _, alias = n.partition(":")
            for al in ([alias] if alias else list(R[art])):
                p = plan(art, al)
                out.append(p if a.files else {k: v for k, v in p.items() if k != "files"})
    json.dump(out, sys.stdout, indent=1, default=str)
    print()


if __name__ == "__main__":
    main()
