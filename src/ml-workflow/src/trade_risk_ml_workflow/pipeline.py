"""The Jev student's pipeline on Vertex AI Pipelines (KFP v2).

    check snapshot -> train tfidf -> evaluate tfidf --\
                   -> train minilm -> evaluate minilm --> choose -> [gate passed] -> register

- check snapshot: every file of the snapshot against its manifest's sha256, and the data's sanity (every training
  row has Jev's answer, Jev's probabilities sum to 1, the training weeks keep what layer 2 keeps).
- train: a Vertex AI custom job per student, in the training image of the same commit (MiniLM on a Spot T4, TF-IDF on
  CPU), launched and awaited by the step. Every run is new: the run id carries the pipeline run's tag.
- evaluate: the run's numbers on the validation week (metrics_val.json, W&B, and the step's Metrics in the console).
- choose: the student with the higher recall at the 12% budget, and whether it passes the gate written before any
  result (recall >= 0.90 and not below the registered student's).
- register: only past the gate, into gs://<bucket>/models/student/ (CURRENT.json moves to it).

Every step runs model-training's code in its cpu image (kfp and the Vertex AI SDK are in it), as the trade-risk-train
service account. Nothing here imports that code at compile time: it runs inside the steps.
"""

from typing import NamedTuple

from kfp import compiler, dsl
from kfp.dsl import Metrics, Output

NAME = "jev-student"


def components(image: str) -> dict:
    """The pipeline's steps, all in `image` (model-training's cpu image of the commit being run)."""

    @dsl.component(base_image=image, install_kfp_package=False)
    def check_snapshot(snapshot: str, stats: Output[Metrics]) -> str:
        from trade_risk_training import pipeline_steps
        s = pipeline_steps.check_snapshot(snapshot)
        for k, v in s["numbers"].items():
            stats.log_metric(k, v)
        return snapshot

    @dsl.component(base_image=image, install_kfp_package=False)
    def train(model: str, sha: str, run_tag: str, snapshot: str) -> str:
        from trade_risk_training import vertex
        return vertex.launch(model, sha, f"{model}-{run_tag}", snapshot)

    @dsl.component(base_image=image, install_kfp_package=False)
    def evaluate(run_uri: str, metrics: Output[Metrics]) -> float:
        from trade_risk_training import track, train
        res = train.evaluate(run_uri)
        for k, v in track.flat({k: res[k] for k in ("student", "jev", "agreement")}).items():
            metrics.log_metric(k.replace("/", "."), v)
        return res["student"]["recall"]

    @dsl.component(base_image=image, install_kfp_package=False)
    def choose(tfidf_run: str, minilm_run: str, decision: Output[Metrics]) -> NamedTuple(
            "Choice", [("run_uri", str), ("passed", bool), ("reason", str)]):
        from collections import namedtuple

        from trade_risk_training import pipeline_steps
        c = pipeline_steps.choose([tfidf_run, minilm_run])
        decision.log_metric("chosen_recall", c["recall"])
        decision.log_metric("passed", int(c["passed"]))
        decision.metadata["chosen"] = c["run_id"]
        decision.metadata["reason"] = c["reason"]
        return namedtuple("Choice", ["run_uri", "passed", "reason"])(c["run_uri"], c["passed"], c["reason"])

    @dsl.component(base_image=image, install_kfp_package=False)
    def register(run_uri: str) -> str:
        import json

        from trade_risk_training import registry
        out = registry.register(run_uri)
        if not out["registered"]:
            raise RuntimeError(f"not registered: {out['reason']}")
        return json.dumps(out["current"])

    return {"check_snapshot": check_snapshot, "train": train, "evaluate": evaluate, "choose": choose,
            "register": register}


def build(image: str, sha: str):
    """The pipeline function for one image and commit."""
    c = components(image)

    @dsl.pipeline(name=NAME, description="The Jev student: check the snapshot, train TF-IDF and MiniLM on Vertex AI, "
                                         "evaluate both on the validation week, register the better one past the gate.")
    def jev_student(snapshot: str, run_tag: str):
        chk = c["check_snapshot"](snapshot=snapshot).set_display_name("check snapshot")
        chk.set_cpu_limit("2").set_memory_limit("8G")
        runs, evals = {}, []
        for model in ("tfidf", "minilm"):
            t = c["train"](model=model, sha=sha, run_tag=run_tag, snapshot=chk.outputs["Output"])
            t.set_display_name(f"train {model}").set_caching_options(False)
            t.set_cpu_limit("1").set_memory_limit("2G")
            e = c["evaluate"](run_uri=t.output).set_display_name(f"evaluate {model}")
            e.set_caching_options(False).set_cpu_limit("2").set_memory_limit("8G")
            e.set_env_variable("STUDENT_WANDB_FROM_SECRET", "1")
            runs[model] = t.output
            evals.append(e)
        ch = c["choose"](tfidf_run=runs["tfidf"], minilm_run=runs["minilm"]).set_display_name("choose")
        ch.after(*evals).set_caching_options(False)
        with dsl.If(ch.outputs["passed"] == True, name="gate passed"):  # noqa: E712 (a pipeline condition)
            r = c["register"](run_uri=ch.outputs["run_uri"]).set_display_name("register")
            r.set_caching_options(False)

    return jev_student


def compile(image: str, sha: str, path: str) -> str:
    compiler.Compiler().compile(build(image, sha), package_path=path)
    return path
