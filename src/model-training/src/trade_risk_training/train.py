"""One student run: train on the snapshot's training weeks, predict every pass row of the validation week, write the
model bundle, and (separately) evaluate. The same code runs on a laptop and in a Vertex AI job.

A run is immutable and lives in <out>/<run_id>/ (default gs://trade-risk-ml/runs/<run_id>/):
    run.json             what was trained: kind, parameters, snapshot and its sha256s, code version, environment, times
    bundle/              what serving needs: the model (model.joblib or model.onnx + tokenizer.json) and metadata.json
                         (run id, kind, text version, categories, the threshold that keeps 12% of the validation week)
    predictions.parquet  every validation pass row: week, row_id, score, p_policy, p_disruption, p_none, trade_effect
    metrics_val.json     written by `student evaluate`
"""

import json
import os
import platform
import secrets
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from trade_risk_training import config, metrics, snapshot, storage, text, track

PRED_COLUMNS = ["week", "row_id", "score", *[f"p_{c}" for c in config.CATEGORIES], "trade_effect"]


def new_run_id(kind: str) -> str:
    return f"{kind}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}"


def environment() -> dict:
    env = {"python": sys.version.split()[0], "platform": platform.platform(),
           "vertex_job": os.environ.get("CLOUD_ML_JOB_ID"), "code_version": config.CODE_VERSION}
    try:
        import torch
        env["torch"] = torch.__version__
        env["gpu"] = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
    except ImportError:
        env["torch"] = None
    return env


def make_model(kind: str, params: dict):
    if kind == "tfidf":
        from trade_risk_training.tfidf import TfidfStudent
        return TfidfStudent(**params)
    if kind == "minilm":
        from trade_risk_training.transformer import TransformerStudent
        return TransformerStudent(**params)
    raise SystemExit(f"unknown student kind {kind!r}; one of tfidf, minilm")


def train(kind: str, snapshot_uri: str | None = None, out: str | None = None, run_id: str | None = None,
          params: dict | None = None) -> str:
    """Train one student and write its run. Returns the run's uri."""
    t0 = time.time()
    snap_uri = snapshot_uri or config.snapshot_uri()
    snap = snapshot.load(snap_uri)
    run_id = run_id or new_run_id(kind)
    run_uri = storage.join(out or config.runs_uri(), run_id)
    if storage.exists(storage.join(run_uri, "run.json")):
        raise SystemExit(f"{run_uri} is a finished run; runs are never rewritten")
    work = Path(config.CACHE_DIR) / "work" / run_id
    work.mkdir(parents=True, exist_ok=True)
    model = make_model(kind, params or {})
    cfg = {"run_id": run_id, "kind": kind, "params": model.params, "snapshot": snap.id, "snapshot_uri": snap_uri,
           "snapshot_sha256": {k: v["sha256"] for k, v in snap.manifest["outputs"].items()},
           "text_version": text.TEXT_VERSION, "seed": config.SEED, "environment": environment()}
    run = track.start(run_id, "train", cfg)

    T = snap.split("train")
    P, te = snapshot.targets(T)
    fit_kw = {"run": run, "work": work, "run_uri": run_uri, "val": snap.split("val")} if kind != "tfidf" else {}
    model.fit(text.render_rows(T), P, te, **fit_kw)
    t_fit = time.time() - t0

    V = snap.articles[snap.articles["split"] == "val"]
    pred = pd.DataFrame(model.predict(text.render_rows(V)))
    pred.insert(0, "row_id", V["row_id"].to_numpy())
    pred.insert(0, "week", V["week"].to_numpy())
    pred = pred[PRED_COLUMNS]
    R = snap.retention[snap.retention["week"].isin(snap.weeks("val"))]
    threshold = metrics.threshold_for_share(pred.set_index(["week", "row_id"])["score"], R,
                                            snap.manifest["pass_set"], config.BUDGET)

    bundle = work / "bundle"
    bundle.mkdir(exist_ok=True)
    model.save(bundle)
    meta = {"run_id": run_id, "kind": kind, "text_version": text.TEXT_VERSION, "categories": list(config.CATEGORIES),
            "score": "mean(1 - p_none, trade_effect)", "threshold": threshold, "budget": config.BUDGET,
            "threshold_from": f"retention sample of {', '.join(snap.weeks('val'))}", "snapshot": snap.id,
            "code_version": config.CODE_VERSION}
    (bundle / "metadata.json").write_text(json.dumps(meta, indent=1) + "\n")
    pred.to_parquet(work / "predictions.parquet", index=False)
    info = cfg | {"rows": {"train": len(T), "val_predicted": len(pred)}, "threshold": threshold,
                  "seconds": {"fit": round(t_fit, 1), "total": round(time.time() - t0, 1)},
                  "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    (work / "run.json").write_text(json.dumps(info, indent=1, default=str) + "\n")
    for f in sorted(work.rglob("*")):                       # run.json last: its presence marks a finished run
        if f.is_file() and f.name != "run.json" and "checkpoints" not in f.parts:
            storage.write_bytes(storage.join(run_uri, f.relative_to(work).as_posix()), f.read_bytes())
    storage.write_bytes(storage.join(run_uri, "run.json"), (work / "run.json").read_bytes())
    run.summary.update({"threshold_at_budget": threshold, "seconds_fit": t_fit, "rows_train": len(T)})
    track.log_bundle(run, str(bundle), run_id, kind, meta)
    run.finish()
    print(f"run {run_id}: {run_uri}")
    return run_uri


def evaluate(run_uri: str, split: str = "val") -> dict:
    """The run's numbers on a split of its snapshot (metrics.evaluate), written next to it and added to its W&B run."""
    info = storage.read_json(storage.join(run_uri, "run.json"))
    snap = snapshot.load(info["snapshot_uri"])
    local = storage.fetch(storage.join(run_uri, "predictions.parquet"),
                          Path(config.CACHE_DIR) / "work" / info["run_id"] / "predictions.parquet")
    pred = pd.read_parquet(local)
    pred["week"] = pred["week"].astype(str)
    res = metrics.evaluate(pred, snap, split) | {"run_id": info["run_id"], "kind": info["kind"],
                                                 "snapshot": snap.id, "code_version": config.CODE_VERSION}
    out = storage.join(run_uri, f"metrics_{split}.json")
    if storage.exists(out):
        old = storage.read_json(out)
        if old["student"] != res["student"]:
            raise SystemExit(f"{out} exists with different numbers")
    else:
        storage.write_json(out, res)
    run = track.start(info["run_id"], "evaluate")
    run.summary.update(track.flat({k: res[k] for k in ("student", "jev", "agreement")}, f"{split}/"))
    run.finish()
    return res


def summary_line(res: dict) -> str:
    s, j, a = res["student"], res["jev"], res["agreement"]
    return (f"{res['kind']} {res['run_id']}: recall at {s['budget']:.0%} {s['recall']:.4f} (policy "
            f"{s['recall_by_category']['policy']:.4f}, disruption {s['recall_by_category']['disruption']:.4f}), "
            f"kept {s['kept_share']:.4f}; Jev {j['recall']:.4f}; keep agreement {a['keep_agreement_at_budget']:.4f}, "
            f"spearman {a['score_spearman']:.4f}, mae {a['score_mae']:.4f}")
