"""ml-workflow: compile and run the Jev student's pipelines on Vertex AI Pipelines (README.md).

    uv run ml-workflow --pipeline [--model minilm|tfidf]            # build snapshot -> train -> evaluate -> gate -> register
    uv run ml-workflow --snapshot                                   # only build (or reproduce) the snapshot
    uv run ml-workflow --train [--model ...] [--snapshot-uri ...]   # only train
    uv run ml-workflow --evaluate --run gs://.../runs/<id>          # only evaluate
    uv run ml-workflow --register --run gs://.../runs/<id>          # only gate + register
    uv run ml-workflow --compile                                    # all five pipelines as YAML in compiled/

Each prints its plan by default (images, account, parameters, cost) and writes its YAML, sending nothing; --yes
submits it. A submission refuses uncommitted changes to an image's files and images missing from Artifact Registry.
"""

import argparse
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path

from trade_risk_ml_workflow import images, pipeline

OUT = Path("compiled")
PIPELINE_USD = 0.03                  # Vertex AI Pipelines' fee per run
STEP_USD_PER_HOUR = 0.16             # a step's machine (e2-standard-4) on Vertex AI, rounded up
# Hours of each step: (expected, at most). Only build_snapshot (its `timeout`) and train (its job's timeout) have a
# hard limit; evaluate, gate and register take minutes and have none (KFP v2 has no per-step timeout).
STEP_HOURS = {"snapshot": (0.25, 1.1), "evaluate": (0.1, 0.5), "gate": (0.08, 0.25), "register": (0.15, 0.5)}
STEPS = {"pipeline": ("snapshot", "train", "evaluate", "gate", "register"), "snapshot": ("snapshot",),
         "train": ("train",), "evaluate": ("evaluate",), "register": ("gate", "register")}


def cost(which: str, model: str | None) -> dict:
    """Expected and upper-bound USD of one run, at on-demand prices (the MiniLM job is Spot and billed less)."""
    from trade_risk_training import vertex
    exp = cap = PIPELINE_USD
    for step in STEPS[which]:
        if step == "train":
            job = vertex.cost(model)
            exp += STEP_USD_PER_HOUR * (vertex.EXPECTED_H[model] + 0.1) + job["expected_usd_at_most"]
            cap += STEP_USD_PER_HOUR * (vertex.TIMEOUT_H[model] + 0.25) + job["cap_usd_at_most"]
        else:
            e, c = STEP_HOURS[step]
            exp += STEP_USD_PER_HOUR * e
            cap += STEP_USD_PER_HOUR * c
    return {"expected_usd_at_most": round(exp, 2), "cap_usd_at_most": round(cap, 2),
            "note": "on-demand prices; the MiniLM job is Spot and billed less"}


def parameters(a, which: str, run_tag: str) -> dict:
    from trade_risk_training import config
    if which == "pipeline":
        return {"model": a.model, "run_tag": run_tag}
    if which == "train":
        return {"model": a.model, "run_tag": run_tag, "snapshot": a.snapshot_uri or config.snapshot_uri()}
    if which in ("evaluate", "register"):
        if not a.run:
            raise SystemExit(f"--{which} needs --run gs://.../runs/<run id>")
        return {"run_uri": a.run}
    return {}


def plan(a, which: str) -> dict:
    from trade_risk_training import config
    imgs = images.current()
    model = a.model if which in ("pipeline", "train") else None
    run_tag = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}".lower()
    need = images.needed(which, model)
    p = {"pipeline": pipeline.NAME if which == "pipeline" else f"{pipeline.NAME}-{which}",
         "steps": list(STEPS[which]), "parameters": parameters(a, which, run_tag), "run_tag": run_tag,
         "project": config.PROJECT, "location": config.REGION, "service_account": config.SERVICE_ACCOUNT,
         "pipeline_root": f"gs://{config.BUCKET}/pipeline-root", "commits": imgs["commits"],
         "images": {k: imgs[k] for k in need}, "dirty": imgs["dirty"], "cost": cost(which, model)}
    if not a.no_check:
        p["images_pushed"] = {k: images.exists(imgs[k]) for k in need}
    OUT.mkdir(exist_ok=True)
    p["yaml"] = pipeline.compile(imgs, imgs["commits"]["training"], which, str(OUT / f"{p['pipeline']}.yaml"))
    return p


def submit(p: dict, which: str, wait: bool) -> None:
    from google.cloud import aiplatform

    from trade_risk_training import config
    if p["dirty"]:
        raise SystemExit(f"uncommitted changes to the image files of {', '.join(p['dirty'])}: commit (and build) first")
    missing = [k for k, ok in p.get("images_pushed", {}).items() if not ok]
    if missing or "images_pushed" not in p:
        raise SystemExit(f"images not in Artifact Registry: {missing or 'not checked'}; push them with each service's "
                         "deploy/gcp.sh build")
    aiplatform.init(project=config.PROJECT, location=config.REGION)
    labels = {"app": "trade-risk", "component": "student", "pipeline": which}
    if "model" in p["parameters"]:
        labels["model"] = p["parameters"]["model"]
    job = aiplatform.PipelineJob(display_name=f"{p['pipeline']}-{p['run_tag']}", template_path=p["yaml"],
                                 pipeline_root=p["pipeline_root"], enable_caching=False,
                                 parameter_values=p["parameters"], labels=labels)
    if wait:
        job.run(service_account=config.SERVICE_ACCOUNT, sync=True)
    else:
        job.submit(service_account=config.SERVICE_ACCOUNT)
    print(json.dumps({"submitted": job.resource_name, "state": getattr(job.state, "name", str(job.state)),
                      "cost": p["cost"],
                      "console": f"https://console.cloud.google.com/vertex-ai/pipelines/locations/{config.REGION}/"
                                 f"runs/{job.resource_name.split('/')[-1]}?project={config.PROJECT}"}, indent=1))


def compile_all() -> None:
    imgs = images.current()
    OUT.mkdir(exist_ok=True)
    for which in pipeline.PIPELINES:
        name = pipeline.NAME if which == "pipeline" else f"{pipeline.NAME}-{which}"
        print(pipeline.compile(imgs, imgs["commits"]["training"], which, str(OUT / f"{name}.yaml")))
    if imgs["dirty"]:
        print(f"note: {', '.join(imgs['dirty'])} have uncommitted image files; the YAML names their last commits")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="The Jev student's Vertex AI pipelines.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--pipeline", action="store_true", help="build snapshot -> train -> evaluate -> gate -> register")
    g.add_argument("--snapshot", action="store_true", help="only build (or reproduce) the snapshot")
    g.add_argument("--train", action="store_true", help="only train one model")
    g.add_argument("--evaluate", action="store_true", help="only evaluate a run (--run)")
    g.add_argument("--register", action="store_true", help="only gate and register a run (--run)")
    g.add_argument("--compile", action="store_true", help="write all five pipelines' YAML to compiled/; send nothing")
    ap.add_argument("--model", choices=pipeline.MODELS, default="minilm")
    ap.add_argument("--snapshot-uri", help="--train: the snapshot (default: gs://trade-risk-ml/snapshots/<STUDENT_SNAPSHOT>)")
    ap.add_argument("--run", help="--evaluate, --register: the run's uri, gs://trade-risk-ml/runs/<run id>")
    m = ap.add_mutually_exclusive_group()
    m.add_argument("--plan", action="store_true", help="print the run and its cost, write its YAML (the default)")
    m.add_argument("--yes", action="store_true", help="submit (only after the plan has been agreed)")
    ap.add_argument("--wait", action="store_true", help="with --yes: wait for the run to end")
    ap.add_argument("--no-check", action="store_true", help=argparse.SUPPRESS)       # tests: no Artifact Registry call
    a = ap.parse_args(argv)
    if a.compile:
        compile_all()
        return
    which = next(w for w in pipeline.PIPELINES if getattr(a, w))
    p = plan(a, which)
    if not a.yes:
        print(json.dumps(p, indent=1))
        print("\nnothing submitted: run again with --yes once this plan is agreed")
        return
    submit(p, which, a.wait)


if __name__ == "__main__":
    main()
