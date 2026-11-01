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
