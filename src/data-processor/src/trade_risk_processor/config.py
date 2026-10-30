"""Processor settings. Constants all defined here. Anything that differs per environment comes from env vars."""

import os
from pathlib import Path

# Storage: reads the collector's clean Parquet, writes one folder per day. Not <data>/layer1: that is where
# layer1-eval keeps its frozen weeks (LAYER1_DATA_DIR defaults to $COLLECTOR_DATA_DIR/layer1)
DATA_DIR = Path(os.environ.get("PROCESSOR_DATA_DIR", "data"))
CLEAN_DIR = DATA_DIR / "clean/gkg"
OUT_DIR = DATA_DIR / "processed/layer1"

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
