"""Public serving methods/configuration; algorithms live only in inference/methods, never in this registry."""

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from trade_risk_event_clustering import encoder, inference
from trade_risk_event_clustering.judge import MODEL, PRICE, DEEPSEEK

SCHEMA = "event-clustering-method-v1"


@dataclass(frozen=True)
class Method:
    name: str
    algorithm: str
    encoder: str | None
    llm: bool


METHODS = {
    m.name: m for m in (
        Method("bge-pretrained", "bge", "pretrained", False),
        Method("bge-finetuned", "finetuned_bge", "checkpoint", False),
        Method("full-llm", "llm_batch", None, True),
        Method("hybrid-pretrained", "bge_cluster_hybrid", "pretrained", True),
        Method("hybrid-finetuned", "finetuned_bge_cluster_hybrid", "checkpoint", True),
    )
}
ALIASES = {"bge": "bge-pretrained", "finetuned_bge": "bge-finetuned", "llm_batch": "full-llm",
           "bge_cluster_hybrid": "hybrid-pretrained", "finetuned_bge_cluster_hybrid": "hybrid-finetuned"}
CONFIGS = Path(__file__).resolve().parents[2] / "configs/production"


class Unavailable(ValueError):
    pass


def method(name: str) -> Method:
    key = ALIASES.get(name, name)
    if key not in METHODS:
        raise ValueError(f"unknown production method {name!r}; choose {', '.join(METHODS)}")
    return METHODS[key]


def default_config(name: str) -> dict:
    return json.loads((CONFIGS / f"{method(name).name}.json").read_text())


def slug(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,127}", value):
        raise ValueError("model_version must be a nonempty path-safe version identifier")
    return value


def resolve(name: str, path: Path | None = None, *, checkpoint=None, model_version=None, seed=None) -> dict:
    """Resolve one configuration without loading weights or a provider client; missing checkpoints are explicit."""
    spec = method(name)
    base = default_config(spec.name)
    raw = json.loads(Path(path).read_text()) if path else base
    if not isinstance(raw, dict):
        raise ValueError("method configuration must be a JSON object")
    if "schema" in raw:
        if raw["schema"] != SCHEMA or method(raw.get("method", spec.name)).name != spec.name:
            raise ValueError("configuration schema or method does not match --method")
        unknown = set(raw) - {"schema", "method", "model_version", "encoder", "clustering", "llm"}
        if unknown:
            raise ValueError(f"unknown method configuration fields: {sorted(unknown)}")
        cfg = {**base, **raw}
    else:
        # Compatibility with the previously accepted flat Policy BGE/method configs. Defaults do not retune them.
        cfg = {**base, "clustering": dict(raw)}
        if spec.encoder:
            cfg["encoder"] = {**base["encoder"], "variant": raw.get("variant", "desc")}
        if spec.llm and "max_output_tokens" in raw:
            cfg["llm"] = {**base["llm"], "max_output_tokens": raw["max_output_tokens"]}
    cfg["method"] = spec.name
    cfg["encoder"] = dict(cfg["encoder"]) if cfg.get("encoder") else None
    cfg["llm"] = dict(cfg["llm"]) if cfg.get("llm") else None
    if model_version is not None:
        cfg["model_version"] = slug(model_version)
    if spec.encoder:
        e = cfg["encoder"]
        if e is None or e.get("kind") != spec.encoder:
            raise ValueError(f"{spec.name} requires encoder kind {spec.encoder}")
        if unknown := set(e) - {"kind", "name", "revision", "variant", "checkpoint", "fingerprint"}:
            raise ValueError(f"unknown encoder fields: {sorted(unknown)}")
        expected_fingerprint = e.get("fingerprint")
        if e.get("variant", "desc") not in encoder.VARIANTS:
            raise ValueError("unknown encoder text variant")
        if checkpoint is not None:
            if spec.encoder != "checkpoint":
                raise ValueError("--checkpoint is only accepted by fine-tuned methods")
            e["checkpoint"] = str(checkpoint)
        if spec.encoder == "checkpoint":
            cp = Path(e["checkpoint"]) if e.get("checkpoint") else None
            if cp and not cp.is_absolute() and path and checkpoint is None:
                cp = Path(path).resolve().parent / cp
                e["checkpoint"] = str(cp)
            if cp is None or not cp.is_dir() or not (cp / "metadata.json").is_file():
                raise Unavailable(f"{spec.name}: unavailable; no completed checkpoint with metadata.json")
            if not (cp / "modules.json").is_file() or not any(
                    p.is_file() and p.stat().st_size for pattern in ("*.safetensors", "pytorch_model.bin") for p in cp.rglob(pattern)):
                raise Unavailable(f"{spec.name}: unavailable; encoder weights or modules.json are missing")
            metadata = json.loads((cp / "metadata.json").read_text())
            inference.check_checkpoint(str(cp), e.get("variant", "desc"))
            declared = metadata.get("model_version")
            if cfg.get("model_version") == "unavailable" and declared:
                cfg["model_version"] = declared
            if cfg.get("model_version") == "unavailable":
                raise Unavailable("a checkpoint needs an explicit exported model_version or --model-version")
            if declared and declared != cfg["model_version"]:
                raise ValueError("checkpoint model_version does not match configuration")
            e["fingerprint"] = encoder.fingerprint(str(cp))
        else:
            if not e.get("name") or not e.get("revision"):
                raise ValueError("pretrained weights require an explicit name and revision")
            e["fingerprint"] = f"{e['name']}@{e['revision']}"
        if expected_fingerprint and expected_fingerprint != e["fingerprint"]:
            raise ValueError("encoder fingerprint does not match configuration")
    elif cfg["encoder"] is not None or checkpoint is not None:
        raise ValueError("full-llm does not use an encoder/checkpoint")
    if spec.llm:
        llm = cfg["llm"]
        if not llm or llm.get("provider") not in ("gemini", "deepseek") or not llm.get("model"):
            raise ValueError("LLM configuration requires provider and model")
        if unknown := set(llm) - {"provider", "model", "version", "prompt_version", "thinking_level", "reasoning_effort",
                                  "max_output_tokens", "seed", "location", "price"}:
            raise ValueError(f"unknown LLM fields: {sorted(unknown)}")
        if not isinstance(llm.get("version"), str) or not llm["version"].strip():
            raise ValueError("LLM version must be explicit")
        if llm["model"] not in (MODEL["model"], DEEPSEEK["model"]) and "price" not in llm:
            raise ValueError("a custom LLM requires explicit input/output USD prices per million tokens")
        if "price" in llm and (not isinstance(llm["price"], dict) or set(llm["price"]) != {"input", "output"} or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0
                for v in llm["price"].values())):
            raise ValueError("LLM prices must be finite nonnegative input/output USD per million tokens")
        if llm.get("prompt_version") != "batch-cluster-v1":
            raise ValueError("only the existing batch-cluster-v1 prompt is supported")
        if seed is not None:
            llm["seed"] = seed
        if not isinstance(llm.get("seed"), int) or not isinstance(llm.get("max_output_tokens"), int) or llm["max_output_tokens"] <= 0:
            raise ValueError("LLM seed/max_output_tokens are invalid")
    elif cfg["llm"] is not None:
        raise ValueError("BGE-only methods do not use LLM configuration")
    c = cfg["clustering"]
    if not isinstance(c, dict):
        raise ValueError("clustering configuration must be an object")
    if spec.encoder:
        if c.get("algorithm") not in ("online_best", "online_mean", "average") or not isinstance(c.get("same_article"), bool):
            raise ValueError("clustering requires a supported algorithm and boolean same_article")
        threshold = c.get("threshold")
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not -1 <= threshold <= 1:
            raise ValueError("clustering threshold must be finite and between -1 and 1")
    if spec.name.startswith("hybrid") and not (-1 <= c.get("reject_lo", 0.70) < c.get("accept_hi", 0.85) <= 1):
        raise ValueError("Hybrid routing thresholds must satisfy reject_lo < accept_hi")
    for key in ("k", "batch", "reconcile_window", "workers", "evidence_chars", "member_chars"):
        if key in c and (isinstance(c[key], bool) or not isinstance(c[key], int) or c[key] <= 0):
            raise ValueError(f"{key} must be a positive integer")
    slug(cfg.get("model_version"))
    return cfg


def algorithm_config(cfg: dict) -> dict:
    spec = method(cfg["method"])
    out = {**inference.DEFAULTS.get(spec.algorithm, {}), **cfg["clustering"]}
    if cfg["encoder"]:
        out["variant"] = cfg["encoder"].get("variant", "desc")
    if cfg["llm"]:
        out["max_output_tokens"] = cfg["llm"]["max_output_tokens"]
    return out


def load_encoder(cfg: dict):
    e = cfg["encoder"]
    if e["kind"] == "checkpoint":
        return encoder.load(e["checkpoint"])
    if (e["name"], e["revision"]) == (encoder.BASE["name"], encoder.BASE["revision"]):
        return encoder.load()  # exactly the previously verified path
    return encoder.load(model_name=e["name"], revision=e["revision"])


def judge_model(cfg: dict) -> dict:
    llm = cfg["llm"]
    out = {k: llm[k] for k in ("model", "thinking_level", "reasoning_effort", "max_output_tokens", "seed", "location") if k in llm}
    if "price" in llm and not (llm["model"] == MODEL["model"] and llm["price"] == PRICE):
        out["price"] = llm["price"]
    return out


def catalog() -> list[dict]:
    out = []
    for name, spec in METHODS.items():
        try:
            cfg = resolve(name)
            out.append({"method": name, "status": "configured", "model_version": cfg["model_version"],
                        "requires_llm_cache_or_explicit_live": spec.llm})
        except Unavailable as exc:
            out.append({"method": name, "status": "unavailable", "reason": str(exc)})
    return out
