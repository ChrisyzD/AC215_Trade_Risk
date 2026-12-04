# policy-validation-v1: preliminary Policy event clustering experiment

Authoritative report of this series (Milestone 4). Machine-readable results: `reports/comparison.csv` (and the local, untracked
`reports/comparison.json`); generated tables: `reports/tables.md`. Component architecture and the production contract are in the
[model](../../../README.md) and [production clustering](../../../../event-clustering/README.md) READMEs. Evidence types are kept apart: **measured** (observed in the runs),
**offline routing** (label-free counts, no LLM), **estimate** (labelled, extrapolated), **illustrative** (single examples).

## 1. Objective and scope

Compare three event-identity clustering approaches on one frozen population, end to end with real inference, against two independent
LLM-generated reference annotations:

| Name used here | Internal id | Role |
|---|---|---|
| Full LLM Clustering | `llm_batch` (M1) | main |
| Embedding-based Clustering (pretrained BGE) | `bge` (M2) | main |
| Cluster-level Hybrid Clustering | `bge_cluster_hybrid` (V2) | main |
| Pairwise Hybrid Clustering | `bge_pairs` (V1, M3-A/B/C) | preliminary methodological experiment, archived |

Policy mentions only (no Disruption); validation partition only, the locked test partition was not accessed. No fine-tuning, labelling,
extraction change or threshold search was run. Fine-tuned BGE and the fine-tuned Hybrid have no completed checkpoint and are not evaluated.

## 2. Frozen dataset and evaluation protocol

- **Population:** 663 Policy mentions from 402 articles (`mention_ids_sha256` 5043655b…), verified by `scripts/verify_inputs.py` (`inputs_verified.json`).
- **References:** Opus and Grok `reference-policy-v1` annotations over the same 663 mentions (assigned 422 / 427; unresolved contradiction 147 / 201;
  invalid 69 / 20; boundary-uncertain 25 / 15). They are LLM-generated, not human ground truth, and were never merged or repaired.
- **Evaluation population:** mentions `assigned` in **both** references: **367 of 663 (55.4%)**, identical for every method. Opus: 275 events (51 with several
  mentions), Grok: 269 (55), largest event 9 mentions. Excluded mentions are never treated as singletons or negatives.
- **Predictions** must cover all 663 mentions; predicted and reference clusters are projected onto the 367 mentions before scoring.
- **Metrics:** B³ precision, recall and F1 per reference; judged-pair precision, recall and F1 over the pairs the reference judged directly. Opus vs Grok on the same mentions:
  B³ F1 0.991. The policy was frozen before any score (`../reports/evaluation_policy_frozen.json`, sha256 9871859d…; the scorer refuses other reference hashes).

## 3. Methods and configurations

Shared: encoder `BAAI/bge-small-en-v1.5@5c38ec7c` (384-d, L2-normalised, 256 tokens, input = mention `description` only); LLM `gemini-3.8-flash`
(global, thinking LOW, seed 215, best effort); prompt `batch-cluster-v1`; LLM batches of 40 mentions; frozen in `frozen.json` before the full runs.

- **Embedding-based:** `online_best`, threshold 0.75, k 10, no same-article constraint. Mentions are processed in `(crawl_time, article_id, mention_index)` order;
  each links to the cluster of its most similar earlier neighbour if cosine ≥ 0.75, else opens a cluster. Clusters are never merged or split afterwards (no union-find). Not tuned.
- **Full LLM:** independent local batches of 40, then one global reconciliation of all local clusters (≤ 3 representatives each, `reconcile_window` 1000).
- **Cluster-level Hybrid:** BGE clusters as above; global top-10 candidate pairs with 0.70 ≤ cosine < 0.85 are uncertain; every initial cluster holding an uncertain pair's
  endpoint is affected and all its mentions go through the Full LLM implementation; the LLM clusters replace affected clusters, unaffected clusters are kept. Config `routing=cluster`, `reject_lo` 0.70, `accept_hi` 0.85.
- **Pairwise Hybrid (archived):** global top-10 pairs; ≥ 0.85 merge candidates, 0.70–0.85 judged by the LLM (SAME / RELATED / DIFFERENT, 20 per request), SAME merged first, RELATED and DIFFERENT as
  cannot-links in constrained merging. Run at `reject_lo` 0.65 / 0.70 / 0.75.

Amendments recorded in `frozen.json` (all before the affected run was scored): Full LLM `reconcile_window` 400 → 1000 (the first run needed two windows; kept on disk, unused);
addition of the Cluster-level Hybrid run; `workers` and budget bookkeeping. A DeepSeek run is marked `incomplete_abandoned` (section 7).

## 4. Results (measured; B³ on the 367 common mentions)

| Method | Opus P / R / F1 | Grok P / R / F1 | Judged-pair F1 (Opus / Grok) | Clusters (singletons) |
|---|---|---|---|---|
| Full LLM Clustering | 0.987 / 0.982 / 0.985 | 0.991 / 0.968 / 0.980 | 0.888 / 0.863 | 413 (321) |
| Embedding-based Clustering | 0.866 / 0.978 / 0.919 | 0.876 / 0.973 / 0.922 | 0.698 / 0.709 | 331 (228) |
| **Cluster-level Hybrid Clustering** | 0.990 / 0.983 / 0.986 | 0.994 / 0.969 / 0.981 | 0.871 / 0.869 | 408 (312) |
| *Pairwise Hybrid, reject_lo 0.70 (archived)* | 0.962 / 0.984 / 0.973 | 0.971 / 0.974 / 0.973 | 0.692 / 0.678 | 401 (290) |
| *Pairwise Hybrid, 0.65 / 0.75 (archived)* | F1 0.974 / 0.972 | F1 0.974 / 0.969 | 0.686 / 0.717 (Opus) | 396 / 409 |

All runs have assignment coverage 1.0. Full LLM and Cluster-level Hybrid reconciled completely with no unresolved item. The Pairwise Hybrid at 0.65 left 20 pairs unresolved
(invalid pair ids in one request). Differences between Full LLM and Cluster-level Hybrid (about 0.001 to 0.002 B³ F1) are single-run descriptive results on 367 references
that are themselves LLM-generated; **statistical equivalence or superiority is not claimed.** The Embedding-based row is the untuned baseline, not the best configuration of a sweep.

## 5. Error analysis

25 Embedding-based clusters contain at least two events in **both** references (over-merged; evaluated mentions only). Cluster-level Hybrid split **24** of them; the split matches
the Opus grouping exactly in **22** and the Grok grouping in **23** clusters (a count of clusters, not an accuracy). The one cluster not split had no uncertain pair, so it was never routed.
Full LLM matches Opus exactly in 22 of the same 25. Per-mention routing is in `runs/…/cluster_routing.parquet`.

Illustrative cases (single examples, real values):
- **Correction (CBP):** two CBP rules (low-value parcel rule delay vs foreign importer-of-record rule). Chronologically, the importer-of-record mention (2026-11-09 16:45) links to the
  earlier parcel-rule mention at cosine 0.75086 (threshold 0.75; runner-up 0.75036, a rare-earth mention in another cluster); the next mention joins it at 0.822. The cluster holds five mentions
  of two events; Cluster-level Hybrid and Full LLM both split it as the references do.
- **Imperfect correction (EU parcel fee):** six mentions of the EU €2 handling fee plus one €3-duty mention. The hybrid separates the €3 mention but splits one reference event into two clusters
  and attaches a different reference event to one of them; Full LLM merges five of six.
- **Unrouted failure (Sri Lanka GSP+):** two mentions of one article (cosine 0.907, above `accept_hi`) that both references treat as different events; no uncertain pair, so the cluster is
  never shown to the LLM and the Embedding-based merge is kept. Full LLM separates them.

## 6. Cost and routing statistics

Cost is token-based list-price accounting (input 1.50 / output 7.50 USD per 1M tokens), not billing-verified; "equivalent uncached" counts every request at its recorded cost.

| Method | Equivalent uncached cost | Incremental cost | API requests / cache hits | Wall (workers) |
|---|---|---|---|---|
| Embedding-based | $0 | $0 | 0 | 3 s (cold embedding) |
| Full LLM | $0.5995 | $0.1679* | 1 / 17 (the first cold run: 18 requests, 264 s wall, 592 s request time, 4 workers) | 45 s* |
| Cluster-level Hybrid | $0.4654 (−22% vs Full LLM) | $0.4394 | 13 / 1, 0 retries, 0 repairs | 171 s (1 worker) |
| *Pairwise Hybrid 0.65 / 0.70 / 0.75 (archived)* | $2.267 / $1.366 / $0.722 | same | 152 / 89 / 47 | 788 / 505 / 449 s (4 workers) |

\*The current Full LLM manifest reflects a cached stage 1. Cluster-level Hybrid: 145,545 input and 29,480 output tokens. **Run times are not comparable** (different workers and cache
state); no controlled speed-up is claimed.

Cluster-level Hybrid routing (measured, 0.70 / 0.85, k 10): 4,885 candidate pairs, 1,386 uncertain (759 inside one cluster); 331 initial BGE clusters, 196 affected, 135 unaffected;
**518 of 663 mentions (78.1%) routed to the LLM, 145 (21.9%) handled entirely by BGE**; 13 stage-1 batches, 410 local clusters, 137 merged by reconciliation, 408 final clusters.

Offline routing for other thresholds (label-free counts, `reports/v2_routing_analysis.json`; **only 0.70 was run**; costs are estimates scaled by routed mentions from the Full LLM unit cost):

| reject_lo | Uncertain pairs | Routed mentions | Initial clusters affected | Estimated cost |
|---|---|---|---|---|
| 0.65 | 2,468 | 625 (94.3%) | 294 / 331 | ≈ $0.57 |
| 0.70 (run) | 1,386 | 518 (78.1%) | 196 / 331 | ≈ $0.47 (measured $0.465) |
| 0.75 | 798 | 399 (60.2%) | 92 / 331 | ≈ $0.36 |

Routing only the endpoint mentions of uncertain pairs (mention-level routing) saved 4 to 8 mentions offline (518 → 511 at 0.70; `reports/v2_selective_routing_analysis.json`) and was not selected or run.

## 7. Discussion, limitations and future work

Cluster-level Hybrid kept Full LLM quality in this run at 22% lower equivalent cost, but still sends 78% of the mentions to the LLM, so the saving is real but modest. Its structural limitation is that
unrouted clusters are never corrected (the Sri Lanka case). Pairwise Hybrid was the most expensive and had the weakest judged-pair F1; its cost scales with uncertain pairs rather than mentions.

Limitations: references are LLM annotations covering 55.4% of mentions; one run and one population (no seeds, no confidence intervals, no significance test); list-price cost accounting; run times
confounded by workers and caching; Policy only; Gemini live runs are best effort deterministic. Failed or abandoned attempts, kept for the record and never scored: Gemini 429 capacity errors blocked the
Cluster-level Hybrid for about 16 hours (ledger: two $0 failures, one $0.026 partial attempt); a DeepSeek v4.1 Flash run completed stage 1 ($0.426, cached) but its reconciliation request timed out twice, so it is
`incomplete_abandoned` and was never mixed with Gemini results.

Future work (not current priorities): other uncertainty configurations and threshold optimisation; fine-tuned BGE and its Hybrid; the combined Policy + Disruption window comparison; repeated seeds and
confidence intervals; a controlled run-time comparison.

## 8. Reproducibility

- **Layout:** this directory is `src/event-clustering-model/experiments/validation_baselines/policy_validation_v1/` (moved with the component split). Scripts: `../scripts/` (`verify_inputs.py`,
  `run_series.py`, `routing_analysis.py`), `../evaluation/` (`evaluate_validation.py --series`, `freeze_evaluation_policy.py`). Algorithms live in the production package `src/event-clustering/`. Execution goes through the model
  Docker workflow of the component README; the paths above replace the former `src/event-clustering/experiments/…`.
- **Preserved:** `configs/`, `experiment.json`, `frozen.json`, `inputs_verified.json`, `ledger.jsonl` (budget cap USD 10, spent 6.0967), immutable `runs/` (each with `manifest.json`, assignments and
  `pair_decisions` / `local_clusters` / `cluster_routing` tables), `smoke/`, run logs, `../artifacts/llm_cache` (paid responses, never delete) and `vector_cache`.
- **Manifests** record experiment and run id, git commit and dirty-tree hash, dataset hash and size, method and configuration, encoder, model, prompt and representation versions, runtimes, requests, repairs, retries,
  cache hits, tokens, cost and its method, coverage, unresolved items and reconciliation completeness. Replays from the caches reproduce identical assignments with 0 API calls.
- **Mock tests** check mechanics only and are not accuracy evidence. The directories were untracked when this report was written; nothing here was committed.
