"""Fine-tuning BGE-small on event identity: multiple negatives ranking loss with one explicit hard negative per pair, and
batches that never hold two pairs of one event (no false negative by construction, except events the reference split).

The checkpoint is the epoch with the best validation B-cubed F1 at its best threshold; epoch 0 is the pretrained encoder, so a
run that does not help selects nothing new. Train and validation labels only."""

import json
import random
import time
from collections import defaultdict
from pathlib import Path

PARAMS = {"epochs": 5, "batch": 32, "lr": 2e-5, "warmup": 0.1, "scale": 20.0, "per_event": 10, "seed": 215,
          "weight_decay": 0.01, "max_grad_norm": 1.0, "variant": "desc"}


def triples(pos: list[tuple[str, str, str]], neg: list[tuple[str, str, str]], event: dict[str, str], seed: int
            ) -> list[tuple[str, str, str | None, str]]:
    """(anchor, positive, hard negative or None, event). RELATED_EVENT negatives of either side first, then SAME_TOPIC; a
    negative is never of the pair's event."""
    by = defaultdict(list)
    for a, b, r in neg:
        by[a].append((r != "RELATED_EVENT", b))
        by[b].append((r != "RELATED_EVENT", a))
    rnd, out, used = random.Random(seed), [], defaultdict(int)
    for a, b, e in sorted(pos):
        c = sorted({x for x in by[a] + by[b] if event.get(x[1]) not in (None, e)}, key=lambda x: (x[0], used[x[1]], x[1]))
        n = c[0][1] if c else None
        if n:
            used[n] += 1
        if rnd.random() < .5:
            a, b = b, a
        out.append((a, b, n, e))
    return out


def batches(T: list[tuple], size: int, event: dict[str, str], seed: int) -> list[list[tuple]]:
    """A seeded partition of the triples into batches where no event occurs twice, counting the hard negatives' events."""
    rnd = random.Random(seed)
    left = sorted(T, key=str)
    rnd.shuffle(left)
    out = []
    while left:
        b, seen, rest = [], set(), []
        for t in left:
            evs = {t[3]} | ({event[t[2]]} if t[2] else set())
            if len(b) < size and not evs & seen:
                b.append(t)
                seen |= evs
            else:
                rest.append(t)
        out.append(b)
        left = rest
    return [b for b in out if len(b) > 1]


def batch_loss(model, text_of, batch, scale):
    import torch

    device = next(model.parameters()).device

    def encode(ids):
        features = model.tokenize([text_of[i] for i in ids])
        features = {k: v.to(device) if hasattr(v, "to") else v for k, v in features.items()}
        return torch.nn.functional.normalize(model(features)["sentence_embedding"], dim=1)

    anchor = encode([t[0] for t in batch])
    positive = encode([t[1] for t in batch])
    hard = [t[2] for t in batch if t[2]]
    candidates = torch.cat([positive, encode(hard)]) if hard else positive
    return torch.nn.functional.cross_entropy(scale * anchor @ candidates.T, torch.arange(len(batch), device=device))


def validation_loss(model, text_of, validation_batches, scale):
    import torch

    count = sum(map(len, validation_batches))
    if count == 0:
        return None
    with torch.no_grad():
        return sum(float(batch_loss(model, text_of, b, scale)) * len(b) for b in validation_batches) / count


def train(model, text_of: dict[str, str], T: list[tuple], event: dict[str, str], validate, out: Path, params: dict | None = None,
          log=None) -> dict:
    """`validate(model) -> {"b3_f1": ..., ...}` runs after every epoch (and before the first). Saves the best epoch."""
    import torch
    p = {**PARAMS, **(params or {})}
    random.seed(p["seed"])
    torch.manual_seed(p["seed"])
    torch.use_deterministic_algorithms(True, warn_only=True)
    epoch_batches = [batches(T, p["batch"], event, p["seed"] + e) for e in range(p["epochs"])]
    n_steps = sum(map(len, epoch_batches))
    if n_steps == 0:
        raise ValueError("training requires at least one batch with two distinct events")
    opt = torch.optim.AdamW((x for x in model.parameters() if x.requires_grad), lr=p["lr"], weight_decay=p["weight_decay"])
    warm = max(1, int(p["warmup"] * n_steps))
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min((s + 1) / warm, max(0.0, (n_steps - s) / max(1, n_steps - warm))))

    hist, t0, step = [], time.time(), 0
    model.eval()
    best = {"epoch": 0, **validate(model)}
    hist.append(dict(best))
    if log:
        log({f"val/{k}": v for k, v in best.items() if isinstance(v, (int, float))} | {"step": step})
    model.save(str(out))
    for e, batches_for_epoch in enumerate(epoch_batches, 1):
        model.train()
        losses = []
        for b in batches_for_epoch:
            loss = batch_loss(model, text_of, b, p["scale"])
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), p["max_grad_norm"])
            opt.step()
            sched.step()
            losses.append(float(loss.detach()))
            step += 1
            if log:
                log({"train/loss": losses[-1], "train/lr": sched.get_last_lr()[0], "step": step})
        model.eval()
        r = {"epoch": e, "train_loss": sum(losses) / len(losses) if losses else None, **validate(model)}
        hist.append(r)
        if log:
            log({f"val/{k}": v for k, v in r.items() if isinstance(v, (int, float))} | {"step": step})
        if r["b3_f1"] > best["b3_f1"] + 1e-9:
            best = r
            model.save(str(out))
    res = {"params": p, "steps": step, "triples": len(T), "with_hard_negative": sum(t[2] is not None for t in T),
           "triples_used_per_epoch": [sum(map(len, b)) for b in epoch_batches],
           "best": best, "history": hist, "seconds": round(time.time() - t0, 1), "improved": best["epoch"] > 0}
    (Path(out) / "training.json").write_text(json.dumps(res, indent=1))
    return res


def freeze_lower_layers(model) -> int:
    """Freeze token embeddings and the lower half of BGE's transformer for exploratory low-data runs."""
    base = model[0].auto_model
    layers = base.encoder.layer
    middle = len(layers) // 2
    base.embeddings.requires_grad_(False)
    for layer in layers[:middle]:
        layer.requires_grad_(False)
    return middle

