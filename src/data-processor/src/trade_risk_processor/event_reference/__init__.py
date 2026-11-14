"""Independent reference annotation (Task 2C): Gemini 4 Argon on Vertex AI annotates event mentions (R1) and their
event identity (R2) from the evaluation protocol's blind reference input only. Its output is silver reference data.

Isolation: the package reads the pinned protocol run (reference_input.parquet, and eval_articles.parquet for
partitions and duplicate components) and the pinned guideline document. It never reads Gemini student extraction runs,
historical weak labels, layer-2/3 output or human review records, and it refuses locked-evaluation articles until
prompts and settings are frozen (config.FREEZE).

Modules: config (pins, model, prices, budget scopes, freeze gate), inputs (protocol run, partition guard, blind
validation, rendering), prompts (system prompts, JSON schemas), validate (R1/R2 answer checks), client (google-genai
on Vertex AI, application default credentials), budget (persistent ledger, hard limit), r1, r2, run (dry run, live
stages, immutable publication), review (review packets, proposed corrections), cli.
Documentation: docs/event-protocol/REFERENCE_ANNOTATION.md.
"""
