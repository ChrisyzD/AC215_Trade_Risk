"""The model registry: Vertex AI Model Registry (model `jev-student` in us-central1), with each registered run's files
copied once to gs://<bucket>/models/student/runs/<run_id>/ and never changed.

A run enters only through the gate written before any student result (data-processor experiments/student/README.md):
recall under the 12% budget on the validation week at least GATE_RECALL, and not below the champion's on the same
week. Registering uploads a new version of the model, whose artifact_uri is the run's bundle there and whose labels
name the run, model kind, snapshot and commit, then moves the alias `champion` to it. Serving deploys the champion
(src/model-deploy).

Vertex AI needs a serving container for every version, so each names the student API image, which loads the bundle
from AIP_STORAGE_URI and answers Vertex AI's predict route: a version could be deployed on Vertex AI as it is. We
serve it on Cloud Run instead (no endpoint running all the time).
"""

import re

from trade_risk_training import config, storage

MODEL_ID = "jev-student"
ALIAS = "champion"
GATE_RECALL = 0.90
PREDICT_ROUTE, HEALTH_ROUTE, PORT = "/v1/predict", "/health", 8080   # the student API's (src/model-deploy)


def label(value) -> str:
    """A Vertex AI label value: lowercase letters, digits, - and _, at most 63 characters."""
    return re.sub(r"[^a-z0-9_-]", "-", str(value).lower())[:63]


class Vertex:
    """The Model Registry calls the registry makes, in one place so tests can replace them."""

    def __init__(self, project: str = config.PROJECT, location: str = config.REGION):
        self.project, self.location = project, location

    @property
    def model_name(self) -> str:
        return f"projects/{self.project}/locations/{self.location}/models/{MODEL_ID}"

    def _aiplatform(self):
        from google.cloud import aiplatform
        aiplatform.init(project=self.project, location=self.location)
        return aiplatform

    @staticmethod
    def _info(m) -> dict:
        return {"version": m.version_id, "aliases": list(m.version_aliases or []), "artifact_uri": m.uri,
                "labels": dict(m.labels or {}), "resource": m.versioned_resource_name}

    def get(self, version: str) -> dict | None:
        """A version by id or alias; None when the model or the version does not exist."""
        from google.api_core.exceptions import NotFound
        try:
            return self._info(self._aiplatform().Model(self.model_name, version=version))
        except NotFound:
            return None

    def exists(self) -> bool:
        return self.get("default") is not None

    def find(self, run_label: str) -> dict | None:
        """The version uploaded for a run (its run_id label), if there is one."""
        from google.api_core.exceptions import NotFound
        aip = self._aiplatform()
        try:
            found = aip.models.ModelRegistry(self.model_name).list_versions(filter=f'labels.run_id="{run_label}"')
        except NotFound:
            return None
        return self.get(found[0].version_id) if found else None

    def upload(self, artifact_uri: str, serving_image: str, labels: dict, description: str, first: bool) -> dict:
        aip = self._aiplatform()
        m = aip.Model.upload(
            display_name=MODEL_ID, model_id=MODEL_ID if first else None, parent_model=None if first else self.model_name,
            artifact_uri=artifact_uri, serving_container_image_uri=serving_image,
            serving_container_predict_route=PREDICT_ROUTE, serving_container_health_route=HEALTH_ROUTE,
            serving_container_ports=[PORT], is_default_version=True, version_description=description,
            description="The Jev student: a small model that imitates layer 2 (src/model-training).",
            labels=labels, sync=True)
        return self._info(m)

    def move_alias(self, alias: str, to_version: str, from_version: str | None) -> None:
        """Take the alias off the version that holds it, then put it on `to_version`; done in two steps so it does not
        depend on whether the API would move an alias by itself."""
        reg = self._aiplatform().models.ModelRegistry(self.model_name)
        if from_version and from_version != to_version:
            reg.remove_version_aliases([alias], version=from_version)
        reg.add_version_aliases([alias], version=to_version)


def run_dir(artifact_uri: str) -> str:
    """A registered version's run folder (its artifact_uri is <run folder>/bundle)."""
    return artifact_uri.rstrip("/").rsplit("/", 1)[0]


def champion(vertex: Vertex | None = None) -> dict | None:
    """The version serving deploys, with its numbers on the validation week; None before the first registration."""
    v = vertex or Vertex()
    c = v.get(ALIAS)
    if c is None:
        return None
    m = storage.read_json(storage.join(run_dir(c["artifact_uri"]), "metrics_val.json"))
    return c | {"run_id": m["run_id"], "kind": m["kind"], "recall": m["student"]["recall"], "weeks": m["weeks"],
                "uri": run_dir(c["artifact_uri"])}


def gate(metrics_val: dict, champ: dict | None) -> tuple[bool, str]:
    r = metrics_val["student"]["recall"]
    if metrics_val["student"]["budget"] != config.BUDGET:
        return False, f"metrics are at budget {metrics_val['student']['budget']}, the gate reads {config.BUDGET}"
    if r < GATE_RECALL:
        return False, f"recall at {config.BUDGET:.0%} is {r:.4f} < {GATE_RECALL}"
    if champ is None:
        return True, f"recall at {config.BUDGET:.0%} {r:.4f} >= {GATE_RECALL}; no champion yet"
    if list(metrics_val["weeks"]) != list(champ["weeks"]):
        return False, f"validated on {metrics_val['weeks']}, the champion on {champ['weeks']}: not comparable"
    if r < champ["recall"]:
        return False, f"recall {r:.4f} is below the champion's {champ['recall']:.4f} (version {champ['version']}, " \
                      f"{champ['run_id']})"
    return True, (f"recall at {config.BUDGET:.0%} {r:.4f} >= {GATE_RECALL} and >= the champion's {champ['recall']:.4f} "
                  f"(version {champ['version']}, {champ['run_id']})")


def decide(run_uri: str, vertex: Vertex | None = None) -> dict:
    """The gate for a run against the current champion (the pipeline's gate step)."""
    v = vertex or Vertex()
    m = storage.read_json(storage.join(run_uri, "metrics_val.json"))
    champ = champion(v)
    ok, why = gate(m, champ)
    return {"run_id": m["run_id"], "passed": ok, "reason": why, "recall": m["student"]["recall"],
            "champion": champ and {k: champ[k] for k in ("version", "run_id", "recall")}}


def register(run_uri: str, serving_image: str, vertex: Vertex | None = None) -> dict:
    """Upload a run as the new champion if it passes the gate. Returns what happened and why. A run registered before
    is not uploaded again: if it lost the alias, the gate decides again whether it gets it back."""
    v = vertex or Vertex()
    info = storage.read_json(storage.join(run_uri, "run.json"))
    m = storage.read_json(storage.join(run_uri, "metrics_val.json"))
    run_id = info["run_id"]
    found = v.find(label(run_id))
    if found and ALIAS in found["aliases"]:
        return {"run_id": run_id, "registered": True, "version": found["version"], "reason": "already the champion"}
    champ = champion(v)
    ok, why = gate(m, champ)
    out = {"run_id": run_id, "registered": ok, "reason": why, "previous": champ and champ["version"]}
    if not ok:
        return out
    dest = storage.join(config.registry_uri(), "runs", run_id)
    for f in ["run.json", "metrics_val.json", *[f"bundle/{n}" for n in bundle_files(info["kind"])]]:
        target = storage.join(dest, f)
        if not storage.exists(target):
            storage.write_bytes(target, storage.read_bytes(storage.join(run_uri, f)))
    if found is None:
        labels = {"run_id": label(run_id), "kind": label(info["kind"]), "snapshot": label(info["snapshot"]),
                  "commit": label(info["environment"].get("code_version")), "val_week": label("-".join(m["weeks"]))}
        desc = (f"{info['kind']} {run_id}: recall {m['student']['recall']:.4f} at the {config.BUDGET:.0%} budget on "
                f"{', '.join(m['weeks'])} (Jev {m['jev']['recall']:.4f}); snapshot {info['snapshot']}; files {dest}")
        found = v.upload(storage.join(dest, "bundle"), serving_image, labels, desc, first=not v.exists())
    v.move_alias(ALIAS, found["version"], champ and champ["version"])
    return out | {"version": found["version"], "artifact_uri": storage.join(dest, "bundle"), "model": v.model_name,
                  "serving_image": serving_image}


def bundle_files(kind: str) -> list[str]:
    """The files of a bundle, the same list the student API downloads (src/model-deploy checks that they agree)."""
    if kind == "tfidf":
        return ["metadata.json", "model.joblib"]
    return ["metadata.json", "student.json", "check.json", "model.onnx", "tokenizer.json", "tokenizer_config.json",
            "special_tokens_map.json", "vocab.txt"]
