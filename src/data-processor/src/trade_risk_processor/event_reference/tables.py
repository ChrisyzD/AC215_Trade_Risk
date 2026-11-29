"""Sidecar tables of the reference runs. The frozen v1 contracts (event_protocol.contracts: REFERENCE_ARTICLES,
REFERENCE_MENTIONS, REFERENCE_CLUSTERS, REFERENCE_RELATIONS, COST_LEDGER) are written unchanged; what v1 has no field
for lives here, keyed by the same ids, so adopting the v1.1 proposal later is a column move, not a re-annotation."""

import pyarrow as pa

from trade_risk_processor.event_protocol.contracts import _f

# R1: the model's own uncertainty (v1.1 proposal: model_uncertain, model_note) and validation warnings per mention
MENTION_FLAGS = pa.schema([
    _f("reference_mention_id", pa.string(), False, "joins REFERENCE_MENTIONS"),
    _f("model_uncertain", pa.bool_(), False, "the annotator was unsure the mention is valid or of its boundary"),
    _f("model_note", pa.string(), True, "the annotator's one-sentence note"),
    _f("warnings", pa.list_(pa.string()), False, "validation warnings of the mention"),
])

# One row per request of a stage (R1: per article and round; R2: per anchor batch and round)
CALLS = pa.schema([
    _f("stage", pa.string(), False, "r1 | r2"),
    _f("item", pa.string(), False, "R1: article_id; R2: anchor reference_mention_id"),
    _f("round", pa.int32(), False, "0 = first answer, 1.. = re-asked with validation errors"),
    _f("request_key", pa.string(), False, "cache key (hash of the whole request)"),
    _f("status", pa.string(), False, "ok | budget_stopped | api_error | offline"),
    _f("cached", pa.bool_(), False, "answered from the response cache (no spend in this run)"),
    _f("attempts", pa.int32(), False, "HTTP attempts made in this run"),
    _f("finish_reason", pa.string(), True, "the response's finish reason (STOP, MAX_TOKENS, SAFETY, ...)"),
    _f("model_version", pa.string(), True, "model version the response reported"),
    _f("prompt_tokens", pa.int64(), True, "usage prompt_token_count (cached tokens included)"),
    _f("cached_tokens", pa.int64(), True, "usage cached_content_token_count (implicit cache)"),
    _f("output_tokens", pa.int64(), True, "usage candidates_token_count (answer)"),
    _f("thinking_tokens", pa.int64(), True, "usage thoughts_token_count (billed as output)"),
    _f("cost_usd", pa.float64(), True, "gross cost at config.PRICING (cached responses too)"),
    _f("spent_this_run_usd", pa.float64(), False, "charged to the ledger by this run for this request"),
    _f("errors", pa.list_(pa.string()), False, "validation errors of the answer"),
])

# R2: every directed judgement, as returned
R2_DECISIONS = pa.schema([
    _f("anchor", pa.string(), False, "reference_mention_id judged from"),
    _f("candidate", pa.string(), False, "reference_mention_id judged"),
    _f("relation", pa.string(), True, "RELATIONS; null when the request failed"),
    _f("reason", pa.string(), True, "the annotator's reason"),
    _f("request_key", pa.string(), False, "the request"),
])

# R2: the deterministic lexical candidate ranking (for the candidate-recall diagnostics)
R2_CANDIDATES = pa.schema([
    _f("anchor", pa.string(), False, "reference_mention_id"),
    _f("candidate", pa.string(), False, "reference_mention_id"),
    _f("score", pa.float64(), False, "TF-IDF cosine + entity_weight x entity Jaccard"),
    _f("rank", pa.int32(), False, "1 = most similar, among all other mentions"),
    _f("forced", pa.bool_(), False, "same article or same duplicate component"),
    _f("judged", pa.bool_(), False, "sent to the annotator in this run"),
])

# R2: merges refused because a cross pair was judged not SAME_EVENT, and direction conflicts
ADJUDICATION = pa.schema([
    _f("kind", pa.string(), False, "blocked_merge | direction_conflict | uncertain_pair | missing_decision"),
    _f("mention_a", pa.string(), False, "reference_mention_id"),
    _f("mention_b", pa.string(), False, "reference_mention_id"),
    _f("detail", pa.string(), False, "why it needs a human or stronger-model decision"),
])

