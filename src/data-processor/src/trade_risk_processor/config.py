"""Processor settings. Constants all defined here. Anything that differs per environment comes from env vars."""

import os
from pathlib import Path

# Storage: reads the collector's clean Parquet, writes one folder per day. Not <data>/layer1: that is where
# layer1-eval keeps its frozen weeks (LAYER1_DATA_DIR defaults to $COLLECTOR_DATA_DIR/layer1)
DATA_DIR = Path(os.environ.get("PROCESSOR_DATA_DIR", "data"))
CLEAN_DIR = DATA_DIR / "clean/gkg"
OUT_DIR = DATA_DIR / "processed/layer1"
OUT2_DIR = DATA_DIR / "processed/layer2"     # one folder per day, plus jev/ (the answer cache) and weekly/ (monitoring)

# Stamped into every manifest so each output names the code that made it (set from the git SHA at build time)
CODE_VERSION = os.environ.get("CODE_VERSION", "dev")

# The collector writes one batch every 15 min, named by its UTC time; only days with every batch are processed
BATCH_MINUTES = 15

# The layer-1 method (experiments/layer1/FINAL.md) and the fingerprints it was accepted with on the test week:
# layer1_eval's method fingerprint, and one of the jev_lab/inputs.py parts it uses (DISRUPTION_KW, slug), which that
# fingerprint does not cover. tests/test_layer1.py fails when either changes.
METHOD = "mine_vocab_x"
FINGERPRINT = "abb84651834f"
DISRUPTION_FINGERPRINT = "24bed135eb3b"

# Layer 2 (experiments/layer2/QUESTION_SETS.md, step 5): Jev answers v2_mean's questions (v2_scope's) on every article
# layer 1 passes, and an article is kept when its score reaches THRESHOLD. The fingerprint covers the questions, the
# inputs and the Jev model; the score source covers score(). tests/test_layer2.py fails when either changes.
LAYER2_SET = "v2_mean"
# Who scores layer 2: "student", the model distilled from Jev's answers and served by src/model-deploy (student.py), or
# "jev", the TypeSafe service it imitates (TYPESAFE_API_KEY). The student is the default since 2026-11-28. The two
# write runs and caches under different fingerprints, so switching never reuses the other's scores.
LAYER2_SCORER = os.environ.get("LAYER2_SCORER", "student")
if LAYER2_SCORER not in ("student", "jev"):
    raise SystemExit(f"LAYER2_SCORER={LAYER2_SCORER!r}: student or jev")
STUDENT_URL = os.environ.get("LAYER2_STUDENT_URL", "https://trade-risk-student-api-ytkqp4ug3a-uc.a.run.app")
STUDENT_TIMEOUT_S = 60.0           # a cold start of the Cloud Run service takes a few seconds
STUDENT_ATTEMPTS = 4
STUDENT_RETRY_WAIT_S = 2.0         # doubled before each later attempt
LAYER2_FINGERPRINT = "5dcdcfe96ff5"
LAYER2_SCORE_SOURCE = "9dc0a629cbcc"
BUDGET = 0.12                      # share of layer 1's pass set the threshold was set to keep
THRESHOLD = 0.605                  # 12% on three labelled weeks pooled (20260921, 20260928, 20261019)
THRESHOLD_VERSION = "2026-11-01"   # a new threshold is a new version; days already processed keep theirs

# Jev calls: failed calls are not cached and are asked again, up to JEV_PASSES passes, waiting longer before each
JEV_CONCURRENCY = 50
JEV_CHUNK = 2000                   # a chunk whose every call fails (no credits, bad key, outage) ends its pass
JEV_PASSES = 3
JEV_RETRY_WAIT_S = 10.0            # before pass 2; doubled before each later pass
TOKENS_PER_CALL = 2622             # measured on 135,629 calls with these questions (for --plan)
COST_PER_TOKEN = 4.4454 / 127_020_172   # USD, the team's TypeSafe usage page (as jev_lab.cli)

# Weekly monitoring: a full week keeping a share outside this band, or leaving more than this share unscored, is an
# alert. A fixed threshold kept 10.9-13.2% on the three labelled weeks.
KEPT_SHARE_BAND = (0.10, 0.14)
MAX_UNSCORED_SHARE = 0.005

# Layer 3 (experiments/layer3/PROMPTS.md): every article layer 2 keeps is fetched, and Gemini reads its text (or its
# GKG card when the fetch fails), labels it relevant / borderline / none with a category, and tags it. One folder per
# day, plus text/ (the fetch log), llm/ (the answer cache) and weekly/ (monitoring).
#
# Two evaluated profiles; LAYER3_PROFILE picks one:
#   quality (default): gemini-3.8-flash with prompt v5: v1, which passed the test week (precision 88.4%, recall 88.4%
#                      against the reference), plus one policy field, announced_rate (2026-12-01, dev week: labels
#                      within run-to-run noise of v1, precision +2.3 pt). ~$47 for 7,000 articles a week at the online
#                      price (PRICES)
#   economy:           gemini-3.5-flash-lite with prompt v2. Half the cost (~$11 a week); on the test week precision
#                      79.7%, recall 90.8% (it marks a quarter of the reference's none articles relevant)
# A profile's fingerprint covers its prompt, the answer schema and the call settings; the normalise source covers
# layer3's post-processing. tests/test_layer3.py fails when one changes. Switching profiles changes the fingerprint:
# days processed after the switch are new runs with new answers, and the weekly record flags a week that mixes them.
OUT3_DIR = DATA_DIR / "processed/layer3"
LAYER3_PROFILES = {
    "quality": {"prompt": "v5", "model": "gemini-3.8-flash", "thinking": "LOW", "fingerprint": "bab11a8108d2",
                "tokens_in": 3650, "tokens_out": 165},      # tokens: measured on the dev week's 330 calls
    "economy": {"prompt": "v2", "model": "gemini-3.5-flash-lite", "thinking": "MINIMAL", "fingerprint": "a00e2202a943",
                "tokens_in": 3790, "tokens_out": 185},      # measured on 647 calls; MINIMAL is flash-lite's lowest
    # the 2026 backfill's second model, for the part of a Pacific day after gemini-3.8-flash's share (Vertex refused
    # 3.8 after ~6,700 calls a day): dev week, paired with quality, precision -1.6 pt, recall -4.9 pt (PROMPTS.md)
    "quality-3.7": {"prompt": "v5", "model": "gemini-3.7-flash", "thinking": "LOW", "fingerprint": "c253ad3476d7",
                    "tokens_in": 3653, "tokens_out": 197},  # measured on the dev week's 330 calls (35 thinking)
}
LAYER3_PROFILE = os.environ.get("LAYER3_PROFILE", "quality")
if LAYER3_PROFILE not in LAYER3_PROFILES:
    raise SystemExit(f"LAYER3_PROFILE={LAYER3_PROFILE!r}: one of {', '.join(LAYER3_PROFILES)}")
_PROFILE = LAYER3_PROFILES[LAYER3_PROFILE]
LAYER3_PROMPT = _PROFILE["prompt"]
LAYER3_FINGERPRINT = _PROFILE["fingerprint"]
LAYER3_NORMALISE_SOURCE = "0bd91e5a49bd"
# Which of layer 2's kept articles layer 3 reads (docs/official-verification/PLAN.md, "Backfill"). "all": every one,
# the live path. "us_policy": only those layer 2 calls policy that mention the US in the title, a GKG location or an
# organization (layer3.us_policy), for the 2026 backfill, which needs only US measures. Each run records it.
LAYER3_INPUT = os.environ.get("LAYER3_INPUT", "all")
if LAYER3_INPUT not in ("all", "us_policy"):
    raise SystemExit(f"LAYER3_INPUT={LAYER3_INPUT!r}: all or us_policy")
LLM_MODEL = _PROFILE["model"]
LLM_THINKING = _PROFILE["thinking"]
LLM_TEMPERATURE = 0.0
LLM_MAX_OUTPUT_TOKENS = 1024       # an answer is ~150 tokens; a cut-off answer is cached as invalid, not retried
TEXT_CAP = 8000                    # characters of article text sent: 1 of 35 sampled articles was longer
MIN_TEXT_CHARS = 500               # an extraction shorter than this is not an article body: the card is sent
STORE_MAX_CHARS = 50_000           # what the fetch log keeps of a body, so a new TEXT_CAP needs no new fetch

# Gemini on Vertex AI with Application Default Credentials, billed to GCP_PROJECT (also the ADC quota project); the
# Gemini API key is the fallback when no project is set or no credentials are found. Read from the environment.
GCP_PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "")
GCP_LOCATION = os.environ.get("GOOGLE_CLOUD_LOCATION", "global")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
LLM_CONCURRENCY = 16
LLM_CHUNK = 200                    # a chunk whose every call fails (outage, quota) ends its pass, as in layer 2
LLM_PASSES = 3
LLM_RETRY_WAIT_S = 10.0            # before pass 2; doubled before each later pass
LLM_CALL_ATTEMPTS = 4              # per call on 429, 5xx and timeouts, with exponential backoff and jitter
LLM_TIMEOUT_S = 60.0
LLM_MAX_NEW_CALLS_PER_DAY = 4000   # about three times a normal day: more means something upstream changed
# USD per million tokens of standard online calls on Vertex AI's global endpoint, which is what layer 3 makes: Cloud
# Billing Catalog, service C7E2-9256-1C43, SKUs "<model> Global Text Input - Predictions", "... Text Output -
# Predictions" and "... Text Input Caching", read 2026-11-28. Thinking tokens are billed as output. Until that day this
# table held 0.75 / 0.075 / 3.75 for gemini-3.8-flash, which is its batch, flex and off-peak price: manifests with
# price_version 2026-11-02 record half of what that model's calls cost. gemini-3.7-flash (read 2026-12-02, same SKU
# names) is evaluated only (experiments/layer3/PROMPTS.md), as a second model for days gemini-3.8-flash refuses calls.
PRICES = {"gemini-3.5-flash-lite": {"in": 0.30, "cached_in": 0.03, "out": 2.50},
          "gemini-3.7-flash": {"in": 1.50, "cached_in": 0.15, "out": 7.50},
          "gemini-3.8-flash": {"in": 1.50, "cached_in": 0.15, "out": 7.50}}
PRICE_VERSION = "2026-11-28"
TOKENS_IN_PER_CALL = _PROFILE["tokens_in"]     # for --plan
TOKENS_OUT_PER_CALL = _PROFILE["tokens_out"]
# Explicit context caching (gemini.py): the system instruction (v1: 1,667 tokens; v2: 1,982) is cached once per chunk
# of calls and billed at the cached price; the answer schema and the article are not cacheable. Off: on this project
# (2026-11-11) creating a cache in the global location is refused by an org policy (constraints/gcp.resourceLocations).
# Of the other locations only the "us" multi-region endpoint serves the models, at 10% more per call; caching there is
# untested (experiments/layer3/PROMPTS.md, which also records batch prediction as a later option). When a cache cannot
# be made the calls send the instruction, so turning it on is safe
LLM_EXPLICIT_CACHE = os.environ.get("LAYER3_EXPLICIT_CACHE", "0") == "1"
LLM_CACHE_TTL_S = 3600

# Full text: an honest user agent, robots.txt honoured, a few requests per host at a time, no paywall workarounds
FETCH_UA = "Mozilla/5.0 (compatible; TradeRiskWeekly/0.1; AC215 academic research)"
FETCH_ROBOTS_AGENT = "TradeRiskWeekly"
FETCH_CONCURRENCY = 32
FETCH_PER_HOST = 2
FETCH_TIMEOUT_S = 15.0
FETCH_MAX_BYTES = 5_000_000
FETCH_RETRY_AFTER_CAP_S = 30.0     # a longer Retry-After counts as a failed attempt
FETCH_MAX_ATTEMPTS = 3             # per URL, over the runs of its day
FETCH_RETRY_WINDOW_H = 72          # from the URL's first attempt: later runs of the day do not fetch it again

# Layer 3 weekly monitoring (bands to be reset after two production weeks)
FETCH_OK_MIN_SHARE = 0.75          # 35 of 40 sampled kept articles gave a body (95% interval ~74-95%)
MAX_UNJUDGED_SHARE = 0.005
MAX_TERMINAL_SHARE = 0.01          # blocked and invalid answers
WEEK_BUDGET_USD = 30.0            # set when a week was thought to cost ~$22; at the online price (PRICES) it is ~$45,
                                  # so the weekly record now raises this alert until the budget or the profile changes
# The live path (live.py): what one UTC day may spend on new Jev and Gemini calls, earlier days it has to catch up
# included. A run whose calls would pass it is not started. About $8.70 a day at the rate measured on the first two
# hours of a week ($0.72 for eight batches), the busiest hours; the default leaves room above that.
LIVE_DAY_BUDGET_USD = float(os.environ.get("LIVE_DAY_BUDGET_USD", "12"))
# And what the live path may spend in all, over every day in its batches.jsonl: when it is reached the live path
# stops until this is raised. 150 covers about 17 days at the measured rate (to the 2026-12-15 showcase).
LIVE_TOTAL_BUDGET_USD = float(os.environ.get("LIVE_TOTAL_BUDGET_USD", "150"))
# Where the live path gets its batches when the collector does not write to this disk: the collector's clean folder in
# Cloud Storage, e.g. gs://trade-risk-data/clean/gkg. Before each look the batches of the week so far that are not on
# disk are copied to CLEAN_DIR, oldest first. Unset: only what is on disk is read.
LIVE_SOURCE = os.environ.get("LIVE_SOURCE", "")
