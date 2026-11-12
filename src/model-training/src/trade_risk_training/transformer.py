"""The transformer student: MiniLM fine-tuned on Jev's answers, exported to ONNX for serving.

Encoder `microsoft/MiniLM-L12-H384-uncased` (33M parameters), mean-pooled, and one linear head with four outputs: the
three category logits (policy, disruption, none) and the trade-effect logit. The loss is the cross-entropy to Jev's
category distribution plus the binary cross-entropy to its P(trade effect): soft labels, as in the TF-IDF baseline.

Runs on one GPU with fp16 (a T4 on Vertex AI, or this machine's card); on CPU only for tests. Every epoch ends with
the validation loss on the evaluation week's Jev-answered rows and a checkpoint uploaded to the run's folder, so a
preempted Spot job resumes where it stopped when Vertex AI restarts it; the best epoch's weights are kept. Works with
the torch of Vertex AI's prebuilt container (2.4) and with recent ones.
"""

import copy
import inspect
import io
import json
import math
import os
import random
import time
from pathlib import Path

import numpy as np

from trade_risk_training import config, storage
from trade_risk_training.snapshot import score, targets
from trade_risk_training.text import render_rows

PARAMS = {"base": "microsoft/MiniLM-L12-H384-uncased", "max_len": 64, "batch_size": 128, "epochs": 3, "lr": 5e-5,
          "weight_decay": 0.01, "warmup": 0.06, "dropout": 0.1, "fp16": True, "log_every": 50, "eval_batch": 512}
N_OUT = len(config.CATEGORIES) + 1        # three category logits, then the trade-effect logit


def _torch():
    import torch
    return torch


def build_net(base: str, dropout: float, pretrained: bool = True, enc_config=None):
    torch = _torch()
    from transformers import AutoConfig, AutoModel

    class Student(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.enc = (AutoModel.from_pretrained(base) if pretrained
                        else AutoModel.from_config(enc_config or AutoConfig.from_pretrained(base)))
            self.drop = torch.nn.Dropout(dropout)
            self.head = torch.nn.Linear(self.enc.config.hidden_size, N_OUT)

        def forward(self, input_ids, attention_mask, token_type_ids):
            h = self.enc(input_ids=input_ids, attention_mask=attention_mask,
                         token_type_ids=token_type_ids).last_hidden_state
            m = attention_mask.unsqueeze(-1).to(h.dtype)
            pooled = (h * m).sum(1) / m.sum(1).clamp(min=1.0)
            return self.head(self.drop(pooled))

    return Student()


def loss_fn(z, P, te):
    torch = _torch()
    ce = -(P * torch.log_softmax(z[:, :3].float(), dim=1)).sum(1).mean()
    bce = torch.nn.functional.binary_cross_entropy_with_logits(z[:, 3].float(), te)
    return ce + bce, ce, bce


def outputs(z: np.ndarray) -> dict:
    """Logits (n x 4) -> the student's probabilities and score, as the teacher's columns."""
    z = np.asarray(z, dtype=np.float64)
    e = np.exp(z[:, :3] - z[:, :3].max(1, keepdims=True))
    p = e / e.sum(1, keepdims=True)
    te = 1.0 / (1.0 + np.exp(-z[:, 3]))
    out = {f"p_{c}": p[:, i] for i, c in enumerate(config.CATEGORIES)}
    return out | {"trade_effect": te, "score": score(out["p_none"], te)}


def gpu_report() -> dict:
    """What the process can see of a GPU, printed at the start of training (and the reason a GPU job stops)."""
    import glob
    import os
    torch = _torch()
    rep = {"cuda_available": torch.cuda.is_available(), "torch": torch.__version__, "cuda_build": torch.version.cuda,
           "device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
           "dev_nvidia": sorted(glob.glob("/dev/nvidia*"))[:4], "ld_library_path": os.environ.get("LD_LIBRARY_PATH"),
           "libcuda": sorted(glob.glob("/usr/local/nvidia/lib64/libcuda.so*") + glob.glob("/usr/lib/x86_64-linux-gnu/libcuda.so*"))[:3]}
    if not rep["cuda_available"]:
        try:
            torch.cuda.init()
        except Exception as e:          # the reason CUDA is not there (no driver, driver too old, no device)
            rep["cuda_error"] = str(e)[:300]
    return rep


class TransformerStudent:
    kind = "minilm"

    def __init__(self, **params):
        self.params = {**PARAMS, **params}
        self.tok = None
        self.net = None

    # ----- data -------------------------------------------------------------------------------------------------
    def _tokenizer(self):
        if self.tok is None:
            from transformers import AutoTokenizer
            self.tok = AutoTokenizer.from_pretrained(self.params["base"], use_fast=True)
        return self.tok

    def _encode(self, texts: list[str]) -> dict:
        enc = self._tokenizer()(texts, truncation=True, max_length=int(self.params["max_len"]), padding=False)
        return {k: enc[k] for k in ("input_ids", "attention_mask", "token_type_ids")}

    @staticmethod
    def _batch(enc: dict, idx, device):
        torch = _torch()
        n = max(len(enc["input_ids"][i]) for i in idx)
        out = {}
        for k in ("input_ids", "attention_mask", "token_type_ids"):
            a = np.zeros((len(idx), n), dtype=np.int64)
            for j, i in enumerate(idx):
                v = enc[k][i]
                a[j, :len(v)] = v
            out[k] = torch.from_numpy(a).to(device)
        return out

    def _device(self):
        torch = _torch()
        return torch.device("cuda" if torch.cuda.is_available() else "cpu")

    # ----- training ---------------------------------------------------------------------------------------------
    def fit(self, texts, P, te, run=None, work=None, run_uri=None, val=None):
        torch = _torch()
        p = self.params
        random.seed(config.SEED)
        np.random.seed(config.SEED)
        torch.manual_seed(config.SEED)
        rep = gpu_report()
        print(json.dumps({"gpu": rep}), flush=True)
        if os.environ.get("STUDENT_REQUIRE_GPU") == "1" and not rep["cuda_available"]:
            raise SystemExit(f"this job needs a GPU and none is visible: {rep}")
        dev = self._device()
        amp = bool(p["fp16"]) and dev.type == "cuda"
        enc = self._encode(texts)
        P_t = torch.tensor(np.asarray(P), dtype=torch.float32)
        te_t = torch.tensor(np.asarray(te), dtype=torch.float32)
        if val is not None:
            V = val[val["score"].notna()]
            venc = self._encode(render_rows(V))
            vP, vte = targets(V)
        if self.net is None:
            self.net = build_net(p["base"], p["dropout"])
        self.net.to(dev)
        no_decay = ("bias", "LayerNorm.weight", "layer_norm")
        groups = [{"params": [w for n, w in self.net.named_parameters() if not any(x in n for x in no_decay)],
                   "weight_decay": p["weight_decay"]},
                  {"params": [w for n, w in self.net.named_parameters() if any(x in n for x in no_decay)],
                   "weight_decay": 0.0}]
        opt = torch.optim.AdamW(groups, lr=p["lr"])
        steps_per_epoch = math.ceil(len(texts) / p["batch_size"])
        total = steps_per_epoch * p["epochs"]
        warm = int(total * p["warmup"])
        sched = torch.optim.lr_scheduler.LambdaLR(
            opt, lambda s: (s + 1) / max(warm, 1) if s < warm else max(0.0, (total - s) / max(total - warm, 1)))
        scaler = torch.amp.GradScaler("cuda", enabled=amp)
        state = {"epoch": 0, "step": 0, "best_val": math.inf, "best": None, "history": []}
        ckpt_uri = storage.join(run_uri, "checkpoints", "last.pt") if run_uri else None
        if ckpt_uri and storage.exists(ckpt_uri):                  # a restarted (preempted) job: carry on
            ck = torch.load(io.BytesIO(storage.read_bytes(ckpt_uri)), map_location="cpu", weights_only=False)
            self.net.load_state_dict(ck["model"])
            opt.load_state_dict(ck["opt"])
            sched.load_state_dict(ck["sched"])
            scaler.load_state_dict(ck["scaler"])
            state = ck["state"]
            print(f"resumed from {ckpt_uri} after epoch {state['epoch']}", flush=True)
        rng = np.random.default_rng(config.SEED)
        orders = [rng.permutation(len(texts)) for _ in range(p["epochs"])]   # fixed per epoch, so a resume repeats it
        t0 = time.time()
        for epoch in range(state["epoch"], p["epochs"]):
            self.net.train()
            order = orders[epoch]
            for b in range(steps_per_epoch):
                idx = order[b * p["batch_size"]:(b + 1) * p["batch_size"]]
                batch = self._batch(enc, idx, dev)
                with torch.autocast(device_type=dev.type, dtype=torch.float16, enabled=amp):
                    z = self.net(**batch)
                loss, ce, bce = loss_fn(z, P_t[idx].to(dev), te_t[idx].to(dev))
                opt.zero_grad(set_to_none=True)
                scaler.scale(loss).backward()
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_(self.net.parameters(), 1.0)
                scaler.step(opt)
                scaler.update()
                sched.step()
                state["step"] += 1
                if run is not None and state["step"] % p["log_every"] == 0:
                    run.log({"train/loss": loss.item(), "train/category_ce": ce.item(), "train/trade_effect_bce": bce.item(),
                             "train/lr": sched.get_last_lr()[0], "epoch": epoch + b / steps_per_epoch},
                            step=state["step"])
            entry = {"epoch": epoch + 1, "seconds": round(time.time() - t0, 1)}
            if val is not None:
                z = self._logits(venc)
                vloss, vce, vbce = loss_fn(torch.from_numpy(z), torch.tensor(vP, dtype=torch.float32),
                                           torch.tensor(vte, dtype=torch.float32))
                entry |= {"val_loss": vloss.item(), "val_category_ce": vce.item(), "val_trade_effect_bce": vbce.item()}
                if entry["val_loss"] < state["best_val"]:
                    state["best_val"] = entry["val_loss"]
                    state["best"] = {k: v.detach().cpu().clone() for k, v in self.net.state_dict().items()}
                    state["best_epoch"] = epoch + 1
            state["history"].append(entry)
            state["epoch"] = epoch + 1
            print(json.dumps(entry), flush=True)
            if run is not None:
                run.log({f"val/{k}": v for k, v in entry.items() if k.startswith("val_")} | {"epoch": epoch + 1},
                        step=state["step"])
            if ckpt_uri:
                buf = io.BytesIO()
                torch.save({"model": self.net.state_dict(), "opt": opt.state_dict(), "sched": sched.state_dict(),
                            "scaler": scaler.state_dict(), "state": state}, buf)
                storage.write_bytes(ckpt_uri, buf.getvalue(), create_only=False)
        if state.get("best") is not None:
            self.net.load_state_dict(state["best"])
        self.history = state["history"]
        self.params["best_epoch"] = state.get("best_epoch", p["epochs"])
        if run is not None:
            run.summary.update({"best_epoch": self.params["best_epoch"], "best_val_loss": state["best_val"]})
        return self

    # ----- inference ----------------------------------------------------------------------------------------------
    def _logits(self, enc: dict) -> np.ndarray:
        torch = _torch()
        dev = self._device()
        self.net.to(dev).eval()
        n = len(enc["input_ids"])
        order = np.argsort([len(x) for x in enc["input_ids"]])         # similar lengths together: less padding
        out = np.empty((n, N_OUT), dtype=np.float32)
        amp = bool(self.params["fp16"]) and dev.type == "cuda"
        with torch.no_grad():
            for b in range(0, n, int(self.params["eval_batch"])):
                idx = order[b:b + int(self.params["eval_batch"])]
                with torch.autocast(device_type=dev.type, dtype=torch.float16, enabled=amp):
                    z = self.net(**self._batch(enc, idx, dev))
                out[idx] = z.float().cpu().numpy()
        return out

    def predict(self, texts: list[str]) -> dict:
        return outputs(self._logits(self._encode(texts)))

    # ----- the bundle -----------------------------------------------------------------------------------------------
    def save(self, bundle: Path) -> None:
        """model.onnx (fp32, dynamic batch and length) and the tokenizer; checks ONNX against torch on real inputs."""
        torch = _torch()
        bundle = Path(bundle)
        net = copy.deepcopy(self.net).float().cpu().eval()
        sample = ["US raises tariffs on steel imports | reuters.com | us raises tariffs | China | WTO",
                  "Port strike halts shipping | example.com | port strike | Rotterdam, Netherlands | "] * 4
        batch = self._batch(self._encode(sample), list(range(len(sample))), torch.device("cpu"))
        names = ["input_ids", "attention_mask", "token_type_ids"]
        kw = {"dynamo": False} if "dynamo" in inspect.signature(torch.onnx.export).parameters else {}
        torch.onnx.export(net, tuple(batch[k] for k in names), str(bundle / "model.onnx"), input_names=names,
                          output_names=["logits"], opset_version=17, do_constant_folding=True,
                          dynamic_axes={**{k: {0: "batch", 1: "seq"} for k in names}, "logits": {0: "batch"}}, **kw)
        self._tokenizer().save_pretrained(str(bundle))
        other = ["Tariffs", "EU | ec.europa.eu | trade defence measures on imports of electric vehicles from china | "
                 "Brussels, Belgium, China, Germany | European Commission, World Trade Organization",
                 "Drought cuts Panama Canal transits | example.com | panama canal drought | Panama |",
                 "x | y | z | |", " ".join(["shipping"] * 80)]     # other lengths and batch size than the export's
        chk = check_onnx(bundle, net, self._encode(other))
        # what the bundle must give back wherever it is loaded: the serving API checks itself against it at start
        (bundle / "check.json").write_text(json.dumps({"texts": other, **chk.pop("onnx_outputs")}) + "\n")
        self.onnx_check = chk
        (bundle / "student.json").write_text(json.dumps(
            {"max_len": int(self.params["max_len"]), "pooling": "mean", "inputs": names, "output": "logits",
             "logits": [*config.CATEGORIES, "trade_effect"], "base": self.params["base"],
             "best_epoch": self.params.get("best_epoch"), "onnx_check": self.onnx_check}, indent=1) + "\n")


def check_onnx(bundle: Path, net, enc: dict, tol: float = 1e-4) -> dict:
    """ONNX Runtime and torch on the same inputs: the largest difference of any probability."""
    import onnxruntime as ort
    torch = _torch()
    idx = list(range(len(enc["input_ids"])))
    batch = TransformerStudent._batch(enc, idx, torch.device("cpu"))
    with torch.no_grad():
        zt = net(**batch).numpy()
    sess = ort.InferenceSession(str(Path(bundle) / "model.onnx"), providers=["CPUExecutionProvider"])
    zo = sess.run(["logits"], {k: v.numpy() for k, v in batch.items()})[0]
    a, b = outputs(zt), outputs(zo)
    diff = max(float(np.abs(a[k] - b[k]).max()) for k in a)
    if diff > tol:
        raise SystemExit(f"ONNX export differs from torch by {diff:.2e} (> {tol})")
    return {"rows": len(idx), "max_abs_diff": diff, "onnx_outputs": {k: v.tolist() for k, v in b.items()}}
