"""Validation-only selection and encoder training over published references."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from trade_risk_event_clustering import encoder
from trade_risk_event_clustering_model import evaluate, finetune, io, select, track, training_data


def labeled_split(root, reference, partition):
    mentions, inputs = io.mentions(root, partition)
    labels, provenance = io.reference(reference, partition)
    ids = [m["mention_id"] for m in mentions]
    events = evaluate.table([(r["mention_id"], r["reference_event_id"]) for r in labels], "reference")
    evaluate.gate(events, events, ids)
    if provenance["reference_mentions_run"] not in (None, inputs["mentions_run"]) or any(
            r["partition"] != partition for r in labels):
        raise evaluate.PopulationError(f"reference has rows outside {partition}")
    return mentions, labels, inputs | provenance


def pretrained(model, mentions, labels):
    sweeps = {v: select.sweep(mentions, encoder.embed(model, mentions, v), labels, "bge") for v in encoder.VARIANTS}
    best = {v: select.choose({"bge": rows})["bge"] for v, rows in sweeps.items()}
    variant = max(best, key=lambda v: round(best[v]["b3_f1"], 9))
    return variant, sweeps[variant], best


def triples(mentions, labels, pairs, params):
    articles = {m["mention_id"]: m["article_id"] for m in mentions}
    event = {m: e for e, members in training_data.events(labels).items() for m in members}
    pos = training_data.positives(labels, articles, params["per_event"])
    neg = training_data.hard_negatives(labels, pairs)
    return finetune.triples(pos, neg, event, params["seed"]), event


def tune(root, reference, out):
    mentions, labels, provenance = labeled_split(root, reference, "validation")
    variant, _, best = pretrained(encoder.load(), mentions, labels)
    result = {"partition": "validation", **provenance, "base_encoder": encoder.BASE,
              "selected": {**best[variant], "variant": variant}, "best_by_variant": best,
              "code_version": os.environ.get("CODE_VERSION", "dev"), "source_sha256": io.source_sha256()}
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x") as f:
        json.dump(result, f, indent=2)
    return result


def train(root, reference, out, epochs, allow_low_data):
    if out.exists():
        raise SystemExit(f"training output already exists: {out}")
    train_mentions, train_labels, train_inputs = labeled_split(root, reference, "train")
    train_pairs = io.pairs(reference, "train")
    gate = training_data.report(train_labels, train_pairs, {m["mention_id"]: m["article_id"] for m in train_mentions})
    if not gate["gate"]["passed"] and not allow_low_data:
        raise SystemExit("training data gate failed; run gate for counts or use --allow-low-data for an exploratory run")

    val_mentions, val_labels, val_inputs = labeled_split(root, reference, "validation")
    if {m["article_id"] for m in train_mentions} & {m["article_id"] for m in val_mentions}:
        raise evaluate.PopulationError("an article occurs in both training and validation")
    model = encoder.load()
    low_data = not gate["gate"]["passed"]
    frozen_layers = finetune.freeze_lower_layers(model) if low_data else 0
    variant, baseline, best_by_variant = pretrained(model, val_mentions, val_labels)
    params = {**finetune.PARAMS, "epochs": epochs, "variant": variant}
    train_triples, train_events = triples(train_mentions, train_labels, train_pairs, params)
    val_triples, val_events = triples(val_mentions, val_labels, io.pairs(reference, "validation"), params)
    val_batches = finetune.batches(val_triples, params["batch"], val_events, params["seed"])
    text_of = {m["mention_id"]: encoder.text(m, variant) for m in train_mentions + val_mentions}

    def validate(model):
        current = select.sweep(val_mentions, encoder.embed(model, val_mentions, variant), val_labels, "finetuned_bge")
        configs = select.choose({"bge": baseline, "finetuned_bge": current})
        configs = {name: {**config, "variant": variant} for name, config in configs.items()}
        return {**configs["finetuned_bge"], "bge_b3_f1": configs["bge"]["b3_f1"], "configs": configs,
                "loss": finetune.validation_loss(model, text_of, val_batches, params["scale"])}

    provenance = {"partition": "validation", "train_inputs": train_inputs, "validation_inputs": val_inputs,
                  "variant": variant, "params": params, "seed": params["seed"], "base_encoder": encoder.BASE,
                  "code_version": os.environ.get("CODE_VERSION", "dev"), "source_sha256": io.source_sha256(), "low_data": low_data,
                  "frozen_transformer_layers": frozen_layers, "frozen_token_embeddings": low_data}
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".training-", dir=out.parent) as d:
        checkpoint = Path(d) / "checkpoint"
        with track.record("finetuned_bge", "train", provenance, "finetune-v2") as run:
            result = finetune.train(model, text_of, train_triples, train_events, validate, checkpoint, params,
                                    log=run.log if run else None)
            metadata = {**provenance, "training_gate": gate, "best_by_variant_pretrained": best_by_variant,
                        "validation_loss_examples": sum(map(len, val_batches)),
                        "checkpoint": encoder.fingerprint(str(checkpoint)), **result}
            (checkpoint / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
            for name, config in result["best"]["configs"].items():
                (checkpoint / f"{name}.json").write_text(json.dumps(config, indent=2) + "\n")
            checkpoint.rename(out)
            if run:
                run.log(track.flat(result["best"], "selected/") | {"training_seconds": result["seconds"]})
                track.artifact(run, f"encoder-{run.id}", "model", out)
    return metadata
