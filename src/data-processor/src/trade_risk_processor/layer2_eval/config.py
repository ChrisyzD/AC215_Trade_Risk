"""Paths and constants of the layer-2 evaluation. Frozen files live under layer1_eval's data dir, in layer2/, and are
registered in the same manifest (experiments/layer1/manifest.json), so `layer1-eval verify` covers them."""

from pathlib import Path

from trade_risk_processor.layer1_eval import config as l1

EXP = l1.SERVICE / "experiments" / "layer2"

L1_METHOD = "mine_vocab_x"                 # the layer-1 method whose pass set layer 2 is scored on
L1_FINGERPRINT = "abb84651834f"            # its fingerprint when it was accepted on the test week (FINAL.md)

N_COARSE_HIT = 10_000                      # retention sample: coarse-hit pass rows drawn per week
N_COARSE_MISS = 600                        # coarse-miss pass rows per week, on a week without a Jev design
TARGETS = (0.90, 0.95, 0.98)               # recall targets the retention table is read at
SHARE_TARGETS = (0.15, 0.20)               # retention budgets (share of the pass set) the recall table is read at
WORKING_BUDGETS = (0.08, 0.10, 0.12, 0.15, 0.20)   # budgets of the working-point table
REPORT_T = (0.1, 0.2, 0.3, 0.4, 0.5, 0.55, 0.6, 0.7, 0.8, 0.9)   # thresholds reported with intervals
FINAL_MAX = 3                              # question sets that may ever reach the test week
FINAL_BUDGET = 0.12                        # the test-week acceptance budget (QUESTION_SETS.md, step 4; provisional,
                                           # may change only before the test week is opened)
# subset-check rules, fixed before its first run (QUESTION_SETS.md, step 4): the subset's mean score difference from the
# cache within +-max_shift (95% CI); keep-decision flips at most max_extra_flips above the repeat's; the score's
# questions agreeing at most max_agree_drop below the repeat; another question more than tag_flag below is flagged
SUBSET_RULES = {"max_shift": 0.02, "max_extra_flips": 0.03, "max_agree_drop": 0.03, "tag_flag": 0.05}
SCOPES = ("labels", "sample", "full")      # which rows of a week a set was asked on
TOKENS_PER_CALL_DEFAULT = 2615             # until a set has its own measured calls (layer1 pilot, v2_scope)
CALLS_PER_S = 500                          # measured on the layer-1 pilot at concurrency 50
MIN_CALLS_TO_MEASURE = 200                 # cached calls a set needs before its own token rate is used

TUNE_WEEKS, TEST_WEEK, MINE_WEEKS, SEED = l1.TUNE_WEEKS, l1.TEST_WEEK, l1.MINE_WEEKS, l1.SEED


def root() -> Path:
    return l1.data_dir() / "layer2"


def passset_path(week: str) -> Path:
    return root() / "passset" / f"week_{week}.parquet"


def sample_path(week: str) -> Path:
    return root() / "sample" / f"week_{week}.parquet"


def cache_path(name: str, fingerprint: str, week: str) -> Path:
    """The set's own working cache for one week (append-only, not frozen)."""
    return root() / "jev" / f"{name}-{fingerprint}-{week}.jsonl"


def scores_path(name: str, fingerprint: str, week: str, scope: str) -> Path:
    return root() / "scores" / f"{name}-{fingerprint}-{week}-{scope}.parquet"


def pincheck_path(fingerprint: str, week: str, seed: int) -> Path:
    """Answers of the pinned model on rows already answered under `jev-latest`: in a subfolder, so seed_caches never
    reads them (they would shadow nothing, but they are a check, not a cache)."""
    return root() / "jev" / "pincheck" / f"v2_scope-{fingerprint}-{week}-s{seed}.jsonl"


def seed_caches(fingerprint: str, week: str) -> list[Path]:
    """Every cache whose answers a set with this fingerprint may reuse: layer 1's frozen v2_scope cache and every
    layer-2 cache of the same fingerprint (another set with the same questions and inputs, or this set's own)."""
    seeds = [l1.data_dir() / "jev" / f"v2_scope-{fingerprint}-{week}.jsonl"]
    seeds += sorted((root() / "jev").glob(f"*-{fingerprint}-{week}.jsonl"))
    return [p for p in dict.fromkeys(seeds) if p.exists()]
