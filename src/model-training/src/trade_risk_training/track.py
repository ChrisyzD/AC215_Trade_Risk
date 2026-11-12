"""Experiment tracking in Weights & Biases: one W&B run per student run (the same id), so training and its later
evaluation land in one place.

The API key comes from the environment or the local `wandb login`; a job on Vertex AI reads it from Secret Manager
(STUDENT_WANDB_FROM_SECRET=1, set by `student submit`), so the key is never in a job's spec. WANDB_MODE=disabled turns
tracking off (tests).
"""

import os

from trade_risk_training import config


def _key_from_secret() -> None:
    if os.environ.get("WANDB_API_KEY") or os.environ.get("STUDENT_WANDB_FROM_SECRET") != "1":
        return
    from google.cloud import secretmanager
    name = f"projects/{config.PROJECT}/secrets/{config.WANDB_SECRET}/versions/latest"
    data = secretmanager.SecretManagerServiceClient().access_secret_version(name=name).payload.data
    os.environ["WANDB_API_KEY"] = data.decode().strip()


def start(run_id: str, job_type: str, cfg: dict | None = None):
    """Open (or resume) the W&B run of a student run."""
    import wandb
    _key_from_secret()
    return wandb.init(entity=config.WANDB_ENTITY, project=config.WANDB_PROJECT, id=run_id, name=run_id,
                      job_type=job_type, config=cfg or {}, resume="allow",
                      dir=os.environ.get("STUDENT_WANDB_DIR", os.path.join(config.CACHE_DIR, "wandb")))


def flat(d: dict, prefix: str = "") -> dict:
    """{'a': {'b': 1}} -> {'a/b': 1}, numbers only (W&B summary keys)."""
    out = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out |= flat(v, f"{key}/")
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out[key] = v
    return out


def log_bundle(run, bundle_dir: str, run_id: str, kind: str, metadata: dict) -> None:
    """The model bundle as a W&B artifact, so a run's files can be found from its page."""
    import wandb
    os.makedirs(os.path.join(config.CACHE_DIR, "wandb"), exist_ok=True)
    art = wandb.Artifact(f"jev-student-{kind}", type="model", metadata=metadata)
    art.add_dir(bundle_dir)
    run.log_artifact(art, aliases=[run_id])
