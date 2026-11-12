"""Train the student as a Vertex AI custom job: Vertex AI's prebuilt containers plus this package as a wheel.

    student submit --model minilm --plan     what would run, where, as whom, and what it can cost; nothing is sent
    student submit --model minilm --yes      build the wheel of the committed code, upload it, submit the job

Containers: `pytorch-gpu.2-4.py310` (torch 2.4 and CUDA, for MiniLM on one Spot T4) and `sklearn-cpu.1-6.py310` (the
TF-IDF baseline). The wheel is built from the committed tree only (a job must be reproducible from its commit) and
stored once per commit in gs://<bucket>/packages/<commit>/. The job runs as the trade-risk-train service account in
us-central1, reads the W&B key from Secret Manager, and its run id is fixed at submission, so a Spot job that Vertex AI
restarts after a preemption resumes the same run from its last checkpoint. A timeout caps what a job can cost.
"""

import json
import subprocess
from pathlib import Path

from trade_risk_training import config, storage, train

SERVICE = Path(__file__).resolve().parents[2]          # src/model-training
CONTAINERS = {"tfidf": "us-docker.pkg.dev/vertex-ai/training/sklearn-cpu.1-6.py310:latest",
              "minilm": "us-docker.pkg.dev/vertex-ai/training/pytorch-gpu.2-4.py310:latest"}
MACHINES = {"tfidf": {"machine_type": "n1-standard-8"},
            "minilm": {"machine_type": "n1-standard-4", "accelerator_type": "NVIDIA_TESLA_T4", "accelerator_count": 1}}
SPOT = {"tfidf": False, "minilm": True}
TIMEOUT_H = {"tfidf": 1.0, "minilm": 2.0}               # the job is stopped after this: the cost cap
EXPECTED_H = {"tfidf": 0.25, "minilm": 0.6}             # start-up and pip install included
# On-demand Vertex AI training prices, USD per hour, rounded up (cloud.google.com/vertex-ai/pricing). Spot is billed at
# Compute Engine Spot rates plus Vertex AI's fee, well below these, so the estimates here are upper bounds.
USD_PER_HOUR = {"n1-standard-4": 0.22, "n1-standard-8": 0.44, "NVIDIA_TESLA_T4": 0.53}


def git(*args) -> str:
    return subprocess.run(["git", *args], cwd=SERVICE, capture_output=True, text=True, check=True).stdout.strip()


def commit() -> str:
    if git("status", "--porcelain", "--", "."):
        raise SystemExit("src/model-training has uncommitted changes: commit first, so the job runs a known commit")
    return git("rev-parse", "--short=7", "HEAD")


def hourly(kind: str) -> float:
    m = MACHINES[kind]
    return USD_PER_HOUR[m["machine_type"]] + m.get("accelerator_count", 0) * USD_PER_HOUR.get(m.get("accelerator_type"), 0)


def spec(kind: str, run_id: str, sha: str, wheel_uri: str, params: dict, evaluate: bool = True) -> dict:
    """The job's worker pool, environment and limits (what --plan prints and --yes sends)."""
    args = ["train", "--model", kind, "--run-id", run_id, "--snapshot", config.snapshot_uri(), "--out", config.runs_uri()]
    if params:
        args += ["--param", *[f"{k}={json.dumps(v)}" for k, v in params.items()]]
    if evaluate:
        args.append("--evaluate")
    env = {"STUDENT_CODE_VERSION": sha, "STUDENT_WANDB_FROM_SECRET": "1", "STUDENT_CACHE_DIR": "/tmp/student",
           "GOOGLE_CLOUD_PROJECT": config.PROJECT, "WANDB_ENTITY": config.WANDB_ENTITY,
           "WANDB_PROJECT": config.WANDB_PROJECT, "STUDENT_SNAPSHOT": config.SNAPSHOT, "STUDENT_BUCKET": config.BUCKET,
           "HF_HUB_DISABLE_TELEMETRY": "1", "TOKENIZERS_PARALLELISM": "false"}
    pool = {"machine_spec": MACHINES[kind], "replica_count": 1,
            "python_package_spec": {"executor_image_uri": CONTAINERS[kind], "package_uris": [wheel_uri],
                                    "python_module": "trade_risk_training.cli", "args": args,
                                    "env": [{"name": k, "value": v} for k, v in env.items()]}}
    return {"display_name": f"jev-student-{run_id}", "project": config.PROJECT, "location": config.REGION,
            "service_account": config.SERVICE_ACCOUNT, "spot": SPOT[kind], "timeout_s": int(TIMEOUT_H[kind] * 3600),
            "worker_pool_specs": [pool], "run_id": run_id, "run_uri": storage.join(config.runs_uri(), run_id),
            "staging_bucket": f"gs://{config.BUCKET}/staging",
            "labels": {"app": "trade-risk", "component": "student", "model": kind, "commit": sha}}


def cost(kind: str) -> dict:
    h = hourly(kind)
    return {"usd_per_hour_on_demand": round(h, 2), "expected_hours": EXPECTED_H[kind],
            "expected_usd_at_most": round(h * EXPECTED_H[kind], 2), "timeout_hours": TIMEOUT_H[kind],
            "cap_usd_at_most": round(h * TIMEOUT_H[kind], 2), "spot": SPOT[kind],
            "note": "upper bounds at on-demand prices; a Spot job is billed less"}


def build_wheel(sha: str) -> str:
    """The committed tree's wheel, uploaded once per commit. Returns its uri."""
    dist = SERVICE / "dist" / sha
    if not list(dist.glob("*.whl")):
        tree = SERVICE / "dist" / f"tree-{sha}"
        subprocess.run(f"rm -rf {tree} && mkdir -p {tree} && git archive HEAD . | tar -x -C {tree}",
                       shell=True, cwd=SERVICE, check=True)
        subprocess.run(["uv", "build", "--wheel", "--out-dir", str(dist), str(tree)], check=True, capture_output=True)
    whl = next(dist.glob("*.whl"))
    uri = f"gs://{config.BUCKET}/packages/{sha}/{whl.name}"
    if not storage.exists(uri):
        storage.write_bytes(uri, whl.read_bytes())
    return uri


def submit(kind: str, params: dict | None = None, plan_only: bool = True, wait: bool = False,
           evaluate: bool = True) -> dict:
    sha = commit()
    run_id = train.new_run_id(kind)
    whl = f"gs://{config.BUCKET}/packages/{sha}/trade_risk_training-<version>-py3-none-any.whl"
    s = spec(kind, run_id, sha, whl, params or {}, evaluate)
    plan = {"job": s, "cost": cost(kind)}
    if plan_only:
        print(json.dumps(plan, indent=1))
        print("\nnothing submitted: run again with --yes once this plan is agreed")
        return plan
    s = spec(kind, run_id, sha, build_wheel(sha), params or {}, evaluate)
    job = _submit(s, wait)
    print(json.dumps({"submitted": s["display_name"], "run_uri": s["run_uri"], "job": job,
                      "cost": plan["cost"]}, indent=1))
    return s


def _submit(s: dict, wait: bool) -> str:
    from google.cloud import aiplatform
    from google.cloud.aiplatform_v1.types import custom_job as gca_custom_job
    aiplatform.init(project=s["project"], location=s["location"], staging_bucket=s["staging_bucket"])
    job = aiplatform.CustomJob(display_name=s["display_name"], worker_pool_specs=s["worker_pool_specs"],
                               base_output_dir=s["run_uri"] + "/vertex", labels=s["labels"])
    kw = {"scheduling_strategy": gca_custom_job.Scheduling.Strategy.SPOT} if s["spot"] else {}
    job.submit(service_account=s["service_account"], timeout=s["timeout_s"], restart_job_on_worker_restart=True, **kw)
    if wait:
        job.wait()
    return job.resource_name
