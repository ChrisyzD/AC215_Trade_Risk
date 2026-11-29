# Task 4A: Full-LLM event clustering baseline (Development)

Status: **working, reproducible baseline with one validated run on the Development partition.** Quality metrics
(B³ / pairwise precision, recall, F1) are **pending**: they need the independent reference clusters (Task 2), which
were not read for this task. No Locked-evaluation data was read or clustered.

## 1. Pipeline

```
GDELT articles ─► L1–L3 policy filter ─► full text + chunks (pinned runs 8138c3 / 748a91)
   ─► Gemini 3.8 Flash extraction, extract-v2 (Development run 6e7729: 43 articles, 39 mentions)
   ─► Full-LLM clustering, cluster-full-llm-v1 (this task)
        one global request: all 39 mentions + article metadata + supporting chunks
        ─► JSON {clusters, uncertain_mentions, cluster_relations}
        ─► validation (exact coverage, no unsafe merge) ─► at most 1 repair request
        ─► stable canonical ids ─► immutable run (STUDENT_ASSIGNMENTS + cost ledger)
```

The research alternative (fine-tuned encoder → candidate retrieval → selective LLM) replaces the single global request;
this run is the cost and behaviour reference it will be compared with.

- Code: `src/data-processor/src/trade_risk_processor/event_cluster/full_llm.py`
  (`python -m trade_risk_processor.event_cluster.full_llm dry-run | count-tokens | run --live | verify`)
- Tests: `src/data-processor/tests/test_event_cluster_full_llm.py` (18 offline tests, fake client, no model call)
- Runner (Docker, Vertex ADC): `src/data-processor/experiments/event_cluster/run_full_llm.sh`
- Run: `data/dev/events/clustering/full_llm/runs/20261114T021546347242Z-54749a/`
  (manifest SHA-256 `ccaaa128208d4e000d73ce5ddb035c71be764fb22c9367f7c94992ea373e19b1`)

### Method

- **Input** (deterministic order: article first-seen time, article id, mention index): per article its title, source,
  first-seen time and page date. For each mention it gives the exact `event_mention_id`, description, modality,
  primary flag, evidence confidence, event and effective dates, and supporting chunk ids. Each article also shows the
  union of its mentions' supporting chunks (54 chunks, at most 1,600 characters each).
- **Prompt** `cluster-full-llm-v1` restates the event-identity rules (guidelines v1.1, sections 3–4):
  - SAME_EVENT requires the same actor, action and stage, object and occurrence.
  - RELATED_EVENT (other stage, response, modification, reaction) and SAME_TOPIC stay separate.
  - Singletons are normal.
  - Doubtful assignments are kept in their most likely cluster and listed in `uncertain_mentions`.
- **Model**: Vertex AI `gemini-3.8-flash` (global endpoint), seed 215, `thinking_level=LOW`,
  `max_output_tokens=32768`, structured JSON output (pydantic schema).
- **Pins**: inputs are pinned by run id and manifest SHA-256, never through `CURRENT.json`:
  - protocol `6346d0` (`6f68736f…`);
  - extraction `6e7729` (`ef25be20…`);
  - dataset `8138c3` and text `748a91`, which the extraction manifest names.

  The loader refuses any article outside the `development` partition. It also refuses a text SHA-256 mismatch or a
  chunk outside its own article.
- **Stable identifiers**: `canonical_event_id = "ev-" + sha256(sorted member ids)[:12]`. The same member set gets the
  same id in any run, whatever keys the model used. Clusters are ordered by their first member.

## 2. Dataset

| | Count |
|---|---|
| Development articles (protocol `6346d0`) | 43 |
| Articles with ≥ 1 mention / no event | 26 / 17 |
| Event mentions clustered | **39** |
| Articles with 1 / 2 / 3 mentions | 14 / 11 / 1 |
| Input tokens (countTokens, single prompt) | 21,181 |

## 3. Results (run `54749a`)

| Metric | Value |
|---|---|
| Canonical event clusters | **29** |
| Cluster sizes (mentions: clusters) | 1: 23, 2: 3, 3: 2, 4: 1 |
| Singletons | 23 (59% of mentions) |
| Multi-mention clusters | 6 (all of them multi-article), holding 16 mentions |
| RELATED_EVENT links between clusters | 4 |
| Mentions flagged uncertain (model or guard) | 0 |

Multi-article clusters:

| Cluster | Mentions / articles | Label (model) |
|---|---|---|
| `ev-16abccfc192a` | 4 / 4 | China MOFCOM statements on vehicle trade consensus and quota principles with EU |
| `ev-3e1dfd8c0bbb` | 3 / 3 | US and Russia agree on Russian diesel exports / US sanctions suspension |
| `ev-7b22348b790a` | 3 / 3 | EU and China reach preliminary agreement on hybrid vehicle export limits and tariffs |
| `ev-2b14c72be39a` | 2 / 2 | Germany and France propose EU rapid unilateral trade-defence instrument |
| `ev-f076c6f4d836` | 2 / 2 | UK and EU schedule bilateral summit for November 20 in Brussels |
| `ev-785b7e0a93bf` | 2 / 2 | Burnham addresses Commons on seeking new EU deals and raising Made in Europe concerns |

RELATED_EVENT links the model kept separate:
- the Franco-German trade tool and the Chinese industry association's countermeasure pledge;
- the US–Russia diesel deal and Russia's partial lifting of diesel export restrictions;
- the two EU–China vehicle clusters;
- the UK–EU summit and Burnham's Commons address.

### Unresolved and doubtful cases

- **The model flagged no uncertain assignment.** A count of 0 is more likely overconfidence than certainty. The
  soft guards (speculative merged with non-speculative; stated event dates more than 3 days apart) did not fire either.
- **Same-article merges (rejected by validation).** The first answer merged two mentions of the same article twice:
  - `f1c562b0873badd9`: the US–Russia diesel deal and Russia's partial lifting of its diesel export ban;
  - `338d8eb3dbf216d4`: the EU commissioner's and China's MOFCOM statements on the vehicle deal.

  The repair answer split them. The diesel case is a correct split: Russia's lifting is a different actor and action,
  i.e. RELATED.
- **Likely over-split, to review.** To satisfy the same-article rule for `338d8…`, the repaired answer divided the
  EU–China hybrid-vehicle agreement into an EU-side cluster (`ev-7b22…`, 3 mentions) and a China-side cluster
  (`ev-16ab…`, 4 mentions). Both sides may describe one underlying agreement. In that case the two clusters are one
  event, and the hard "never merge mentions of one article" rule is too strict when the extraction makes one mention
  per speaking party. This is the main question for the reference comparison.

## 4. Validation

Every answer is parsed against the schema and checked by `validate`:
- every input mention id appears exactly once;
- no unknown or duplicate ids;
- unique cluster keys and no empty clusters;
- no two mentions of one article in a cluster;
- relations point to two different existing clusters;
- the response did not stop with `MAX_TOKENS`.

`verify` passed all 11 checks (offline, after the run):
- `run_valid`, `pins_unchanged`, `input_unchanged` (prompt SHA-256 `a9c7620c…`);
- `stored_answer_revalidates`, `exact_coverage` (39/39), `assignments_rebuild`;
- `clusters_consistent`, `no_same_article_merge`, `decisions_match`;
- `ledger_matches_spend`, `within_budget`.

The repo tests `test_event_extraction.py` and `test_runs.py` still pass (53 together with the new tests). Every other
event-data file stayed byte-identical (733 files checked before and after).

## 5. Tokens, cost and latency

Prices: Vertex catalog $1.50 / $7.50 per 1M input / output tokens. Costs are observed tokens × catalog price, not
reconciled billing.

| Request | Status | Input | Output | Thinking | Cost | Latency |
|---|---|---|---|---|---|---|
| run `54749a` attempt 0 | invalid (2 same-article merges) | 21,783 | 3,646 | – | $0.060020 | 24.1 s |
| run `54749a` attempt 1 (repair) | **valid** | 21,879 | 3,295 | – | $0.057531 | 21.5 s |
| **Successful baseline run** | | 43,662 | 6,941 | 0 | **$0.117551** | 45.6 s wall |
| failed run `2d2281` (not published), 2 requests | `thinking_level=HIGH`: 31.4k thinking tokens hit the 32,768 output cap, JSON truncated (`MAX_TOKENS`) | 43,616 | 2,592 | 62,912 | $0.556704 | 332 s |

- The budget guard reserved the worst case before each request against a namespace budget of $2.00. Total spent:
  **$0.674255** (4 requests). The append-only ledger is `data/dev/events/clustering/full_llm/spend_ledger.jsonl`.
- Clustering cost per mention: $0.0030 for the successful run, or $0.0015 per request.

### Extraction + clustering (Development, 43 articles)

| Stage | Cost |
|---|---|
| Gemini extraction, run `6e7729` (45 requests; gross, cached requests included) | $0.232633 |
| Full-LLM clustering, successful run `54749a` | $0.117551 |
| **Pipeline cost per pass** | **$0.350184** (≈ $0.0081 per article) |
| Actually spent on Development clustering, including the failed HIGH-thinking run | $0.674255 |

## 6. Limitations

1. **No quality numbers yet.** Precision, recall and F1 need the independent reference clusters (Task 2). This report
   gives none.
2. **A tiny sample**: 39 mentions, a single day (2026-10-12). Global one-shot clustering fits in one ~22k-token
   prompt here. Prompt size and output grow linearly with the number of mentions, and the pairwise reasoning space
   grows quadratically. Beyond a few hundred mentions the approach hits context and output limits, which is the
   motivation for the encoder pipeline.
3. **The same-article rule is a hard constraint.** It prevents real unsafe merges (the diesel case), but it may force
   over-splits when the extraction emits one mention per party for one agreement (the EU–China case).
4. **Uncertainty is under-reported**: 0 of 39 flagged. Model self-reports are not calibrated, and `confidence` stays
   null in `STUDENT_ASSIGNMENTS`.
5. **Single sample**: one seed, `thinking_level=LOW`, and the result depends on the repair answer. Run-to-run
   stability has not been measured.
6. Cluster labels and rationales are model text, useful for review only and not used as identity evidence.

## 7. Next steps

1. Score this run against the Development reference clusters once Task 2 publishes them: B³ and pairwise P/R/F1, with
   UNCERTAIN pairs reported separately. Then review the EU–China split.
2. Decide whether the same-article rule should be relaxed: allow a merge when two same-article mentions describe one
   agreement from both parties.
3. Measure stability: repeat the request with other seeds, or with shuffled input order, and compare the partitions.
4. Use this run's cost and latency (~$0.12 and ~46 s for 39 mentions, one request plus one repair) as the reference for
   the encoder + selective-LLM pipeline (Tasks 5–6). Locked clustering runs only under the frozen Task 7 protocol.

## Reproduce

```bash
# from the repository root (Docker image trade-risk/data-processor:dev, venv volume trade-risk-dev-processor-venv)
bash src/data-processor/experiments/event_cluster/run_full_llm.sh dry-run       # offline: pins, input size, estimate, budget
bash src/data-processor/experiments/event_cluster/run_full_llm.sh count-tokens  # free countTokens via Vertex ADC
bash src/data-processor/experiments/event_cluster/run_full_llm.sh run           # paid: 1 request + at most 1 repair
bash src/data-processor/experiments/event_cluster/run_full_llm.sh verify        # offline checks of the selected run
```

The responses are cached in `data/dev/events/clustering/full_llm/llm_cache/`. A repeated `run` without `--live`
answers from the cache, and the selected run stays as it is.
