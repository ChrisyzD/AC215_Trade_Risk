"""W&B: one run per method, partition and seed, named by method. Off unless WANDB_MODE says otherwise; no article text leaves."""

import os
from contextlib import nullcontext

ENTITY = os.environ.get("WANDB_ENTITY", "woohorin-harvard-university")
PROJECT = os.environ.get("WANDB_PROJECT", "trade-risk-event-clustering")


def check_hosted() -> dict:
    """Read the hosted project with the configured SDK credentials without starting a run."""
    import wandb

    try:
        api = wandb.Api(timeout=12)
        project = api.project(PROJECT, ENTITY)
        return {"entity": project.entity, "project": project.name, "project_id": project.id, "url": project.url}
    except wandb.errors.UsageError:
        raise SystemExit("hosted W&B credentials unavailable; authenticate to the team W&B workspace") from None
    except (ValueError, wandb.errors.CommError):
        raise SystemExit(f"cannot read the hosted W&B project {ENTITY}/{PROJECT} with the configured credentials") from None


def start(method: str, job_type: str, config: dict, group: str):
    if os.environ.get("WANDB_MODE", "disabled") == "disabled":
        return None
    import wandb
    name = f"{method}-{config.get('partition', job_type)}-{config.get('seed', 215)}-{job_type}"
    return wandb.init(entity=ENTITY, project=PROJECT, name=name, group=group, job_type=job_type,
                      config={"method": method, **config}, settings=wandb.Settings(
                          disable_git=True, disable_job_creation=True, console="off"), save_code=False)


def record(method: str, job_type: str, config: dict, group: str):
    return start(method, job_type, config, group) or nullcontext()


def artifact(run, name: str, kind: str, path, *files):
    import wandb

    result = wandb.Artifact(name, type=kind)
    if files:
        for file in files:
            result.add_file(str(path / file))
    else:
        result.add_dir(str(path))
    run.log_artifact(result)


def flat(d: dict, prefix: str = "") -> dict:
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out |= flat(v, f"{prefix}{k}/")
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out[prefix + k] = v
    return out
