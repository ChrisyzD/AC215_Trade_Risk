"""Settings of the event-identity reference v2. Everything lives under <DATA_DIR>/events/identity_v2 (ROOT); the
20261012 protocol, the expansion cohorts and earlier reference runs are read through pinned runs and never written."""

from trade_risk_processor import config as proc

VERSION = "event-identity-ref-v2"
ROOT = proc.DATA_DIR / "events" / "identity_v2"
SEED = "identity-v2-215"                       # sha256(f"{SEED}|{purpose}|{key}") orders every draw

# ---------------------------------------------------------------- cohort and partitions
# Temporal order: train < validation < test. Decided and frozen before any reference label exists.
PARTITION_OF_DAY = {"20261012": "train", "20261026": "validation", "20261109": "validation", "20261116": "test"}
TIERS = ("A_core", "B_adjacent")
# Label-independent proxies for a train article that may report an event of a later partition. They read texts,
# titles and layer-3 fields only; no reference label, mention, embedding or cluster.
PROXY = {"title_jaccard": 0.5, "title_min_tokens": 4, "measure_jaccard": 0.6, "measure_min_tokens": 2}

# Pinned sources (run id + manifest SHA-256): never followed through CURRENT.json
PROTOCOL = {"dir": "events/eval_protocol", "run_id": "20261113T161932665333Z-6346d0",
            "manifest_sha256": "6f68736fe27789b2f635dd5be8154600350b9b5b79c30af66e83372b9083f6f3"}
S1_SELECTION = {"dir": "events/expansion_v1/cohorts/s1/selection", "run_id": "20261119T175106563960Z-6dd29c",
                "manifest_sha256": "652f8f3d212f53ab025568114f51b1c5536c505fb5ff5faae31331477acffda7"}
EXTRACTIONS = {                                # extract-v2 runs already paid for; same model, prompt and schema
    "dev_20261012": {"dir": "events/gemini_extraction/development", "run_id": "20261113T173358453643Z-6e7729"},
    "locked_20261012": {"dir": "events/gemini_extraction/locked_evaluation", "run_id": "20261114T002235693183Z-283ca4"},
    "s1": {"dir": "events/expansion_v1/cohorts/s1/extraction", "run_id": "20261119T182219160192Z-2f032e"},
}
EXTRACT_PROMPT_SHA = "c96251d8abc252050afca78e79b6cfdd82b19e2fabf50c55173e076f6aff6676"
EXTRACT_SCHEMA_SHA = "0b524535b53e50d6f61e9e3861e9bbc6c740b0e31da904d8a315b782993311e3"
EXTRACT_CAP_USD = 5.0                          # cumulative, over every invocation of the new extraction namespace

# ---------------------------------------------------------------- mention rendering
ANCHOR_EVIDENCE = {"chunks": 3, "chars": 1400}
CANDIDATE_EVIDENCE = {"chunks": 1, "chars": 550}
MENTION_EVIDENCE_CHARS = 900                  # what the frozen mention table itself keeps of a chunk

# ---------------------------------------------------------------- candidates (no BGE anywhere)
# Per mention, over all other mentions of the cohort, no date window. A pair is a candidate if either side lists it.
CANDIDATES = {"lex_word": 15, "char": 8, "entity": 8, "block": 5, "embed": 10,
              "soft_cap": 40}                  # soft cap per mention; mandatory pairs are never counted or cut
EMBED_MODEL = {"name": "intfloat/e5-base-v2", "prefix": "query: "}   # not BGE; optional, absent -> signal recorded off
CATALOG = {"window": 120, "overlap": 40}

# ---------------------------------------------------------------- judging
GUIDELINE = {"version": "event-identity-v1.2", "file": "EVENT_IDENTITY_GUIDELINES_v1.2.md",
             "sha256": "a453340cb368c7bd89909762b66b1af00f85e8c14cd4bb03584b834e961f53ba"}
# Disruption extension (additive; Policy x Policy requests, guideline and cache keys are untouched). v1.3 = v1.2 verbatim +
# section 9; used only for requests whose anchor or a candidate is a Disruption mention. `status: draft` blocks live requests
# until the guideline is approved (set to "frozen" together with the final sha256).
GUIDELINE_DISRUPTION = {"version": "event-identity-v1.3", "file": "EVENT_IDENTITY_GUIDELINES_v1.3.md",
                        "sha256": "120725570186395d1507b29044044dcb6bb299d4fe64288959a04d1d03a3aa6a", "status": "frozen"}
EVENT_TYPES = ("policy", "disruption")
BATCH = 25                                     # candidates per request
CLOSURE_ROUNDS = 3
MAX_UNITS_PER_ADJUDICATION = 60

# Providers. `price` is USD per 1M tokens charged by the ledger (thinking billed as output).
PROVIDERS = {
    "argon": {"kind": "vertex-gemini", "family": "google", "model": "gemini-4-argon", "location": "global",
              "thinking": "HIGH", "max_output_tokens": 24576, "timeout_s": 600.0,
              "price": {"input": 4.0, "output": 20.0}, "price_source": "Cloud Billing Catalog 2026-11-13"},
    "grok": {"kind": "vertex-openapi", "family": "xai", "model": "xai/grok-4.20-reasoning", "location": "global",
             "max_output_tokens": 24576, "timeout_s": 600.0,
             "rpm": 2.4,                        # quota 3 requests and 16,000 input tokens a minute (2026-11-30); measured 2.1 a minute
             # xAI lists 1.25 / 2.50; price sites report 2 / 6 for Vertex; no official page could be read. Higher one charged
             "price": {"input": 2.0, "output": 6.0}, "price_source": "third-party report for Vertex, 2026-11-30, unverified"},
    # One annotator, two transports of the same model, prompt, schema and effort; every answer records its transport
    "opus": {"kind": "anthropic-api", "family": "anthropic", "model": "claude-opus-5-5", "effort": "xhigh",
             "max_output_tokens": 32000, "timeout_s": 900.0,
             "price": {"input": 4.0, "output": 20.0}, "price_source": "Anthropic list price 2026-11"},
    "opus_cli": {"kind": "claude-cli", "family": "anthropic", "model": "claude-opus-5-5", "effort": "xhigh",
                 "max_output_tokens": 32000, "timeout_s": 900.0,
                 "price": {"input": 4.0, "output": 20.0}, "price_source": "list price; CLI runs on the user's plan"},
    "fable_cli": {"kind": "claude-cli", "family": "anthropic", "model": "claude-fable-5-2", "effort": "high",
                  "max_output_tokens": 32000, "timeout_s": 1200.0,
                  "price": {"input": 8.0, "output": 40.0}, "price_source": "list price; CLI runs on the user's plan"},
}
# Supplemental Train annotators outside the frozen v2 plan (see shards.py). Never an annotator of the plan, never Gemini.
# Price: a conservative ceiling, about 2x the third-party listing for Vertex ($0.30 / $1.20); no Google price page was readable.
SUPPLEMENTAL_PROVIDERS = {
    "deepseek": {"kind": "vertex-openapi", "family": "deepseek", "model": "deepseek-ai/deepseek-v4.1-flash-1017-maas",
                 "location": "global", "reasoning_effort": "high", "max_output_tokens": 24576, "timeout_s": 600.0,
                 "price": {"input": 0.6, "output": 2.4},
                 "price_source": "ceiling (2x a third-party Vertex listing, unverified); thinking is billed as output"},
}
# Operational, outside the plan: quota 3 requests and 16,000 input tokens a minute (2026-11-30). Paced at 15,500 a third of the
# requests still got 429 and 1.2 a minute succeeded over 4.5 h, so it is paced at what really passes
QUOTA = {"xai/grok-4.20-reasoning": {"rpm": 2.8, "tpm": 11000, "chars_per_token": 4.2}}
RUN = {"workers": 8, "api_attempts": 8, "backoff_s": 4.0, "backoff_max_s": 120.0, "validation_retries": 1,
       "circuit_failures": 3, "circuit_pause_s": 600.0, "circuit_max_pauses": 12}
BUDGET = {"chars_per_token": 2.8, "input_margin": 0.25}
