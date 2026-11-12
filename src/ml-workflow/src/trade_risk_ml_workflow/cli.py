"""ml-workflow: compile and run the Jev student's pipeline on Vertex AI Pipelines (README.md).

    uv run ml-workflow compile               # pipeline YAML for the current commit's image, nothing sent
    uv run ml-workflow submit --plan         # what would run, as whom, and what it can cost; nothing is sent
    uv run ml-workflow submit --yes          # run it (after the plan has been agreed)

The pipeline runs model-training's image of the current commit (src/model-training/deploy/gcp.sh build pushes it),
so a pipeline run is reproducible from its commit like a single job.
"""

import argparse
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path

from trade_risk_ml_workflow import pipeline

PIPELINE_USD_PER_RUN = 0.03          # Vertex AI Pipelines' fee per run
STEP_USD_PER_HOUR = 0.15             # a step's default machine (e2-standard-4), rounded up
STEP_HOURS = {"expected": 1.2, "cap": 3.3}   # the train steps wait for their jobs (cap: both jobs' timeouts)


def plan(sha: str, image: str, run_tag: str) -> dict:
    from trade_risk_training import config, vertex
    jobs_expected = sum(vertex.cost(k)["expected_usd_at_most"] for k in ("tfidf", "minilm"))
    jobs_cap = sum(vertex.cost(k)["cap_usd_at_most"] for k in ("tfidf", "minilm"))
    steps = {k: round(STEP_USD_PER_HOUR * h, 2) for k, h in STEP_HOURS.items()}
    return {"pipeline": pipeline.NAME, "commit": sha, "image": image, "run_tag": run_tag,
            "project": config.PROJECT, "location": config.REGION, "service_account": config.SERVICE_ACCOUNT,
            "pipeline_root": f"gs://{config.BUCKET}/pipeline-root", "snapshot": config.snapshot_uri(),
            "steps": ["check snapshot", "train tfidf (CPU job)", "train minilm (Spot T4 job)", "evaluate x2", "choose",
                      "register (only past the gate)"],
            "cost": {"expected_usd_at_most": round(PIPELINE_USD_PER_RUN + steps["expected"] + jobs_expected, 2),
                     "cap_usd_at_most": round(PIPELINE_USD_PER_RUN + steps["cap"] + jobs_cap, 2),
                     "note": "upper bounds at on-demand prices; the MiniLM job is Spot and billed less"}}


def cmd_compile(a) -> str:
    from trade_risk_training import vertex
    sha = a.sha or vertex.commit()
    path = a.out or f"jev_student_{sha}.yaml"
    pipeline.compile(vertex.image("tfidf", sha), sha, path)
    print(path)
    return path


def cmd_submit(a) -> None:
    from trade_risk_training import config, vertex
    sha = vertex.commit()
    image = vertex.image("tfidf", sha)                         # the cpu target; the minilm job uses <sha>-gpu
    run_tag = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}"
    p = plan(sha, image, run_tag)
    p["images_pushed"] = all(vertex.image_exists(vertex.image(k, sha)) for k in ("tfidf", "minilm"))
    if not a.yes:
        print(json.dumps(p, indent=1))
        print("\nnothing submitted: run again with --yes once this plan is agreed")
        return
    if not p["images_pushed"]:
        raise SystemExit(f"the images of {sha} are not in Artifact Registry: run src/model-training/deploy/gcp.sh build")
    out = Path("compiled")
    out.mkdir(exist_ok=True)
    path = pipeline.compile(image, sha, str(out / f"jev_student_{sha}.yaml"))
    from google.cloud import aiplatform
    aiplatform.init(project=config.PROJECT, location=config.REGION)
    job = aiplatform.PipelineJob(display_name=f"{pipeline.NAME}-{run_tag}", template_path=path,
                                 pipeline_root=p["pipeline_root"], enable_caching=False,
                                 parameter_values={"snapshot": config.snapshot_uri(), "run_tag": run_tag},
                                 labels={"app": "trade-risk", "component": "student", "commit": sha})
    job.submit(service_account=config.SERVICE_ACCOUNT)
    print(json.dumps({"submitted": job.resource_name, "run_tag": run_tag, "cost": p["cost"],
                      "console": f"https://console.cloud.google.com/vertex-ai/pipelines/locations/{config.REGION}/runs/"
                                 f"{job.resource_name.split('/')[-1]}?project={config.PROJECT}"}, indent=1))


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description="The Jev student's Vertex AI pipeline.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("compile", help="write the pipeline YAML; nothing is sent")
    s.add_argument("--sha", help="the commit whose image the steps run (default: the current one, which must be clean)")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_compile)
    s = sub.add_parser("submit", help="run the pipeline on Vertex AI; --plan shows it and its cost")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--plan", action="store_true", help="print the run and its cost; submit nothing")
    g.add_argument("--yes", action="store_true", help="submit (only after the plan has been agreed)")
    s.set_defaults(fn=cmd_submit)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
