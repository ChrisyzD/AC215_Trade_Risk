"""Paths and constants of the layer-3 evaluation. Frozen files live under layer1_eval's data dir, in layer3/, and are
registered in the same manifest (experiments/layer1/manifest.json), so `layer1-eval verify` covers them.

Weeks (experiments/layer3/PROMPTS.md): prompts are designed and models compared on DEV_WEEK only. TEST_WEEK is
sealed: its texts are fetched and frozen early (links rot), but no Gemini answer on it is read before `run --final`.
Both weeks are layer 1 and 2's tune weeks, never used by layer 3; their layer-2 kept sets come from the frozen v2_mean
scores of the whole pass set, the articles production layer 2 keeps (0.605).
"""

from pathlib import Path

from trade_risk_processor import config as pconfig
from trade_risk_processor.layer1_eval import config as l1

EXP = l1.SERVICE / "experiments" / "layer3"

DEV_WEEK = "20260921"
TEST_WEEK = "20260928"
WEEKS = (DEV_WEEK, TEST_WEEK)
L2_SET, L2_FINGERPRINT, L2_THRESHOLD = pconfig.LAYER2_SET, pconfig.LAYER2_FINGERPRINT, pconfig.THRESHOLD
N_FETCH = 600                  # rows of each week's frozen random order whose texts are fetched and frozen now
FETCH_RETRY_WAIT_S = 60.0      # before the second (last) pass over transient fetch failures
SEED = l1.SEED
HUMAN_GOLD = l1.REPO / "src/data-collector/dev/gold/human_audit/human_gold.csv"   # Cindy's audit (title-only)
FRAME_COLUMNS = ("GKGRECORDID", "dkey", "title", "SourceCommonName", "DocumentIdentifier", "Locations",
                 "Organizations", "crawl_time")
N_LABEL = {DEV_WEEK: 300, TEST_WEEK: 300}   # each week's labelled prefix of the order (user, 2026-11-11): the SRS
N_BOOT = 1000                  # bootstrap draws for intervals (paired across variants: same rows, same draws)
FINAL_MAX = 2                  # Gemini variants that may ever be run on the test week
FINAL_LOG = EXP / "final_runs.jsonl"
CONCURRENCY = 16
PASSES = 3


def root() -> Path:
    return l1.data_dir() / "layer3"


def kept_path(week: str) -> Path:
    """The week's layer-2 kept set, in a frozen random order (`order`): any prefix is a simple random sample."""
    return root() / "kept" / f"week_{week}.parquet"


def texts_path(week: str) -> Path:
    """The frozen fetch attempts of the week's fetched rows (one per URL; the earliest ok attempt is used)."""
    return root() / "texts" / f"week_{week}.parquet"


def html_dir(week: str) -> Path:
    """The raw pages of those attempts, gzipped, by the attempt's text hash (kept for a later re-extraction)."""
    return root() / "texts" / f"html_{week}"


def map_path(rnd: str) -> Path:
    """A labelling round's private map (blind id -> row): never inside the labellers' workdir."""
    return root() / "labels" / "maps" / f"{rnd}.parquet"


def is_check(rnd: str) -> bool:
    """A check round (check_*) labels rows that already have a label, with another labeller, to measure the reference.
    Its labels are kept apart (labels/check/), so the reference (labels/*.parquet) never holds a row twice."""
    return rnd.startswith("check_")


def labels_path(rnd: str) -> Path:
    """A labelling round's frozen labels."""
    return root() / "labels" / ("check" if is_check(rnd) else "") / f"{rnd}.parquet"


def check_rows_path(rnd: str) -> Path:
    """A check round's rows and why each was chosen (in_random, in_disagreement)."""
    return root() / "labels" / "maps" / f"{rnd}_rows.parquet"


def backup_dir(rnd: str) -> Path:
    """A copy of a round's workdir (instructions, guideline, inputs, outputs, models.json), kept with the data."""
    return root() / "labels" / "work" / rnd


def llm_cache(prompt: str, fingerprint: str, week: str, tag: str = "") -> Path:
    """A variant's working cache for one week (append-only, not frozen). tag "-repeat" is a second, independent run."""
    return root() / "llm" / f"{prompt}-{fingerprint}-{week}{tag}.jsonl"


def results_dir() -> Path:
    return EXP / "results"
