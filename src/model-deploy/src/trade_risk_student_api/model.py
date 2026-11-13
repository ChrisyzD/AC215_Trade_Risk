"""The student bundle: ONNX model, tokenizer, metadata. Loaded once at start, checked, then shared.

The bundle is a Model Registry version's files (gs://trade-risk-ml/models/student/runs/<run>/bundle), downloaded at
start-up (bundle.py), so a Cloud Run revision always serves one known version. At start the API scores the texts in
the bundle's check.json and refuses to start if its numbers differ from what training wrote: tokenizer, ONNX Runtime
and the arithmetic here must reproduce the trained student.
"""

import json
import os
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from trade_risk_student_api import text

CATEGORIES = ("policy", "disruption", "none")
CHECK_TOL = 1e-4


class BundleError(RuntimeError):
    pass


def outputs(z: np.ndarray) -> dict:
    """Logits (n x 4: policy, disruption, none, trade effect) -> probabilities and the v2_mean-style score."""
    z = np.asarray(z, dtype=np.float64)
    e = np.exp(z[:, :3] - z[:, :3].max(1, keepdims=True))
    p = e / e.sum(1, keepdims=True)
    te = 1.0 / (1.0 + np.exp(-z[:, 3]))
    out = {f"p_{c}": p[:, i] for i, c in enumerate(CATEGORIES)}
    return out | {"trade_effect": te, "score": ((1.0 - out["p_none"]) + te) / 2.0}


class Student:
    def __init__(self, bundle_dir):
        d = Path(bundle_dir)
        try:
            self.meta = json.loads((d / "metadata.json").read_text())
            self.spec = json.loads((d / "student.json").read_text())
            check = json.loads((d / "check.json").read_text())
        except FileNotFoundError as e:
            raise BundleError(f"incomplete bundle in {d}: {e.filename} is missing") from e
        if self.meta.get("kind") != "minilm":
            raise BundleError(f"this API serves ONNX students; the bundle is a {self.meta.get('kind')!r}")
        if self.meta.get("text_version") != text.TEXT_VERSION:
            raise BundleError(f"the bundle was trained on text version {self.meta.get('text_version')}, "
                              f"this API renders version {text.TEXT_VERSION}")
        self.tok = Tokenizer.from_file(str(d / "tokenizer.json"))
        self.tok.enable_truncation(max_length=int(self.spec["max_len"]))
        self.tok.no_padding()
        so = ort.SessionOptions()
        so.intra_op_num_threads = int(os.environ.get("STUDENT_THREADS", "1"))
        self.sess = ort.InferenceSession(str(d / "model.onnx"), so, providers=["CPUExecutionProvider"])
        self.inputs = [i.name for i in self.sess.get_inputs()]
        self.threshold = float(self.meta["threshold"])
        val = d / "metrics_val.json"
        self.validation = json.loads(val.read_text()) if val.exists() else None
        got = self.score(check["texts"])
        diff = max(float(np.abs(got[k] - np.asarray(check[k])).max()) for k in ("score", "p_none", "trade_effect"))
        if diff > CHECK_TOL:
            raise BundleError(f"the bundle's check texts score {diff:.2e} away from training's numbers")
        self.check = {"texts": len(check["texts"]), "max_abs_diff": diff}

    @property
    def run_id(self) -> str:
        return self.meta["run_id"]

    def score(self, texts: list[str], batch: int = 64) -> dict:
        """Score rendered texts: probabilities, trade effect and score per text, in order."""
        logits = np.empty((len(texts), 4), dtype=np.float32)
        for b in range(0, len(texts), batch):
            enc = self.tok.encode_batch(texts[b:b + batch])
            n = max(len(e.ids) for e in enc)
            feed = {}
            for name, attr in (("input_ids", "ids"), ("attention_mask", "attention_mask"), ("token_type_ids", "type_ids")):
                a = np.zeros((len(enc), n), dtype=np.int64)
                for j, e in enumerate(enc):
                    v = getattr(e, attr)
                    a[j, :len(v)] = v
                feed[name] = a
            logits[b:b + batch] = self.sess.run(["logits"], {k: feed[k] for k in self.inputs})[0]
        return outputs(logits)

    def score_articles(self, articles: list[dict]) -> list[dict]:
        texts = [text.render(a.get("title"), a.get("source"), text.slug(a.get("url")), a.get("locations"),
                             a.get("organizations")) for a in articles]
        out = self.score(texts)
        res = []
        for i in range(len(texts)):
            s = float(out["score"][i])
            probs = {c: float(out[f"p_{c}"][i]) for c in CATEGORIES}
            res.append({"score": s, "kept": s >= self.threshold, "category": max(probs, key=probs.get),
                        **{f"p_{c}": v for c, v in probs.items()}, "trade_effect": float(out["trade_effect"][i])})
        return res
