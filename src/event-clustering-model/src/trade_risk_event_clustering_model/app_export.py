"""Export the versioned mention-level assignment contract for a local app overlay."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from trade_risk_event_clustering import encoder
from trade_risk_event_clustering_model import evaluate, io


def export(root: Path, run_home: Path, out: Path) -> dict:
    run, manifest = io.current(run_home)
    mentions, links = io.mentions(root, manifest["partition"])
    if any(manifest.get(k) != links[k] for k in ("mentions_run", "mention_ids_sha256")):
        raise SystemExit("assignment manifest does not match the frozen mention population")
    frozen_run, _ = io.current(root / "mentions")
    evidence = pd.read_parquet(frozen_run / "mentions.parquet",
                               columns=["mention_id", "chunk_ids", "extraction"]).set_index("mention_id")
    assignments = pd.read_parquet(run / "assignments.parquet")
    labels = evaluate.table(zip(assignments["mention_id"], assignments["cluster_id"]), "predictions")
    evaluate.gate(labels, labels, [m["mention_id"] for m in mentions])
    cfg_hash = hashlib.sha256(json.dumps(manifest["config"], sort_keys=True).encode()).hexdigest()
    checkpoint = manifest.get("checkpoint")
    judge = manifest.get("judge_model") or {}
    method = manifest["method"]
    source = "llm" if method == "llm" else "hybrid" if method.endswith("_hybrid") else "embedding"
    model_name = judge.get("model") if method == "llm" else encoder.BASE["name"]
    output = defaultdict(list)
    earliest = {}
    for m in sorted(mentions, key=lambda row: (row["crawl_time"], row["article_id"], row["mention_index"])):
        mid, event = m["mention_id"], labels[m["mention_id"]]
        if not m["gkg_record_id"] or not m["day"].isdigit() or len(m["day"]) != 8:
            raise SystemExit(f"missing app join keys for {mid}")
        fingerprint = hashlib.sha256(earliest.setdefault(event, mid).encode()).hexdigest()[:12]
        output[m["day"]].append({
            "run_id": manifest["run_id"], "extraction_run_id": links["extractions"][evidence.at[mid, "extraction"]]["run_id"],
            "model_mention_id": mid, "article_id": m["article_id"], "story_id": m["gkg_record_id"],
            "canonical_event_id": event, "event_key": f"ev-{fingerprint}",
            "supporting_chunk_ids": list(evidence.at[mid, "chunk_ids"]),
            "method": method, "decision_source": source, "model_name": model_name,
            "model_version": checkpoint or judge.get("model"), "prompt_version": manifest.get("prompt_version"),
            "config_fingerprint": cfg_hash, "confidence": None, "decided_at_stream_time": m["crawl_time"],
        })
    if out.exists():
        raise SystemExit(f"output already exists: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".app-export-", dir=out.parent) as tmp:
        folder = Path(tmp) / "clusters"
        folder.mkdir()
        files = {}
        for day, rows in sorted(output.items()):
            file = folder / f"{day}.jsonl"
            file.write_text("".join(json.dumps(row) + "\n" for row in rows))
            files[file.name] = {"rows": len(rows), "sha256": io.sha256(file)}
        report = {"assignments_run": manifest["run_id"], "method": manifest["method"],
                  "partition": manifest["partition"], "mentions": len(mentions), "outputs": files,
                  "source_manifest_sha256": io.sha256(run / "manifest.json")}
        (folder / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
        folder.rename(out)
    return report
