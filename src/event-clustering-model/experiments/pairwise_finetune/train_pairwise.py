"""Pairwise fine-tuning of BGE-small on the frozen `train-bge-v1` dataset (explicit pair labels; no event classes).

Why pairwise: the annotators' SAME_EVENT labels are not transitive (36 positive components, one holding 84% of the positive
pairs and 2,893 explicit hard negatives inside positive components). Positive connected components are therefore never used as
event classes. Every training example is one explicitly judged pair with its own label, and the loss never builds an implicit
negative: there are NO in-batch negatives, so no false negative can arise from an unjudged pair, and no transitive closure is
applied to positives.

Loss: weighted logistic on scaled cosine, logit = scale * (cos(a, b) - b0) with a learnable offset b0 initialised from the
pretrained model's train-pair cosines (train data only). Sampling: per epoch, positive groups are drawn with probability
proportional to size**group_power (event balancing), a pair is drawn inside the group, and the same number of explicit negatives
(hard and easy in their labelled proportion) is sampled.

Model selection: the epoch (0 = pretrained) with the best validation B3_F1_mean over the BGE clustering grid, jointly eligible
mentions of the two published Validation references (the existing selection rule). Ties keep the earlier epoch. Train and Validation
only: the Test partition and its reference are never opened.

    .venv/bin/python experiments/pairwise_finetune/train_pairwise.py --name primary --supervision direct_only \
        --balance constrained_event
"""
import argparse
import hashlib
import json
import os
import random
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_event_clustering import encoder
from trade_risk_event_clustering_model import evaluate, finetune, io, select, track
from trade_risk_event_clustering.methods import embedding

HERE = Path(os.environ.get("CLUSTERING_MODEL_WORK", "/work")) / "pairwise_finetune"
from trade_risk_event_clustering_model.paths import REPO
DATA = Path(os.environ.get("CLUSTERING_DATA_DIR", REPO / "data" / "dev"))
IDENT = DATA / "events" / "identity_v2"
DATASET = IDENT / "reference" / "v2" / "exports" / "train-bge-v1"
VAL_REFS = IDENT / "reference" / "v2" / "exports" / "validation-dual-v1"
USABLE = ("silver",)             # status of an eligible reference mention (validity != invalid); fixed before any model score
DEFAULTS = {"dataset_id": "train-bge-v1", "supervision": "direct_only", "balance": "constrained_event", "group_power": 0.5,
            "pos_per_epoch": 3000, "neg_per_pos": 1.0, "epochs": 4, "batch": 32, "lr": 2e-5, "warmup": 0.1, "scale": 20.0,
            "freeze_lower": True, "seed": 215, "variant": "desc", "weight_decay": 0.01, "max_grad_norm": 1.0}


def sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load_dataset() -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    run, man = io.current(DATASET)
    P, M = pd.read_parquet(run / "pairs.parquet"), pd.read_parquet(run / "mentions.parquet")
    assert set(M["split"]) == {"train"} and set(P["split"]) == {"train"}
    return P, M, {"run_id": man["run_id"], "manifest_sha256": sha(run / "manifest.json"),
                  "pairs_sha256": man["outputs"]["pairs.parquet"]["sha256"],
                  "mentions_sha256": man["outputs"]["mentions.parquet"]["sha256"],
                  "dataset_id": man["dataset_id"], "readiness": man["stats"]["readiness"]}


def select_examples(P: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """The filtering decisions, recorded with counts. Only explicit, included pair labels; missing is never a negative."""
    inc = P[P["include_default"]]
    log = {"eligible_pairs": len(inc)}
    if cfg["supervision"] == "direct_only":
        inc = inc[inc["provenance"] == "candidate_pass"]              # excludes closure_round and mixed provenance
    elif cfg["supervision"] != "direct_plus_closure":
        raise SystemExit("unknown supervision")
    log["after_supervision_filter"] = len(inc)
    pos = inc[(inc["training_category"] == "positive") & ~inc["same_article"]].copy()
    log["cross_article_positive_pairs_before_balance_filter"] = len(pos)
    if cfg["balance"] == "constrained_event":
        # a positive pair whose mentions are in different constrained events was blocked by another judged pair: dropped
        pos = pos[pos["same_event_cluster"]]
        pos["group"] = pos["event_id_a"]
    elif cfg["balance"] == "component":
        pos["group"] = pos["component_id"]
    else:
        raise SystemExit("unknown balance")
    neg = inc[inc["training_category"].isin(["hard_negative", "easy_negative"])]
    log |= {"positive_pairs": len(pos), "positive_groups": int(pos["group"].nunique()), "negative_pairs": len(neg),
            "negatives_by_category": {k: int(v) for k, v in Counter(neg["training_category"]).items()},
            "positive_group_sizes_top5": sorted(pos.groupby("group").size().tolist(), reverse=True)[:5],
            "negatives_inside_a_positive_component": int(neg["component_id"].notna().sum()),
            "negative_pairs_that_are_also_a_selected_positive": int(len({*zip(neg["mention_a"], neg["mention_b"])}
                                                                        & {*zip(pos["mention_a"], pos["mention_b"])}))}
    return pos, neg, log


class Sampler:
    def __init__(self, pos: pd.DataFrame, neg: pd.DataFrame, cfg: dict):
        self.cfg = cfg
        self.groups = {g: sorted(zip(d["mention_a"], d["mention_b"])) for g, d in pos.groupby("group")}
        self.names = sorted(self.groups)
        w = np.array([len(self.groups[g]) ** cfg["group_power"] for g in self.names], dtype=float)
        self.p = w / w.sum()
        self.neg = sorted(zip(neg["mention_a"], neg["mention_b"]))

    def epoch(self, e: int) -> list[tuple[str, str, int]]:
        rnd, rng = random.Random(self.cfg["seed"] + e), np.random.default_rng(self.cfg["seed"] + e)
        order = {g: rnd.sample(v, len(v)) for g, v in self.groups.items()}
        ptr = Counter()
        out = []
        for g in rng.choice(len(self.names), size=self.cfg["pos_per_epoch"], p=self.p):
            name = self.names[g]
            a, b = order[name][ptr[name] % len(order[name])]
            ptr[name] += 1
            out.append((a, b, 1) if rnd.random() < .5 else (b, a, 1))
        n_neg = min(len(self.neg), round(self.cfg["pos_per_epoch"] * self.cfg["neg_per_pos"]))
        out += [(a, b, 0) if rnd.random() < .5 else (b, a, 0) for a, b in rnd.sample(self.neg, n_neg)]
        rnd.shuffle(out)
        return out


def embed_ids(model, text_of: dict, ids: list[str]) -> np.ndarray:
    return model.encode([text_of[i] for i in ids], batch_size=64, normalize_embeddings=True, convert_to_numpy=True)


def pair_cosines(X: np.ndarray, pos: dict, ex: list) -> np.ndarray:
    return np.array([float(X[pos[a]] @ X[pos[b]]) for a, b, _ in ex])


class Validation:
    """B3 and pairwise scores over the BGE clustering grid on the jointly eligible validation mentions of both references."""

    def __init__(self):
        self.M, _ = io.mentions(IDENT, "validation")
        self.ids = [m["mention_id"] for m in self.M]
        self.refs = {}
        for n in ("opus", "grok"):
            rows, prov = io.reference(VAL_REFS / n, "validation")
            self.refs[n] = {r["mention_id"]: r for r in rows}
        ok = lambda r: r["validity"] != "invalid" and r["status"] in USABLE  # noqa: E731
        self.pop = sorted(i for i in self.ids if all(ok(self.refs[n][i]) for n in self.refs))
        self.gold = {n: {i: self.refs[n][i]["reference_event_id"] for i in self.pop} for n in self.refs}

    @staticmethod
    def pairs(groups: Counter) -> int:
        return sum(v * (v - 1) // 2 for v in groups.values())

    def pairwise(self, pred: dict, gold: dict) -> dict:
        joint = Counter((pred[i], gold[i]) for i in self.pop)
        tp, pp, ap = self.pairs(joint), self.pairs(Counter(pred[i] for i in self.pop)), self.pairs(Counter(gold.values()))
        p, r = tp / pp if pp else 0.0, tp / ap if ap else 0.0
        return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0}

    def score(self, X: np.ndarray) -> dict:
        best = None
        for alg in select.GRID["algorithm"]:
            for sa in select.GRID["same_article"]:
                for th in select.GRID["threshold"]:
                    c = {"algorithm": alg, "same_article": sa, "threshold": th, "k": 10}
                    pred = embedding.run(self.M, X, c)
                    row = {"config": c, "clusters": len(set(pred.values()))}
                    for n in self.refs:
                        b = evaluate._b3({i: pred[i] for i in self.pop}, self.gold[n], self.pop)
                        row[f"b3_f1_{n}"], row[f"b3_p_{n}"], row[f"b3_r_{n}"] = b["b3_f1"], b["b3_precision"], b["b3_recall"]
                        row[f"pair_{n}"] = self.pairwise(pred, self.gold[n])
                    row["b3_f1_mean"] = (row["b3_f1_opus"] + row["b3_f1_grok"]) / 2
                    # ties: first of the grid (deterministic)
                    if best is None or row["b3_f1_mean"] > best["b3_f1_mean"] + 1e-12:
                        best = row
        return best


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    for k, v in DEFAULTS.items():
        if isinstance(v, bool):
            ap.add_argument(f"--{k.replace('_', '-')}", type=lambda s: s.lower() in ("1", "true", "yes"), default=v)
        else:
            ap.add_argument(f"--{k.replace('_', '-')}", type=type(v), default=v)
    ap.add_argument("--dry-run", action="store_true", help="select examples and write the configuration only")
    a = ap.parse_args(argv)
    cfg = {k: getattr(a, k) for k in DEFAULTS}
    out = HERE / "runs" / a.name
    if (out / "result.json").exists():
        raise SystemExit(f"{out} already holds a finished run; use a new --name")
    out.mkdir(parents=True, exist_ok=True)

    P, Mn, src = load_dataset()
    pos, neg, filt = select_examples(P, cfg)
    text_of = dict(zip(Mn["mention_id"], Mn["description"]))                 # variant desc, as the frozen pretrained vectors
    assert cfg["variant"] == "desc"
    record = {"name": a.name, "config": cfg, "source_dataset": src, "filtering": filt,
              "decisions": {"in_batch_negatives": False, "transitive_closure_on_positives": False,
                            "positive_components_used_as_classes": False,
                            "negatives": "explicit hard and easy pair labels only; missing and UNCERTAIN are never negatives",
                            "excluded": "conflict, uncertain and invalid-mention pairs (include_default is false)",
                            "readiness": src["readiness"].get("exception")},
              "validation_rule": {"references": "validation-dual-v1 opus and grok", "eligible": "validity != invalid and status == silver "
                                  "in both", "selection": "max B3_F1_mean over the 114-configuration BGE grid; ties keep the earlier "
                                  "epoch; epoch 0 is the pretrained model"}}
    (out / "config.json").write_text(json.dumps(record, indent=1, default=str))
    print(json.dumps(filt, indent=1))
    if a.dry_run:
        return
    import torch

    random.seed(cfg["seed"])
    np.random.seed(cfg["seed"])
    torch.manual_seed(cfg["seed"])
    torch.use_deterministic_algorithms(True, warn_only=True)
    model = encoder.load()
    if cfg["freeze_lower"]:
        finetune.freeze_lower_layers(model)
    V = Validation()
    record["validation_population"] = {"jointly_eligible": len(V.pop), "total": len(V.ids)}
    ids_train = sorted(text_of)
    pos_idx = {i: k for k, i in enumerate(ids_train)}
    sampler = Sampler(pos, neg, cfg)

    # epoch-0 sample defines the offset initialisation from the pretrained cosines (train data only)
    model.eval()
    with torch.no_grad():
        Xt = embed_ids(model, text_of, ids_train)
    e0 = sampler.epoch(0)
    cos0 = pair_cosines(Xt, pos_idx, e0)
    lab0 = np.array([y for *_, y in e0])
    b0 = float((cos0[lab0 == 1].mean() + cos0[lab0 == 0].mean()) / 2)
    record["offset_init"] = {"b0": b0, "mean_cos_pos": float(cos0[lab0 == 1].mean()), "mean_cos_neg": float(cos0[lab0 == 0].mean())}
    offset = torch.nn.Parameter(torch.tensor(b0))
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW([{"params": params, "lr": cfg["lr"], "weight_decay": cfg["weight_decay"]},
                             {"params": [offset], "lr": cfg["lr"] * 10, "weight_decay": 0.0}])
    epochs = [sampler.epoch(e) for e in range(1, cfg["epochs"] + 1)]
    steps_per = [len(range(0, len(x), cfg["batch"])) for x in epochs]
    n_steps, warm = sum(steps_per), max(1, int(cfg["warmup"] * sum(steps_per)))
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min((s + 1) / warm, max(0.0, (n_steps - s) / max(1, n_steps - warm))))
    device = next(model.parameters()).device

    def encode(texts):
        f = model.tokenize(texts)
        f = {k: v.to(device) if hasattr(v, "to") else v for k, v in f.items()}
        return torch.nn.functional.normalize(model(f)["sentence_embedding"], dim=1)

    run = track.start("finetuned_bge", "train", {"partition": "train", "seed": cfg["seed"], **cfg, "name": a.name,
                                                 "dataset_run": src["run_id"]}, "pairwise-finetune")
    hist, best, step, t0 = [], None, 0, time.time()

    def validate(epoch: int, loss):
        model.eval()
        with torch.no_grad():
            X = embed_ids(model, {m["mention_id"]: m["description"] for m in V.M}, V.ids)
        s = V.score(X)
        s |= {"epoch": epoch, "train_loss": loss, "offset": float(offset)}
        hist.append(s)
        print(f"epoch {epoch}: B3_F1_mean {s['b3_f1_mean']:.4f} (opus {s['b3_f1_opus']:.4f}, grok {s['b3_f1_grok']:.4f}) "
              f"pair_f1 opus {s['pair_opus']['f1']:.3f} grok {s['pair_grok']['f1']:.3f} {s['config']} loss {loss}", flush=True)
        if run:
            run.log({"val/b3_f1_mean": s["b3_f1_mean"], "val/b3_f1_opus": s["b3_f1_opus"], "val/b3_f1_grok": s["b3_f1_grok"],
                     "val/pair_f1_opus": s["pair_opus"]["f1"], "val/pair_f1_grok": s["pair_grok"]["f1"], "epoch": epoch,
                     "train/epoch_loss": loss or 0.0}, step=step)
        return s, X

    s0, X0 = validate(0, None)
    best, best_X = s0, X0
    model.save(str(out / "model"))
    for e, ex in enumerate(epochs, 1):
        model.train()
        losses = []
        for i in range(0, len(ex), cfg["batch"]):
            b = ex[i:i + cfg["batch"]]
            ids = sorted({x for p in b for x in p[:2]})
            E = dict(zip(ids, encode([text_of[x] for x in ids])))
            cos = torch.stack([(E[x] * E[y]).sum() for x, y, _ in b])
            y = torch.tensor([float(t) for *_, t in b])
            loss = torch.nn.functional.binary_cross_entropy_with_logits(cfg["scale"] * (cos - offset), y)
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(params, cfg["max_grad_norm"])
            opt.step()
            sched.step()
            losses.append(float(loss.detach()))
            step += 1
            if run and step % 10 == 0:
                run.log({"train/loss": losses[-1], "train/lr": sched.get_last_lr()[0]}, step=step)
        s, X = validate(e, sum(losses) / len(losses))
        if s["b3_f1_mean"] > best["b3_f1_mean"] + 1e-9:
            best, best_X = s, X
            model.save(str(out / "model"))
    res = {"name": a.name, "selected_epoch": best["epoch"], "improved": best["epoch"] > 0, "best": best, "history": hist,
           "seconds": round(time.time() - t0, 1), "steps": step, "pretrained_epoch0": s0}
    # the selected checkpoint's validation vectors and clustering config (same layout as the baselines)
    M = V.M
    encoder.save_vectors(out / "validation.vectors.npz", M, best_X, {
        "partition": "validation", "variant": "desc", "encoder": f"{encoder.fingerprint(str(out / 'model'))}",
        "mention_ids_sha256": hashlib.sha256("\n".join(sorted(V.ids)).encode()).hexdigest()})
    (out / "finetuned_bge.json").write_text(json.dumps(best["config"] | {"variant": "desc"}, indent=1))
    (out / "result.json").write_text(json.dumps(res, indent=1, default=str))
    (out / "config.json").write_text(json.dumps(record | {"offset_final": float(offset)}, indent=1, default=str))
    if run:
        run.summary.update({"selected_epoch": best["epoch"], "val_b3_f1_mean": best["b3_f1_mean"],
                            "pretrained_val_b3_f1_mean": s0["b3_f1_mean"]})
        track.artifact(run, f"model-{a.name}", "model", out / "model")
        run.finish()
    print(json.dumps({k: res[k] for k in ("selected_epoch", "improved", "seconds")}))


if __name__ == "__main__":
    main()
