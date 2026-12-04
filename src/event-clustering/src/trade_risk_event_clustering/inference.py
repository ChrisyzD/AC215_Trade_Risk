"""Single inference dispatcher shared by production and offline model development."""

import json
import os
from pathlib import Path

from trade_risk_event_clustering import encoder, prompts_v2
from trade_risk_event_clustering.judge import DEEPSEEK, Judge, vertex, vertex_openapi
from trade_risk_event_clustering.methods import embedding, hybrid, hybrid_clusters, hybrid_pairs, llm, llm_batches

NO_VECTORS = ("llm", "llm_batch")                      # methods without an encoder
NO_JUDGE = ("bge", "finetuned_bge")                   # methods without an LLM
PAIR_METHODS = ("bge_pairs", "finetuned_bge_pairs")   # one shared implementation, the encoder comes with the vectors
CLUSTER_METHODS = ("bge_cluster_hybrid", "finetuned_bge_cluster_hybrid")   # Hybrid V2 (active); PAIR_METHODS are Hybrid V1 (archived)
BATCH_METHODS = PAIR_METHODS + CLUSTER_METHODS + ("llm_batch",)             # methods on the shared BatchJudge and batch prompts
DEFAULTS = {"llm_batch": llm_batches.DEFAULTS, "bge_pairs": hybrid_pairs.DEFAULTS, "finetuned_bge_pairs": hybrid_pairs.DEFAULTS,
            "bge_cluster_hybrid": hybrid_clusters.DEFAULTS, "finetuned_bge_cluster_hybrid": hybrid_clusters.DEFAULTS}


def make_judge(a, cfg: dict | None = None, *, vertex_factory=None, openapi_factory=None, model_override=None) -> Judge:
    deepseek = getattr(a, "judge_provider", "gemini") == "deepseek"
    factory = (openapi_factory or vertex_openapi) if deepseek else (vertex_factory or vertex)
    client = None
    if a.live:
        region = (model_override or {}).get("location", "global")
        client = factory(os.environ["GOOGLE_CLOUD_PROJECT"], location=region) if not deepseek and region != "global" else \
            factory(os.environ["GOOGLE_CLOUD_PROJECT"])
    cap = {"max_output_tokens": cfg["max_output_tokens"]} if cfg and "max_output_tokens" in cfg else {}
    return Judge(Path(a.cache), a.budget, client, model={**(DEEPSEEK if deepseek else {}), "seed": a.seed, **cap,
                                                      **(model_override or {})})


def run_method(method: str, M: list[dict], config: dict, X=None, judge: Judge | None = None) -> tuple[dict, dict]:
    if method in ("bge", "finetuned_bge"):
        return embedding.run(M, X, config), {}
    if method in PAIR_METHODS:
        return hybrid_pairs.run(M, X, config, judge)
    if method in CLUSTER_METHODS:
        return hybrid_clusters.run(M, X, config, judge)
    if method == "llm_batch":
        return llm_batches.run(M, config, judge)
    if method in ("bge_hybrid", "finetuned_bge_hybrid"):
        def ask(prompt, labels):
            for extra in ("", "\n\nYour previous answer was invalid: every label exactly once, known relations only.\n"):
                x = judge.ask(prompts_v2.HYBRID_SYSTEM, prompt + extra, prompts_v2.HYBRID_SCHEMA)
                if x is not None and not prompts_v2.hybrid_check(x, labels):
                    return {d["candidate"]: d["relation"] for d in x["decisions"]}
            return None
        return hybrid.run(M, X, config, ask)
    return llm.run(M, config, lambda b, reg, err: judge.ask(prompts_v2.LLM_SYSTEM, prompts_v2.llm_user(b, reg, err),
                                                           prompts_v2.LLM_SCHEMA))


def check_checkpoint(checkpoint: str, variant: str) -> None:
    metadata = json.loads((Path(checkpoint) / "metadata.json").read_text())
    if variant != metadata["variant"] or encoder.fingerprint(checkpoint) != metadata["checkpoint"]:
        raise SystemExit("checkpoint fingerprint or configured text variant does not match training metadata")

