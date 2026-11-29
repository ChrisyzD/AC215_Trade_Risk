"""Pins, model settings, prices, budget scopes and the locked-evaluation freeze gate of the reference annotation
(Task 2C: Gemini 4 Argon on Vertex AI). Every value that shapes a request or a selection is part of a fingerprint."""

from pathlib import Path

from trade_risk_processor import config as proc

VERSION = "reference-v2"
OUT_ROOT = proc.DATA_DIR / "events" / "reference_annotation"   # <partition>/<stage>/runs, cache/, ledger/, review
REPO_ROOT = Path(__file__).resolve().parents[5]                # /repo in the dev image (docs mounted read only)

# The frozen evaluation protocol run (Task 1B): read by run id, never through CURRENT.json
PROTOCOL = {"dir": "events/eval_protocol", "run_id": "20261113T161932665333Z-6346d0",
            "manifest_sha256": "6f68736fe27789b2f635dd5be8154600350b9b5b79c30af66e83372b9083f6f3"}

# The guideline the prompts embed verbatim: v1 plus the scope decisions of Task 2C (docs/event-protocol/)
GUIDELINE = {"version": "event-identity-v1.1", "path": "docs/event-protocol/EVENT_IDENTITY_GUIDELINES_v1.1.md",
             "sha256": "c898c4bb3b8dd948af0b673398172b900dbc98d14546bb5d9eb80a4d6a8b602b"}

PARTITIONS = ("development", "locked_evaluation")

# The 25-article pilot (Task 2A, section 6): development only
PILOT_IDS = (
    "532bc2c45e72fe58", "86e2d3395208e9d3", "26b2292dff3fc181", "18e9d466f4567b94", "338d8eb3dbf216d4",
    "73481bf07fa441fb", "992d0dc8b5950354", "82f964cf4c6a851e", "e3beb5515791ba96", "b3a0c584bde2b29f",
    "faebfb8ed10e8ef1", "7157aafe6cd4dced", "c024693ea98e6865", "f1c562b0873badd9", "8d4c6a8fe349c340",
    "96be03463d894a56", "6fdb2d62b56138a3", "6b3742dead5a5f08", "25193e7fa6fe2401", "5dd0a69237d60636",
    "fe8d27899b1e4c42", "1aefc71c0cec7f7d", "e1fcb034c914e372", "6d22a55ba04402d1", "6fa214cd4180dd51",
)

# Gemini 4 Argon on Vertex AI (google-genai, application default credentials). Verified 2026-11-13: publisher model
# publishers/google/models/gemini-4-argon is GA; thinking levels LOW, MEDIUM (default), HIGH (MINIMAL and
# thinking_budget are 400s on Gemini 4). MEDIUM: the documented default; LOW risks shallow identity decisions,
# HIGH roughly multiplies thinking-token spend without evidence yet that it is needed (revisit after the pilot).
LLM = {
    "provider": "vertex-gemini", "location": "global", "model": "gemini-4-argon",
    "thinking_level": "MEDIUM",
    "max_output_tokens": {"r1": 8192, "r2": 8192},
    "seed": 215,
    "api_attempts": 4,                    # our HTTP attempts per request; the SDK's own retries are disabled
    "backoff_s": 4.0,
    "validation_retries": 1,              # re-asks with the validation errors (each a new, budgeted request)
    "timeout_s": 600.0,
}

# USD per 1M tokens, Vertex AI standard online, global endpoint: Cloud Billing Catalog API, service C7E2-9256-1C43,
# SKUs "Gemini 4 Argon Global Text Input - Online Predictions" (4.00), "... Text Output - Online Predictions" (20.00),
# "... Text Input Caching Online" (0.20); read 2026-11-13; one tier (no long-context price). These are gross list
# prices: any introductory discount or credit is applied after billing and is NOT assumed here. Thinking tokens are
# billed as output. Implicitly cached input is charged at the full input price in the ledger (conservative).
PRICING = {"gemini-4-argon": {"input": 4.00, "output": 20.00, "cached_input": 0.20}}
PRICING_SOURCE = {"url": "https://cloudbilling.googleapis.com/v1/services/C7E2-9256-1C43/skus",
                  "checked": "2026-11-13", "endpoint": "global", "tier": "standard online, list price"}

# Budget scopes: each a hard USD limit summed over every attempt ever recorded in its ledger (R1 and R2 together;
# each line carries its stage). None = not approved: live runs refuse the scope.
SCOPES = {
    "pilot-25": {"partition": "development", "limit_usd": 25.0},
    "development-43": {"partition": "development", "limit_usd": None},
    "locked-434": {"partition": "locked_evaluation", "limit_usd": None},
}
BUDGET = {"chars_per_token": 2.8, "input_margin": 0.25,
          "output_cap_factor": 2}   # worst case assumes max_output_tokens may exclude thinking tokens

# Locked evaluation stays closed until prompts and settings are frozen on development: FREEZE must equal
# run.freeze_fingerprint() as approved after the development review. None = closed.
FREEZE = None

# Offline estimate (no tokenizer call); `plan --count-tokens` replaces input estimates with the free CountTokens API
ESTIMATE = {"chars_per_token": {"expected": 3.5, "conservative": 2.8},     # Gemini: 3.57 measured on the 3.8 pilot
            "r1_output": {"expected": 700, "conservative": 1500},          # answer tokens per article
            "r1_thinking": {"expected": 2000, "conservative": 5000},       # thinking tokens per article (MEDIUM)
            "mentions_per_article": {"expected": 1.2, "conservative": 2.0},
            "r2_output_per_candidate": 50, "r2_thinking": {"expected": 1500, "conservative": 4000},
            "retry_rate": {"expected": 0.05, "conservative": 0.20}}

# R2 candidate retrieval and judging
R2 = {"mode": {"development": "exhaustive", "locked_evaluation": "candidates"},
      "candidate_k": 15,          # candidates mode: top-k lexical neighbours (plus same article and duplicate copies)
      "batch": 30,                # candidates per request
      "recall_k": (5, 10, 15, 20, 30),
      "entity_weight": 0.2,
      "closure_rounds": 2}        # candidates mode: judge unjudged pairs inside a cluster before trusting it


def guideline_path() -> Path:
    return REPO_ROOT / GUIDELINE["path"]
