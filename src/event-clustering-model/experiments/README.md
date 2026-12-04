# Research source index

| Source | Purpose |
|---|---|
| `reference_audit/` | Read-only dataset, overlap and model-input inspection |
| `pairwise_finetune/` | Explicit-pair fine-tuning experiments; no implicit negative labels |
| `validation_baselines/` | Historical frozen-population experiment runners and evaluation |

Run these only through the model Docker environment described in the [component README](../README.md). Recorded configurations,
vectors, caches, ledgers, frozen policies, run manifests and final CSV reports sit beside their scripts here and are mounted read-only
(`CLUSTERING_RESEARCH_ARTIFACTS`, default this folder). New outputs must use a separate work directory. Annotation/pinned snapshots
remain in the processor until their active worker can be migrated with approval. Final findings are in the [MS4 validation report](validation_baselines/policy_validation_v1/REPORT.md).
