# Reference annotation (Task 2C): Gemini 4 Argon on Vertex AI

Code: `src/data-processor/src/trade_risk_processor/event_reference/`. Tests: `src/data-processor/tests/test_event_reference.py`.

The output is **silver** reference data: model-generated and not human-verified. It is independent of the student
pipeline: the annotator never sees Gemini student extraction output, historical weak labels, L2/L3 output or human
review records.

## Pinned inputs

| Input | Pin |
|---|---|
| Protocol run | `20261113T161932665333Z-6346d0`, by run id and manifest SHA-256; the blind `reference_input.parquet` is re-validated |
| Guideline | `EVENT_IDENTITY_GUIDELINES_v1.1.md`: v1 plus the Task 2C scope decisions (section 7) and the clarifications M1, M8, M9 and L5; embedded verbatim, pinned by SHA-256. v1 is unchanged |
| Prompts and schemas | `ref-r1-v2` and `ref-r2-v2`. The R1/R2 JSON schemas are unchanged from Task 2B |
| Model | `gemini-4-argon`, location `global`, `thinking_level` MEDIUM (the documented default; MINIMAL and `thinking_budget` are rejected on Gemini 4), structured JSON output (`response_json_schema`), seed 215 |
| Prices | Gross list price per 1M tokens (Cloud Billing Catalog, 2026-11-13): $4 input, $20 output; thinking tokens are billed as output. Credits and promotions are not assumed |

Contracts: the frozen v1 `REFERENCE_*` tables are written unchanged. `model_uncertain` and `model_note` go to the
`mention_flags.parquet` sidecar, because changing the shared contracts would conflict with the concurrent Task 3.

## Stages

| Stage | Articles | Budget scope | R2 mode |
|---|---|---|---|
| Pilot | 25 development articles (Task 2A) | `pilot-25`: $25 for R1 and R2 together | exhaustive: N(N−1) directed decisions |
| Development completion | all 43 development articles; the pilot's cached answers are reused at no cost | `development-43`: limit not yet approved | exhaustive |
| Locked reference | 434 locked-evaluation articles, in bounded batches (`--max-new-requests`) | `locked-434`: limit not yet approved | candidates (top-k) plus closure verification |

**Freeze gate:** locked evaluation is refused until `config.FREEZE` equals `inputs.freeze_fingerprint()`, a
fingerprint of the prompts, schemas, guideline, model settings and R2 settings, approved after the development
review. Any later change closes the gate again. Locked outputs are never used for prompt tuning.

## R2 coverage and safety

- **Exhaustive mode:** every mention is judged against every other one, giving N(N−1) directed decisions in ⌈(N−1)/30⌉ requests per anchor. Batches are disjoint and checked for duplicates.
- **Truncated batches:** a batch cut off by `max_output_tokens` is split in two and judged again, down to single candidates.
- **Invalid batches:** a batch still invalid after one re-ask is published. Its pairs carry `missing:` notes; a pair with no valid decision in either direction becomes UNCERTAIN with status `unresolved`, gets an adjudication row, and blocks merges. No missing judgement is dropped.
- **Clustering:** constrained merging. Any non-SAME judgement between two clusters, including UNCERTAIN and unresolved, blocks the merge.
- **Candidates mode:** pairs inside a cluster that were never judged are judged in up to 2 closure rounds. Any still left become unresolved and blocking.
- **Manifest coverage block:** expected directed decisions vs N(N−1), decided, missing, pairs with both directions / one direction / unresolved, split batches, and closure. In exhaustive mode the manifest also reports candidate recall@k.

## Cost control and resume

| Mechanism | Behaviour |
|---|---|
| Hard budget | Pre-checks the worst case of every attempt: input at 2.8 chars/token plus 25%, plus 2 × `max_output_tokens` at the output price |
| Ledger | Append-only and persistent across runs. Each attempt is charged its gross observed cost, 0 for an HTTP error status, or its worst case for an unknown outcome. R1 and R2 are tracked per stage within one scope |
| Retries | The SDK's own retries are disabled. At most 4 attempts per request plus 1 validation re-ask, all budgeted |
| Cache and resume | Answered requests are cached by the hash of the whole request (provider, model, prompt, schema, input, settings); resumes cost nothing for them. Runs publish only when complete and are immutable. A run with the same fingerprint is kept rather than repeated |

## Review packets (Claude Code QA)

`export-review` writes `reference_annotation/review/<export_id>/` once. It contains:
- one packet per sampled article: title, clean text, R1 mentions with evidence, R2 clusters and relations, adjudication items, and review questions;
- `index.json` with provenance and the reason each article was selected;
- a README describing the corrections format.

Selection (`--n 8 --n-random 3` by default):
- Up to n − n_random high-risk articles, in this order: an adjudication item or an uncertain cluster, a mention the annotator marked uncertain, a mention in a multi-article event, several mentions. Within a tier, articles in more adjudication rows come first, then a seeded hash order. An article is skipped while the events of its risk-bearing mentions are already covered by a chosen article, so one multi-article event cannot fill every slot.
- The rest is a reproducible random sample (seeded hash order, seed 215) over every remaining article, including zero-mention articles.

Proposed corrections go to `corrections.proposed.jsonl`, checked with `check-corrections`. Silver runs are never
edited. Only a human-approved correction (`status = human_approved`, with an approver who is not the proposer) can
give a label human-verified status.

## Commands (dev image)

```bash
D='docker run --rm --entrypoint sh -v '"$PWD"'/src/data-processor:/repo/src/data-processor:ro -v '"$PWD"'/docs:/repo/docs:ro -v '"$PWD"'/src/data-collector/dev:/repo/src/data-collector/dev:ro -v trade-risk-dev-processor-venv:/opt/venv:ro -v '"$PWD"'/data/dev:/data -v '"$HOME"'/.config/gcloud:/root/.config/gcloud:ro -e GOOGLE_CLOUD_PROJECT -e PYTHONPYCACHEPREFIX=/tmp/pyc -e PYTHONPATH=/repo/src/data-processor/src trade-risk/data-processor:dev -c'
$D "python -m trade_risk_processor.event_reference.cli plan --count-tokens"        # free
$D "python -m trade_risk_processor.event_reference.cli r1 --live"                   # paid, pilot-25
$D "python -m trade_risk_processor.event_reference.cli status"
$D "python -m trade_risk_processor.event_reference.cli r2 --live --r1-run <R1_RUN_ID>"   # paid, same scope
$D "python -m trade_risk_processor.event_reference.cli export-review --r1-run <R1> --r2-run <R2> --n 8"
```
