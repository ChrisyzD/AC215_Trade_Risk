"""Evaluation protocol v1 for event extraction and clustering experiments (Task 1B).

Freezes, as one immutable run under <DATA_DIR>/events/eval_protocol/, the article partition of the 2026-10-12 L3
policy population (development / locked evaluation), its duplicate components and leakage-risk flags, a
training-eligibility inventory of the historical weak dataset, and the blind input projection for the future
independent reference annotator. Source runs are pinned by run id and manifest SHA-256 (config.SOURCES); CURRENT.json
of a source is never read.

Modules: config (pinned sources, settings), contracts (column contracts of the protocol outputs and of the future
reference / student / cost tables), partition (pure partition and inventory logic), blind (reference-input allowlist
and validation), build (load, build, publish, verify), cli. Documentation: docs/event-protocol/ at the repository root.
"""
