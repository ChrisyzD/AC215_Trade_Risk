"""Score a split of a snapshot with a run's bundle, the way serving does (src/model-deploy).

MiniLM goes through ONNX Runtime and the bundle's own tokenizer, after the bundle's check: the texts in check.json must
score as training's ONNX scored them. TF-IDF goes through its joblib model. The final student scores the test week
this way, once (data-processor experiments/student): the numbers are those of the artifact the API serves.

    uv run student predict --run gs://trade-risk-ml/runs/<id> --snapshot <test snapshot> --split test --out p.parquet
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_training import config, registry, snapshot, storage, text
from trade_risk_training.train import PRED_COLUMNS
from trade_risk_training.transformer import outputs

CHECK_TOL = 1e-4          # the API's start-up check uses the same tolerance


class OnnxStudent:
    """A MiniLM bundle loaded as the API loads it: tokenizer.json, model.onnx, student.json; checked on check.json."""

    def __init__(self, bundle: Path, batch: int = 256):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        b = Path(bundle)
        if not (b / "check.json").exists():
            raise SystemExit(f"{b} has no check.json: a bundle that cannot be checked is not used")
        self.spec = json.loads((b / "student.json").read_text())
        self.tok = Tokenizer.from_file(str(b / "tokenizer.json"))
        self.tok.enable_truncation(max_length=int(self.spec["max_len"]))
        self.tok.no_padding()
        self.sess = ort.InferenceSession(str(b / "model.onnx"), providers=["CPUExecutionProvider"])
        self.inputs = [i.name for i in self.sess.get_inputs()]
        self.batch = batch
        check = json.loads((b / "check.json").read_text())
        got = self.predict(check["texts"])
        self.check = max(float(np.abs(got[k] - np.asarray(check[k])).max()) for k in ("score", "p_none", "trade_effect"))
        if self.check > CHECK_TOL:
            raise SystemExit(f"the bundle's check texts score {self.check:.2e} away from training's numbers")

    def predict(self, texts: list[str]) -> dict:
        texts = list(texts)
        order = np.argsort([len(t) for t in texts], kind="stable")      # similar lengths together: less padding
        logits = np.empty((len(texts), 4), dtype=np.float32)
        for start in range(0, len(texts), self.batch):
            idx = order[start:start + self.batch]
            enc = self.tok.encode_batch([texts[i] for i in idx])
            n = max(len(e.ids) for e in enc)
            feed = {}
            for name, attr in (("input_ids", "ids"), ("attention_mask", "attention_mask"), ("token_type_ids", "type_ids")):
                a = np.zeros((len(enc), n), dtype=np.int64)
                for j, e in enumerate(enc):
                    v = getattr(e, attr)
                    a[j, :len(v)] = v
                feed[name] = a
            logits[idx] = self.sess.run(["logits"], {k: feed[k] for k in self.inputs})[0]
        return outputs(logits)


def load_bundle(bundle: Path):
    """(metadata, model) of a bundle folder."""
    meta = json.loads((Path(bundle) / "metadata.json").read_text())
    if meta["kind"] == "tfidf":
        from trade_risk_training.tfidf import TfidfStudent
        return meta, TfidfStudent.load(bundle)
    return meta, OnnxStudent(bundle)


def fetch_bundle(run_uri: str) -> Path:
    """A run's bundle as a local folder (downloaded by name when the run is in GCS)."""
    if not storage.is_gcs(run_uri):
        return Path(run_uri) / "bundle"
    info = storage.read_json(storage.join(run_uri, "run.json"))
    local = Path(config.CACHE_DIR) / "bundles" / info["run_id"]
    for name in registry.bundle_files(info["kind"]):
        storage.fetch(storage.join(run_uri, "bundle", name), local / name)
    return local


def predict(run_uri: str, snapshot_uri: str, split: str, out: str) -> dict:
    """Score every row of `split` in the snapshot with the run's bundle; write week, row_id, score, the category
    probabilities and P(trade effect) to `out` (a local parquet, never replaced). Returns what was done."""
    out = Path(out)
    if out.exists():
        raise SystemExit(f"{out} exists; predictions are never replaced")
    info = storage.read_json(storage.join(run_uri, "run.json"))
    meta, model = load_bundle(fetch_bundle(run_uri))
    snap = snapshot.load(snapshot_uri)
    A = snap.articles[snap.articles["split"] == split]
    if A.empty:
        raise SystemExit(f"snapshot {snap.id} has no {split} rows")
    pred = pd.DataFrame(model.predict(text.render_rows(A)))
    pred.insert(0, "row_id", A["row_id"].to_numpy())
    pred.insert(0, "week", A["week"].to_numpy())
    pred = pred[PRED_COLUMNS]
    out.parent.mkdir(parents=True, exist_ok=True)
    pred.to_parquet(out, index=False)
    return {"run_id": info["run_id"], "kind": info["kind"], "snapshot": snap.id, "split": split,
            "weeks": snap.weeks(split), "rows": len(pred), "out": str(out),
            "check_max_abs_diff": getattr(model, "check", None), "threshold": meta["threshold"],
            "kept_share_of_rows_at_threshold": float((pred["score"] >= meta["threshold"]).mean())}
