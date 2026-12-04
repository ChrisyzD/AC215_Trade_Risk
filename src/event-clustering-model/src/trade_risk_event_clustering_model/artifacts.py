"""Export a completed checkpoint as a new immutable serving artifact; never modify training inputs or source weights."""

import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from trade_risk_event_clustering import encoder, inference, registry
from trade_risk_event_clustering_model import io


def export(checkpoint: Path, out: Path, model_version: str, method="bge-finetuned") -> dict:
    registry.slug(model_version)
    if registry.method(method).encoder != "checkpoint":
        raise ValueError("model export requires a fine-tuned method")
    checkpoint, out = Path(checkpoint), Path(out)
    if out.exists():
        raise ValueError(f"artifact already exists: {out}")
    if not (checkpoint / "metadata.json").is_file() or not (checkpoint / "modules.json").is_file():
        raise registry.Unavailable("no completed sentence-transformers checkpoint to export")
    if not any(p.is_file() and p.stat().st_size for pattern in ("*.safetensors", "pytorch_model.bin")
               for p in checkpoint.rglob(pattern)):
        raise registry.Unavailable("checkpoint weights are unavailable")
    metadata = json.loads((checkpoint / "metadata.json").read_text())
    variant = metadata["variant"]
    inference.check_checkpoint(str(checkpoint), variant)
    cfg = registry.default_config(method)
    cfg["model_version"] = model_version
    cfg["encoder"] |= {"checkpoint": "encoder", "variant": variant}
    selected = checkpoint / "finetuned_bge.json"
    if selected.exists():
        chosen = json.loads(selected.read_text())
        cfg["clustering"] |= {k: v for k, v in chosen.items() if k in cfg["clustering"]}
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".model-export-", dir=out.parent) as tmp:
        root = Path(tmp) / "artifact"
        shutil.copytree(checkpoint, root / "encoder")
        metadata["model_version"] = model_version
        (root / "encoder/metadata.json").write_text(json.dumps(metadata, indent=2))
        (root / "serving.json").write_text(json.dumps(cfg, indent=2))
        report = {"schema": "event-clustering-model-artifact-v1", "model_version": model_version,
                  "method": registry.method(method).name, "encoder_fingerprint": encoder.fingerprint(str(root / "encoder")),
                  "training_metadata": metadata, "source_sha256": io.source_sha256(),
                  "files": {str(p.relative_to(root)): io.sha256(p) for p in sorted(root.rglob('*')) if p.is_file()}}
        (root / "manifest.json").write_text(json.dumps(report, indent=2))
        root.rename(out)
    return report
