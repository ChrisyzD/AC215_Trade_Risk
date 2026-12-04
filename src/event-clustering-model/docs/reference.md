# Reference and training dataset contracts

## Lineage

Layer 3 -> Event Extractor runs -> research cohort filtering -> frozen mentions/full passages -> candidate pairs -> provider judgments
and closure -> reference reconstruction -> exported training pairs. Mention ids remain `<article_id>:mNN` for Policy and `:dNN` for
Disruption. Descriptions and cited chunks come from extraction; annotators assign identity and validity without rewriting mentions.
Production consumes daily Extractor runs directly and never applies these research filters.

The original Policy extraction runs contain 1,919 mentions; the frozen cohort retains 1,803. The 116 exclusions are 73 mentions from
within-day duplicate articles, 41 from train overlap-proxy exclusions and 2 from tier-C rescue controls outside the A/B cohort. IDs and
source fields of the retained mentions match extraction. Train/validation/test contain 617/663/523 Policy mentions. Research passages
store full cited chunk text, unlike the shortened evidence field in the mention table.

## Immutable releases

| Artifact | Location under `data/dev/events/identity_v2/` | Identity |
|---|---|---|
| Policy mentions | `mentions/runs/20261130T205933629918Z-0a6a99` | manifest SHA `02d5b785cdce8979fba4d3a2d7093e8c15c8cfe9252b5bda89155eea792ca77f` |
| Training pairs | `reference/v2/exports/train-bge-v1/runs/20261202T143428606589Z-fefba1` | manifest SHA `265aa28c02b00b96d53faf94a5d42cc71fb1d3598896bbaa7d2b169ddcc7aa69` |
| Validation references | `reference/v2/exports/validation-reference-v2/{opus,grok}/published_validation` | separate annotator references, pinned manifests |
| Policy Test reference | `reference/v2/exports/policy-test-reference-v1/unified/published_test` | sealed; not used for training/selection |

Every CURRENT pointer names an immutable run and manifest hash; manifests name output hashes and upstream plans/shards. These files,
partition assignments, cached judgments and ledgers remain authoritative and are not moved by component separation.

## Reference reconstruction and evaluation

`SAME_EVENT` is a must-link; RELATED_EVENT/SAME_TOPIC/UNRELATED are cannot-links. UNCERTAIN, missing/conflicting judgments and invalid
endpoints are unknown, not negatives. Contradictory components remain unresolved. The evaluation builder publishes only sufficiently
supported components; it does not automatically repair inconsistent annotator decisions. Each prediction must cover the full frozen
population before both reference and prediction are projected to the declared eligible set.

Validation references assign 422/663 Opus and 427/663 Grok mentions; 367 are jointly eligible. Excluded mentions concentrate in large
components, so results on the joint set do not describe large-event performance. References are LLM silver labels, not human gold.
Train/validation event overlap is a reported limitation, not grounds to alter frozen splits after annotation.

## `train-bge-v1`

617 train mentions, 17,642 annotated pairs, 16,397 eligible pairs: 10,333 positives, 5,575 hard negatives and 489 easy negatives.
1,245 pairs are excluded for invalidity, uncertainty or conflict. The 879 never-judged transitive positive pairs are separate and excluded.
Missing judgments never become negatives. Pair fields preserve provider/model/shard/round and direct/closure provenance.

There are 53 constrained multi-article events and 36 positive components. The original 60-event gate was **not met**; a documented,
dataset-specific owner exception permits exploratory training without changing the general threshold. One component contains 84% of
eligible cross-article positives, and explicit negatives occur inside positive components. Do not treat connected components as
uncontested event classes or implicit in-batch negatives. The dataset text is `description | title`; comparisons must record the actual
encoder text variant (the historical BGE baseline used `desc`). The source dataset manifest remains the detailed schema/weights record.

Of the 17,642 pairs, 17,484 have one provider and only 158 have two. There are 10,326 eligible cross-article positive pairs (seven
additional positives are same-article). The positive components contain 2,893 explicit hard-negative pairs. Component-balanced positive
weights sum to 36; the stricter within-constrained-event weights sum to 53. These are sampling definitions, not evidence of correctness.
The immutable training manifest records source plan fingerprint `8bad39657ba8725b98cc473933d60157ce84114be220228bbede73769e4b16dc`
and shard manifests `train-v1`/`train-v2`, including superseded-provider exclusions and the original readiness exception.
