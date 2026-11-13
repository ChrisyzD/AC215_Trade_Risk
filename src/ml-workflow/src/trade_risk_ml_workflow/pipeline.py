"""The Jev student's pipelines on Vertex AI Pipelines (KFP v2).

    build_snapshot -> train -> evaluate (1005) -> gate -> [passed] register

- build_snapshot: data-processor's pipeline image (a container component). It downloads the frozen inputs from
  gs://trade-risk-ml/frozen/layer1, checks them against the repo manifest, builds the training snapshot and either
  finds the same bytes in gs://trade-risk-ml/snapshots/<id> (reproduced) or uploads it. Stopped after an hour.
- train: one Vertex AI custom job for the `model` parameter (minilm on a Spot T4, tfidf on CPU), in the training
  image of the same commit, launched and awaited by the step. Its timeout caps the job.
- evaluate: the run's numbers on the validation week, 20261005 (metrics_val.json, W&B, the step's Metrics).
- gate: recall under the 12% budget at least 0.90 and not below the champion's on the same week (registry.py).
- register: only past the gate: a new Model Registry version of jev-student, which becomes the champion.

Each step can also run as a pipeline of its own (PIPELINES), to redo one step after a failure: `register` keeps the
gate in front of it. The steps besides build_snapshot run model-training's code in its cpu image, as the
trade-risk-train service account; nothing here imports that code at compile time.
"""

from typing import NamedTuple

from kfp import compiler, dsl
from kfp.dsl import Metrics, Output

from trade_risk_training import config

NAME = "jev-student"
PIPELINES = ("pipeline", "snapshot", "train", "evaluate", "register")
SNAPSHOT_TIMEOUT_S = 3600
MODELS = ("minilm", "tfidf")


def components(images: dict) -> dict:
    """The steps: build_snapshot in data-processor's image, the others in model-training's cpu image."""
    processor, cpu = images["processor"], images["cpu"]

    @dsl.container_component
    def build_snapshot(snapshot_uri: dsl.OutputPath(str), stats: dsl.OutputPath(str)):
        return dsl.ContainerSpec(
            image=processor, command=["timeout", str(SNAPSHOT_TIMEOUT_S), "layer2-eval"],
            args=["student-snapshot", "--gcs", f"gs://{config.BUCKET}", "--work", "/tmp/student-snapshot",
                  "--uri-out", snapshot_uri, "--stats-out", stats])

    @dsl.component(base_image=cpu, install_kfp_package=False)
    def train(model: str, sha: str, run_tag: str, snapshot: str) -> str:
        from trade_risk_training import vertex
        return vertex.launch(model, sha, f"{model}-{run_tag}", snapshot)

    @dsl.component(base_image=cpu, install_kfp_package=False)
    def evaluate(run_uri: str, metrics: Output[Metrics]) -> float:
        from trade_risk_training import track, train
        res = train.evaluate(run_uri)
        for k, v in track.flat({k: res[k] for k in ("student", "jev", "agreement")}).items():
            metrics.log_metric(k.replace("/", "."), v)
        return res["student"]["recall"]

    @dsl.component(base_image=cpu, install_kfp_package=False)
    def gate(run_uri: str, decision: Output[Metrics]) -> NamedTuple("Gate", [("passed", bool), ("reason", str)]):
        from collections import namedtuple

        from trade_risk_training import registry
        d = registry.decide(run_uri)
        decision.log_metric("recall", d["recall"])
        decision.log_metric("passed", int(d["passed"]))
        if d["champion"]:
            decision.log_metric("champion_recall", d["champion"]["recall"])
            decision.metadata["champion"] = f"version {d['champion']['version']} ({d['champion']['run_id']})"
        decision.metadata["reason"] = d["reason"]
        print(d)
        return namedtuple("Gate", ["passed", "reason"])(d["passed"], d["reason"])

    @dsl.component(base_image=cpu, install_kfp_package=False)
    def register(run_uri: str, serving_image: str) -> str:
        import json

        from trade_risk_training import registry
        out = registry.register(run_uri, serving_image)
        print(out)
        if not out["registered"]:
            raise RuntimeError(f"not registered: {out['reason']}")
        return json.dumps(out)

    return {"build_snapshot": build_snapshot, "train": train, "evaluate": evaluate, "gate": gate,
            "register": register}


def _snapshot(c):
    # the build peaks at 2.4 GB (measured on the real weeks); limits that fit the smallest step machine, e2-standard-4
    t = c["build_snapshot"]().set_display_name("build snapshot").set_caching_options(False)
    return t.set_cpu_limit("2").set_memory_limit("8G")


def _train(c, model, sha, run_tag, snapshot):
    t = c["train"](model=model, sha=sha, run_tag=run_tag, snapshot=snapshot)
    return t.set_display_name("train").set_caching_options(False).set_cpu_limit("1").set_memory_limit("2G")


def _evaluate(c, run_uri):
    e = c["evaluate"](run_uri=run_uri).set_display_name("evaluate (20261005)").set_caching_options(False)
    return e.set_cpu_limit("2").set_memory_limit("8G").set_env_variable("STUDENT_WANDB_FROM_SECRET", "1")


def _gate_then_register(c, run_uri, serving_image, after=None):
    g = c["gate"](run_uri=run_uri).set_display_name("gate").set_caching_options(False)
    if after is not None:
        g.after(after)
    with dsl.If(g.outputs["passed"] == True, name="gate passed"):  # noqa: E712 (a pipeline condition)
        c["register"](run_uri=run_uri, serving_image=serving_image).set_display_name("register") \
            .set_caching_options(False)
    return g


def build(images: dict, sha: str) -> dict:
    """The five pipeline functions for one set of images; `sha` is model-training's commit (the jobs' image tag)."""
    c = components(images)
    serving = images["api"]

    @dsl.pipeline(name=NAME, description="The Jev student: build the snapshot, train one model on Vertex AI, evaluate "
                                         "it on 20261005, and register it as the champion only past the gate.")
    def pipeline(model: str = "minilm", run_tag: str = "manual"):
        s = _snapshot(c)
        t = _train(c, model, sha, run_tag, s.outputs["snapshot_uri"])
        e = _evaluate(c, t.output)
        _gate_then_register(c, t.output, serving, after=e)

    @dsl.pipeline(name=f"{NAME}-snapshot", description="Only build_snapshot: build the training snapshot in the cloud "
                                                        "and check it against the copy in the bucket.")
    def snapshot():
        _snapshot(c)

    @dsl.pipeline(name=f"{NAME}-train", description="Only train: one Vertex AI job on a snapshot.")
    def train(model: str = "minilm", run_tag: str = "manual", snapshot: str = config.snapshot_uri()):
        _train(c, model, sha, run_tag, snapshot)

    @dsl.pipeline(name=f"{NAME}-evaluate", description="Only evaluate: a run's numbers on 20261005.")
    def evaluate(run_uri: str):
        _evaluate(c, run_uri)

    @dsl.pipeline(name=f"{NAME}-register", description="Only gate and register: a run becomes the champion if it "
                                                        "passes the gate.")
    def register(run_uri: str):
        _gate_then_register(c, run_uri, serving)

    return {"pipeline": pipeline, "snapshot": snapshot, "train": train, "evaluate": evaluate, "register": register}


def compile(images: dict, sha: str, which: str, path: str) -> str:
    compiler.Compiler().compile(build(images, sha)[which], package_path=path)
    return path
