"""Supervised tuning on Vertex AI, as in the course tutorial (llm-finetuning/gemini-finetuner): the job runs in one
region (us-central1); the tuned model is served on the "us" multi-region endpoint."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from trade_risk_tuning import config

log = logging.getLogger(__name__)
DONE = {"JOB_STATE_SUCCEEDED", "JOB_STATE_FAILED", "JOB_STATE_CANCELLED"}


def upload(local_dir: Path, dataset_id: str) -> dict[str, str]:
    """train/val/test JSONL (and the manifest) to gs://<bucket>/<prefix>/<dataset_id>/; returns the URIs."""
    from google.cloud import storage

    bucket = storage.Client(project=config.GCP_PROJECT).bucket(config.GCS_BUCKET)
    uris = {}
    for f in sorted(local_dir.glob("*.json*")):
        name = f"{config.GCS_PREFIX}/{dataset_id}/{f.name}"
        bucket.blob(name).upload_from_filename(str(f))
        uris[f.stem] = f"gs://{config.GCS_BUCKET}/{name}"
    return uris


def _client():
    from google import genai

    return genai.Client(vertexai=True, project=config.GCP_PROJECT, location=config.TUNING_LOCATION)


def train(train_uri: str, val_uri: str, display_name: str, epochs: int, adapter: str, lr_multiplier: float,
          wait: bool = False):
    from google.genai import types

    client = _client()
    job = client.tunings.tune(
        base_model=config.STUDENT_BASE,
        training_dataset=types.TuningDataset(gcs_uri=train_uri),
        config=types.CreateTuningJobConfig(
            epoch_count=epochs, learning_rate_multiplier=lr_multiplier, adapter_size=adapter,
            tuned_model_display_name=display_name,
            validation_dataset=getattr(types, "TuningValidationDataset", types.TuningDataset)(gcs_uri=val_uri)),
    )
    log.info("tuning job %s started on %s", job.name, config.STUDENT_BASE)
    while wait and str(job.state).split(".")[-1] not in DONE:
        time.sleep(60)
        job = client.tunings.get(name=job.name)
        log.info("state %s", job.state)
    return job


def status(name: str | None = None) -> list[dict]:
    """The named job, or this project's tuning jobs, newest first: state, tuned model and endpoint."""
    client = _client()
    jobs = [client.tunings.get(name=name)] if name else list(client.tunings.list())
    jobs.sort(key=lambda j: str(j.create_time), reverse=True)
    return [{"name": j.name, "state": str(j.state).split(".")[-1], "display_name": getattr(j, "tuned_model_display_name", None),
             "created": str(j.create_time), "base": getattr(j, "base_model", None),
             "model": j.tuned_model.model if j.tuned_model else None,
             "endpoint": j.tuned_model.endpoint if j.tuned_model else None} for j in jobs]
