"""Run the policy-validation-v1 series through the unified CLI: bounded smoke test, then M2, M1, M3-C, M3-B, M3-A.

    GOOGLE_CLOUD_PROJECT=... uv run --no-sync python experiments/validation_baselines/scripts/run_series.py --data ../../data/dev smoke
    GOOGLE_CLOUD_PROJECT=... uv run --no-sync python experiments/validation_baselines/scripts/run_series.py --data ../../data/dev full

The configurations are frozen (SHA-256 in frozen.json) before the first run; a changed config refuses to run unless frozen.json records the amendment. Every paid run shares
policy_validation_v1/ledger.jsonl: the CLI gives each run the aggregate cap minus what the ledger already holds. Completed runs
are skipped on a rerun. Nothing here reads a reference or a score."""
import argparse
import contextlib
import hashlib
import io as _io
import json
import time
from pathlib import Path

from trade_risk_event_clustering_model import cli, io

from trade_risk_event_clustering_model.paths import LEGACY_EXPERIMENTS
HERE = LEGACY_EXPERIMENTS / "validation_baselines"
SERIES = HERE / "policy_validation_v1"
CACHE, VECTORS = HERE / "artifacts" / "llm_cache", HERE / "artifacts" / "vector_cache"


def freeze(exp: dict) -> None:
    now = {"experiment.json": io.sha256(SERIES / "experiment.json")} | {r["config"]: io.sha256(SERIES / r["config"]) for r in exp["runs"]}
    f = SERIES / "frozen.json"
    if f.exists():
        frozen = json.loads(f.read_text())
        old = frozen.get("current_sha256", frozen["sha256"])
        if old != now:
            raise SystemExit("a frozen configuration changed after freezing; refusing to run")
        return
    ver = json.loads((SERIES / "inputs_verified.json").read_text())
    if not ver.get("all_checks_pass"):
        raise SystemExit("inputs were not verified (scripts/verify_inputs.py)")
    f.write_text(json.dumps({"frozen_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "sha256": now,
                             "note": "written before any run of this series and before any score of it exists"}, indent=1))


def run_one(r: dict, exp: dict, data: str, out: Path, limit: int | None) -> dict:
    llm = r["method"] != "bge"
    argv = ["--data", data, "cluster", "--method", r["method"], "--partition", "validation", "--config", str(SERIES / r["config"]),
            "--out", str(out), "--seed", str(exp["llm"]["seed"]), "--experiment-id", exp["experiment_id"]]
    if r["method"] != "llm_batch":                       # encoder methods: pretrained BGE, vectors cached by content
        argv += ["--vector-cache", str(VECTORS)]
    if llm:
        cap = exp["budget"]["aggregate_cap_usd"]
        if r.get("additional_budget_usd"):               # a later experiment: spend limit = what the ledger holds now + this amount
            cap = round(io.ledger_spent(SERIES / "ledger.jsonl") + r["additional_budget_usd"], 4)
        if r.get("judge_provider"):
            argv += ["--judge-provider", r["judge_provider"]]
        argv += ["--workers", str(r.get("workers", exp["operational"]["workers"])), "--live", "--cache", str(CACHE), "--budget", str(cap), "--ledger", str(SERIES / "ledger.jsonl")]
    if limit:
        argv += ["--limit", str(limit)]
    buf = _io.StringIO()
    t = time.time()
    with contextlib.redirect_stdout(buf):
        cli.main(argv)
    _, m = io.current(out)
    return {"label": r["label"], "run_id": m["run_id"], "wall_seconds": round(time.time() - t, 1), "clusters": m["clusters"],
            "coverage": m["assignment_coverage"], "usd": (m["judge"] or {}).get("usd", 0.0), "calls": (m["judge"] or {}).get("calls", 0),
            "cache_hits": (m["judge"] or {}).get("cached", 0), "unresolved": m["unresolved"], "reconciliation_complete": m["reconciliation_complete"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("stage", choices=["smoke", "full"])
    ap.add_argument("--redo", nargs="*", default=[], help="labels to run again after a documented amendment (the old run stays on disk)")
    ap.add_argument("--only", nargs="*", help="run only these labels (the others stay as they are)")
    a = ap.parse_args()
    exp = json.loads((SERIES / "experiment.json").read_text())
    freeze(exp)
    smoke = a.stage == "smoke"
    plan = [r for r in exp["runs"] if (not smoke or r["label"] in exp["smoke"]["runs"]) and (not a.only or r["label"] in a.only)]
    for r in plan:
        if r.get("status") == "incomplete_abandoned":
            print(json.dumps({"label": r["label"], "status": "skipped: incomplete_abandoned"}))
            continue
        out = SERIES / ("smoke" if smoke else "runs") / r["label"]
        if (out / "CURRENT.json").exists() and r["label"] not in a.redo:
            print(json.dumps({"label": r["label"], "status": "already completed, skipped"}))
            continue
        spent = io.ledger_spent(SERIES / "ledger.jsonl")
        print(json.dumps({"starting": r["label"], "ledger_spent_usd": round(spent, 4)}), flush=True)
        try:
            print(json.dumps(run_one(r, exp, a.data, out, exp["smoke"]["limit"] if smoke else None)), flush=True)
        except BaseException as e:  # noqa: BLE001  stop at the first failure and report; nothing is retried or re-budgeted here
            print(json.dumps({"label": r["label"], "status": "failed", "error": f"{type(e).__name__}: {e}"[:400],
                              "ledger_spent_usd": round(io.ledger_spent(SERIES / "ledger.jsonl"), 4)}))
            raise SystemExit(1) from e
    print(json.dumps({"stage": a.stage, "done": True, "ledger_spent_usd": round(io.ledger_spent(SERIES / "ledger.jsonl"), 4)}))


if __name__ == "__main__":
    main()
