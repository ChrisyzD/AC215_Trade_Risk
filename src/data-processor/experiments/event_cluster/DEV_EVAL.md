# Development comparison of event clustering methods (silver reference, provisional)

Status: **Development only. Silver reference. Small n.** The numbers check the pipeline and support planning. They
are not evidence that one method is better than another: the differences between methods lie inside the bootstrap
intervals, and one ambiguous mention match changes the ranking. No Locked-evaluation data was read.

Methods:
- **A** Full-LLM: one global Gemini 3.8 Flash request.
- **B0** Pretrained BGE-small: retrieval and threshold clustering, no LLM.
- **B1** BGE-small with selective Gemini adjudication.
- **A-stability**: the A request with other seeds and other input orders.

## Inputs (pinned by run id and manifest SHA-256)

| Input | Run |
|---|---|
| Protocol | `20261113T161932665333Z-6346d0` |
| Extraction (extract-v2, Gemini 3.8 Flash) | `20261113T173358453643Z-6e7729` (43 articles, 39 mentions) |
| Reference R1 / R2 (Gemini 4 Argon, silver) | `20261114T000619260627Z-3b1aac` / `20261114T020135285583Z-511ada` (25 of 43 articles) |
| BGE-small vectors | `events/clustering/bge_small/inputs/558e62bc62216eb0`, embeddings SHA-256 `5e115d03...` (snapshot `5c38ec7c`) |

| Method | Run (under `data/dev/events/clustering/`) |
|---|---|
| A | `full_llm/runs/20261114T021546347242Z-54749a` |
| B0, rule pick (`desc_title`, 0.725) | `bge_small/runs/20261119T024146539174Z-6d50e7` |
| B0, plateau (`desc`, 0.75) | `bge_small/runs/20261119T024146901720Z-c5a79f` |
| B1 | `selective_llm/runs/20261119T030733119092Z-0a65d8` |
| A-stability S1, seeds 216 / 217 / 218 | `full_llm_stability/runs/…-383b32`, `…-ec44d1`, `…-51fa5f` |
| A-stability S2, article order 1 / 2 (seed 215) | `full_llm_stability/runs/…-92983e`, `…-1c9a8f` |

Scored population:
- 25 reference-annotated articles, with 35 reference and 33 predicted mentions, 25 of them matched.
- 6 reference mentions are `uncertain`. They include all 5 mentions of the largest event, the EU–China
  hybrid-vehicle agreement.
- Aligned population, uncertain excluded: 19 mentions, 15 events, **5 SAME_EVENT pairs**.

Shared extraction:
- F1 0.735 (95% CI 0.65–0.81).
- The ceiling it allows is 0.679 E2: the oracle clustering of this extraction.

## Results under the original lexical matching (primary)

Aligned population, uncertain excluded (n 19). E2 = strict end-to-end B-cubed. The "as assigned" column counts
uncertain mentions with their R2 event.

| Method | Pair P / R / F1 | B³ F1 | B³ F1 as assigned | E2 | Impure / split events | LLM calls | Measured cost | Latency |
|---|---|---|---|---|---|---|---|---|
| A (seed 215) | 1.00 / 0.80 / 0.889 | 0.973 | 0.903 | 0.643 | 0 / 1 | 2 | $0.1176 | 45.6 s |
| A-stability, 4 of 5 variants | 1.00 / 0.80 / 0.889 | 0.973 | 0.946 | 0.643 | 0 / 1 | 2 each | $0.118–0.121 | 42.6–66.1 s |
| A-stability, seed 217 | 1.00 / 0.80 / 0.889 | 0.973 | 0.903 | 0.643 | 0 / 1 | 2 | $0.1155 | 36.3 s |
| B0 rule pick | 1.00 / 1.00 / 1.000 | 1.000 | 0.902 | 0.670 | 0 / 0 | 0 | $0 | 4.4 s (load + encode) |
| B0 plateau | 1.00 / 0.80 / 0.889 | 0.973 | 0.916 | 0.660 | 0 / 1 | 0 | $0 | 4.4 s |
| B1 | 1.00 / 0.80 / 0.889 | 0.973 | 0.916 | 0.660 | 0 / 1 | 8 | $0.0325 | 19.3 s (+4.4 s encoder) |

Notes on the table:
- **The B³ CI is 0.91–1.00 for every method.** No method is distinguishable from another on this population.
- Candidate Recall@K is not informative here: 4 warm queries in the stream setting, all found at K 5.

## Sensitivity to the proposed match overrides (not human-approved)

The proposal concerns article `96be03463d894a56`. It gives reference `r00` ("UK and EU scheduled a summit") to `m01`
("scheduled the 20 November summit") instead of `m00` ("Burnham announced plans"). The evidence is in
`data/dev/events/evaluation/review/ambiguous_match_96be03463d894a56.md`. Under the override:
- A and all 5 stability variants: pair F1 1.000, E2 0.679 (= the oracle).
- B0 rule pick: pair F1 0.889, E2 0.634.
- B0 plateau and B1: pair F1 0.75, E2 0.632.

The other two flagged matches (`992d0dc8b5950354`, `f1c562b0873badd9`) are lexically correct. Switching them lowers
every method.

## B1 routing and decisions

Routing (fixed before the run, chosen from the B0 sweep on this set):
- best eligible cosine >= 0.85: join;
- below 0.65: new cluster;
- in between: Gemini.

Of 39 mentions:
- 6 auto-accepted;
- 25 new;
- **8 sent to Gemini (20.5%)**: 8 requests, 0 repairs, 16,434 input / 1,049 output tokens, $0.032519, 2.0–3.1 s each.

Labels: 2 SAME_EVENT, 3 RELATED_EVENT, 9 DIFFERENT_EVENT, 0 UNCERTAIN (14 candidate clusters, one label each).

Diagnostics:
- The EU–China agreement is merged into one cluster, as in the reference's (uncertain) event. B1 differs from B0
  plateau only by adding the MOFCOM statement `338d8…:m01` to that cluster. That mention is unmatched, so the aligned
  scores are identical.
- The Franco-German trade-tool pair (`73481…:m01`, `992d0…:m00`) has cosine 0.637, just below the 0.65 floor. It
  was never sent to Gemini: a routing miss, not an LLM error. The thresholds were not changed after this was seen.
- `96be…:m00` was auto-accepted (0.903) into the UK–EU summit cluster. The same-article rule then kept `96be…:m01`
  out of that cluster, and Gemini linked it as RELATED to Burnham's Commons address.

## Full-LLM stability (S1 seeds, S2 input order)

Seeds:
- The API documents `seed` as best effort: "the model makes a best effort to provide the same response for repeated
  requests". It is not a guarantee of determinism.
- S1 tests run-to-run variation under different seeds with a byte-identical prompt.
- S2 changes the article order. Only the order and the prompt's first line change; the system prompt is the same.

Validity:
- **All 6 Full-LLM runs** (the baseline and 5 variants) had an invalid first answer. Each time the cause was two
  mentions of article `338d8eb3dbf216d4` (the EU and Chinese statements) placed in one cluster; two answers also
  dropped a mention.
- The single repair produced a valid answer every time: 10 requests, $0.592441 in total.

Variation:
- The 6 runs give **exactly two partitions**. They differ only on the EU–China agreement:
  - P1 (baseline, seed 217): an EU-side cluster of 3 and a China-side cluster of 4;
  - P2 (seeds 216 and 218, both shuffles): one cluster of 6, with the MOFCOM statement alone.
- The other 32 mentions are clustered identically in every run.
- ARI between P1 and P2 is 0.659 and B³ F1 0.942. Within each partition, ARI is 1.0.
- P2 agrees better with the reference's uncertain merged event (as-assigned B³ 0.946 vs 0.903).

## Defensible conclusions

1. On this Development set, extraction limits end-to-end quality: every method has E2 0.63–0.68, against a ceiling
   of 0.679.
2. Pretrained BGE-small reaches the same aligned scores as the Full-LLM with zero LLM calls. B1 sends 21% of
   mentions to Gemini at about a quarter of the Full-LLM cost per pass ($0.033 vs $0.118) and lower latency.
3. The Full-LLM is stable except on one hard case. That case is the same-article split that the extraction creates
   and the validator enforces. The method needs its repair request on every run.
4. Nothing here supports a claim of superiority or generalisation.

## Limitations

- The reference is model-made (silver), with no human-approved ground truth. It covers 25 articles; the aligned
  primary population holds 5 SAME_EVENT pairs.
- BGE configurations and B1 thresholds were chosen and evaluated on the same Development set.
- The matching is lexical and provisional. One ambiguous case reorders the methods.
- Uncertain reference mentions, including the largest event, are excluded from the primary aligned metrics.
- Latency is that of single runs, Vertex `global` endpoint, CPU encoder; it is not a benchmark.

## Reproduce

Everything below is offline except the commands marked paid. Paid runs read their answers from the namespace cache,
so re-running them without `--live` costs nothing and reproduces the published runs.

```bash
# from the repository root
P=(docker run --rm -v "$PWD/src/data-processor:/repo/src/data-processor:ro" -v trade-risk-dev-processor-venv:/opt/venv:ro
   -v "$PWD/data/dev:/data" -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/repo/src/data-processor/src -e PROCESSOR_DATA_DIR=/data
   -w /repo/src/data-processor --entrypoint /opt/venv/bin/python)
ADC=(-v "$HOME/.config/gcloud:/root/.config/gcloud:ro" -e GOOGLE_CLOUD_PROJECT -e GEMINI_API_KEY= -e GOOGLE_APPLICATION_CREDENTIALS=)
IMG=trade-risk/data-processor:dev

# B0: inputs, vectors (rag-baseline image, offline), sweep, publish
"${P[@]}" --network none $IMG -m trade_risk_processor.event_cluster.embed_baseline inputs
docker run --rm --network none -e HF_HUB_OFFLINE=1 -v "$PWD/data/dev/events/clustering/bge_small/inputs/558e62bc62216eb0:/io" \
  -v "$PWD/src/data-processor/experiments/event_cluster:/x:ro" --entrypoint python trade-risk/rag-baseline:local /x/bge_embed.py /io
"${P[@]}" --network none $IMG -m trade_risk_processor.event_cluster.embed_baseline sweep \
  --inputs /data/events/clustering/bge_small/inputs/558e62bc62216eb0 --out /data/events/evaluation/bge_sweep.json

# B1: plan (offline), run (paid, cap $0.60), replay from the cache (offline, keeps the published run)
"${P[@]}" --network none $IMG -m trade_risk_processor.event_cluster.selective_llm plan
"${P[@]}" "${ADC[@]}" $IMG -m trade_risk_processor.event_cluster.selective_llm run --live --budget 0.60   # paid
"${P[@]}" --network none $IMG -m trade_risk_processor.event_cluster.selective_llm run

# A-stability: plan, run (paid, cap $1.50), verify and agreement (offline)
"${P[@]}" --network none $IMG -m trade_risk_processor.event_cluster.full_llm_stability plan
"${P[@]}" "${ADC[@]}" $IMG -m trade_risk_processor.event_cluster.full_llm_stability run --live --exp S1 --exp S2   # paid
"${P[@]}" --network none $IMG -m trade_risk_processor.event_cluster.full_llm_stability verify
"${P[@]}" --network none $IMG -m trade_risk_processor.event_cluster.full_llm_stability agreement

# Comparison report (offline; byte-identical on re-run). Add --overrides FILE for the labelled sensitivity section.
"${P[@]}" --network none $IMG -m trade_risk_processor.event_eval.compare \
  --run /data/events/clustering/full_llm/runs/20261114T021546347242Z-54749a \
  --run /data/events/clustering/bge_small/runs/20261119T024146539174Z-6d50e7 \
  --run /data/events/clustering/bge_small/runs/20261119T024146901720Z-c5a79f \
  --run /data/events/clustering/selective_llm/runs/20261119T030733119092Z-0a65d8 \
  $(for r in data/dev/events/clustering/full_llm_stability/runs/*; do echo --run /data/${r#data/dev/}; done) \
  --out /data/events/evaluation/compare_NEW
```

## Spend (observed tokens x catalog price; not reconciled billing)

| Namespace | Requests | USD | Cap |
|---|---|---|---|
| selective_llm (B1) | 8 | 0.032519 | 0.60 |
| full_llm_stability | 10 | 0.592441 | 1.50 |
| **This round** | 18 | **0.624960** | 2.10 |
| full_llm baseline (earlier) | 4 | 0.674255 | 2.00 |

## PR #25 storylines (merged into milestone3; their code unchanged)

PR #25's `storylines.build` writes STUDENT_ASSIGNMENTS rows with one "mention" per story (`<GKGRECORDID>:m00`) and
RELATED_EVENT links between events. Adapter, on our side only:
1. Run their `build` on the Development articles' layer-3 fields.
2. Map `GKGRECORDID` to `article_id` with `eval_articles.parquet` (531/531, both unique).
3. Fill the non-null contract fields their rows leave empty.

Scoring:
- **Article level** (projected): comparable.
- **Storyline level** (RELATED_EVENT components): comparable, approximate.
- **Mention-level event identity: not comparable**, and reported as such. Their features are layer-3 Gemini outputs,
  and the reference is also Gemini-made, so errors may be correlated.

## Before these numbers mean anything

1. Human adjudication: the ambiguous match (review packet above), the 5 R2 adjudication items and the uncertain
   EU–China event.
2. Development reference completion: 18 more articles.
3. A frozen choice of conventions (E2, scope, uncertain treatment, tau), then a single Locked run (Task 7).
