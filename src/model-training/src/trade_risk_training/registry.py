"""The model registry: gs://<bucket>/models/student/.

    runs/<run_id>/    a registered run's bundle, run.json and metrics_val.json, copied once and never changed
    CURRENT.json      the run that serving builds from: run_id, kind, recall at the budget, uri, registered_at

A run enters only through the gate written before any student result (data-processor experiments/student/README.md):
recall under the 12% budget on the validation week at least GATE_RECALL, and not below the run registered now.
CURRENT.json is replaced with a generation precondition, so two registrations at once cannot both win.
"""

from datetime import datetime, timezone

from trade_risk_training import config, storage

GATE_RECALL = 0.90


def current() -> tuple[dict | None, int | None]:
    uri = storage.join(config.registry_uri(), "CURRENT.json")
    if not storage.exists(uri):
        return None, 0 if storage.is_gcs(uri) else None
    return storage.read_json(uri), storage.generation(uri)


def gate(metrics_val: dict, now: dict | None) -> tuple[bool, str]:
    r = metrics_val["student"]["recall"]
    if metrics_val["student"]["budget"] != config.BUDGET:
        return False, f"metrics are at budget {metrics_val['student']['budget']}, the gate reads {config.BUDGET}"
    if r < GATE_RECALL:
        return False, f"recall at {config.BUDGET:.0%} is {r:.4f} < {GATE_RECALL}"
    if now is not None and r < now["recall"]:
        return False, f"recall {r:.4f} is below the registered {now['run_id']}'s {now['recall']:.4f}"
    return True, f"recall at {config.BUDGET:.0%} {r:.4f} >= {GATE_RECALL}" + (
        f" and >= the registered {now['run_id']}'s {now['recall']:.4f}" if now else "")


def register(run_uri: str) -> dict:
    """Copy a run into the registry and select it, if it passes the gate. Returns what happened and why."""
    info = storage.read_json(storage.join(run_uri, "run.json"))
    m = storage.read_json(storage.join(run_uri, "metrics_val.json"))
    now, gen = current()
    ok, why = gate(m, now)
    out = {"run_id": info["run_id"], "registered": ok, "reason": why, "previous": now["run_id"] if now else None}
    if not ok:
        return out
    dest = storage.join(config.registry_uri(), "runs", info["run_id"])
    files = ["run.json", "metrics_val.json", *[f"bundle/{n}" for n in bundle_files(info["kind"])]]
    for f in files:
        target = storage.join(dest, f)
        if not storage.exists(target):
            storage.write_bytes(target, storage.read_bytes(storage.join(run_uri, f)))
    cur = {"run_id": info["run_id"], "kind": info["kind"], "uri": dest, "recall": m["student"]["recall"],
           "budget": config.BUDGET, "threshold": storage.read_json(storage.join(dest, "bundle/metadata.json"))["threshold"],
           "snapshot": info["snapshot"], "code_version": info["environment"].get("code_version"),
           "registered_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    storage.write_json(storage.join(config.registry_uri(), "CURRENT.json"), cur, create_only=False,
                       if_generation_match=gen)
    return out | {"current": cur}


def bundle_files(kind: str) -> list[str]:
    if kind == "tfidf":
        return ["metadata.json", "model.joblib"]
    return ["metadata.json", "student.json", "check.json", "model.onnx", "tokenizer.json", "tokenizer_config.json",
            "special_tokens_map.json", "vocab.txt"]
