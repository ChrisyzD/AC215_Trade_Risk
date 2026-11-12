"""Train the student as a Vertex AI custom job, in this service's own image (Dockerfile; deploy/gcp.sh build).

    student submit --model minilm --plan     what would run, where, as whom, and what it can cost; nothing is sent
    student submit --model minilm --yes      submit it (after the plan has been agreed)

Vertex AI's prebuilt training containers are all past their end of availability (the newest, PyTorch 2.4 and
scikit-learn 1.6, in July 2026), so a job runs our image: `<commit>-gpu` (torch with CUDA, MiniLM on one Spot T4)
or `<commit>-cpu` (the TF-IDF baseline). A job runs the image of the commit it is submitted from, and submission
refuses a commit with uncommitted changes or without a pushed image, so every job is reproducible from its commit.
It runs as the trade-risk-train service account in us-central1 and reads the W&B key from Secret Manager. Its run
id is fixed at submission, so a Spot job that Vertex AI restarts after a preemption resumes the same run from its
last checkpoint. A timeout caps what a job can cost.
"""

import json
import subprocess
from pathlib import Path

from trade_risk_training import config, storage, train

SERVICE = Path(__file__).resolve().parents[2]          # src/model-training
REPOSITORY = f"{config.REGION}-docker.pkg.dev/{config.PROJECT}/trade-risk-ml/student-train"
TARGET = {"tfidf": "cpu", "minilm": "gpu"}
MACHINES = {"tfidf": {"machine_type": "n1-standard-8"},
            "minilm": {"machine_type": "n1-standard-4", "accelerator_type": "NVIDIA_TESLA_T4", "accelerator_count": 1}}
SPOT = {"tfidf": False, "minilm": True}
TIMEOUT_H = {"tfidf": 1.0, "minilm": 2.0}               # the job is stopped after this: the cost cap
EXPECTED_H = {"tfidf": 0.25, "minilm": 0.6}             # image pull and start-up included
# On-demand Vertex AI training prices, USD per hour, rounded up (cloud.google.com/vertex-ai/pricing). Spot is billed at
# Compute Engine Spot rates plus Vertex AI's fee, well below these, so the estimates here are upper bounds.
USD_PER_HOUR = {"n1-standard-4": 0.22, "n1-standard-8": 0.44, "NVIDIA_TESLA_T4": 0.53}


def git(*args) -> str:
    return subprocess.run(["git", *args], cwd=SERVICE, capture_output=True, text=True, check=True).stdout.strip()


IMAGE_PATHS = ("Dockerfile", ".dockerignore", "pyproject.toml", "uv.lock", "src")   # what the image is built from


def commit() -> str:
    """The commit that last changed the image's files: the tag of the image a job runs (deploy/gcp.sh uses the same
    rule, so a docs-only commit does not need a new image). Refuses uncommitted changes to those files."""
    if git("status", "--porcelain", "--", *IMAGE_PATHS):
        raise SystemExit("src/model-training has uncommitted changes to the image's files: commit first, so the job "
                         "runs a known commit")
    return git("log", "-1", "--format=%H", "--", *IMAGE_PATHS)[:7]


def image(kind: str, sha: str) -> str:
    return f"{REPOSITORY}:{sha}-{TARGET[kind]}"


def image_exists(uri: str) -> bool:
    r = subprocess.run(["gcloud", "artifacts", "docker", "images", "describe", uri, f"--project={config.PROJECT}"],
                       capture_output=True, text=True)
    return r.returncode == 0


def hourly(kind: str) -> float:
    m = MACHINES[kind]
    return USD_PER_HOUR[m["machine_type"]] + m.get("accelerator_count", 0) * USD_PER_HOUR.get(m.get("accelerator_type"), 0)


def train_args(kind: str, run_id: str, params: dict, evaluate: bool = True, snapshot_uri: str | None = None) -> list[str]:
    args = ["train", "--model", kind, "--run-id", run_id, "--snapshot", snapshot_uri or config.snapshot_uri(),
            "--out", config.runs_uri()]
    if params:
        args += ["--param", *[f"{k}={json.dumps(v)}" for k, v in params.items()]]
    if evaluate:
        args.append("--evaluate")
    return args


def job_env(sha: str, kind: str = "tfidf") -> dict:
    env = {"STUDENT_CODE_VERSION": sha, "STUDENT_WANDB_FROM_SECRET": "1", "GOOGLE_CLOUD_PROJECT": config.PROJECT,
           "WANDB_ENTITY": config.WANDB_ENTITY, "WANDB_PROJECT": config.WANDB_PROJECT,
           "STUDENT_SNAPSHOT": config.SNAPSHOT, "STUDENT_BUCKET": config.BUCKET,
           "HF_HUB_DISABLE_TELEMETRY": "1", "TOKENIZERS_PARALLELISM": "false"}
    if "accelerator_type" in MACHINES[kind]:
        env["STUDENT_REQUIRE_GPU"] = "1"        # stop at once rather than train on CPU (the first MiniLM job did)
    return env


def spec(kind: str, run_id: str, sha: str, params: dict, evaluate: bool = True, snapshot_uri: str | None = None) -> dict:
    """The job's worker pool, environment and limits (what --plan prints and --yes sends)."""
    args = train_args(kind, run_id, params, evaluate, snapshot_uri)
    pool = {"machine_spec": MACHINES[kind], "replica_count": 1,
            "container_spec": {"image_uri": image(kind, sha), "args": args,
                               "env": [{"name": k, "value": v} for k, v in job_env(sha, kind).items()]}}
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


def submit(kind: str, params: dict | None = None, plan_only: bool = True, wait: bool = False,
           evaluate: bool = True) -> dict:
    sha = commit()
    run_id = train.new_run_id(kind)
    s = spec(kind, run_id, sha, params or {}, evaluate)
    plan = {"job": s, "cost": cost(kind), "image_pushed": image_exists(image(kind, sha))}
    if plan_only:
        print(json.dumps(plan, indent=1))
        print("\nnothing submitted: run again with --yes once this plan is agreed")
        return plan
    if not plan["image_pushed"]:
        raise SystemExit(f"{image(kind, sha)} is not in Artifact Registry: run deploy/gcp.sh build first")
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
    kw |= {"service_account": s["service_account"], "timeout": s["timeout_s"], "restart_job_on_worker_restart": True}
    if wait:                       # run(sync=True) blocks until the job ends and raises if it did not succeed
        job.run(sync=True, create_request_timeout=None, **kw)
    else:                          # submit() returns once the job exists (CustomJob.wait() would not wait for the end)
        job.submit(**kw)
        print(f"submitted {job.resource_name}", flush=True)
    return job.resource_name


def launch(kind: str, sha: str, run_id: str, snapshot_uri: str | None = None, params: dict | None = None) -> str:
    """Train one student from inside the pipeline: submit its job and wait for the end. The pipeline passes the
    commit (a step has no git), and the step evaluates separately. Returns the run's uri."""
    s = spec(kind, run_id, sha, params or {}, evaluate=False, snapshot_uri=snapshot_uri)
    _submit(s, wait=True)
    if not storage.exists(storage.join(s["run_uri"], "run.json")):
        raise SystemExit(f"the job ended but {s['run_uri']} has no run.json")
    return s["run_uri"]
