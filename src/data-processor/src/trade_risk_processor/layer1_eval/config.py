"""Paths, weeks and environment.

Frozen data lives outside the repo, in LAYER1_DATA_DIR (default: $COLLECTOR_DATA_DIR/layer1); the repo keeps only
experiments/layer1/manifest.json with the sha256 of every frozen file.
"""

import os
from pathlib import Path

import pandas as pd

from trade_risk_processor import repo

PKG = Path(__file__).resolve()
SERVICE = PKG.parents[3]                       # src/data-processor
REPO = repo.root()                             # TRADE_RISK_REPO_ROOT, else the checkout (repo.py)
EXP = SERVICE / "experiments" / "layer1"

TUNE_WEEKS = ("20260921", "20260928")
TEST_WEEK = "20261019"                         # sealed: only `eval --final` reads it
MINE_WEEKS = ("20261005", "20261012")          # method design material (rules, keywords, training); never scored
T_REF = 0.3                                    # Jev positive: v2_scope score >= T_REF
T_REF_ALSO = 0.55                              # also reported: the frozen layer-2 threshold
SEED = 215

ENV_KEYS = ("TYPESAFE_API_KEY", "COLLECTOR_DATA_DIR", "LAYER1_DATA_DIR")


def load_env() -> None:
    """Fill ENV_KEYS from the repo-root .env when they are not already set."""
    env = REPO / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        k, _, v = line.partition("=")
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k in ENV_KEYS and v and k not in os.environ:
            os.environ[k] = v


def data_dir() -> Path:
    load_env()
    if os.environ.get("LAYER1_DATA_DIR"):
        return Path(os.environ["LAYER1_DATA_DIR"])
    base = os.environ.get("COLLECTOR_DATA_DIR")
    return Path(base) / "layer1" if base else REPO / "data" / "layer1"


def clean_dir() -> Path:
    load_env()
    return Path(os.environ.get("COLLECTOR_DATA_DIR", REPO / "data")) / "clean" / "gkg"


def week_days(week: str) -> list[str]:
    start = pd.Timestamp(week)
    return [(start + pd.Timedelta(days=i)).strftime("%Y%m%d") for i in range(7)]


def frame_path(week: str) -> Path:
    return data_dir() / "frames" / f"week_{week}.parquet"


def design_path(week: str) -> Path:
    return data_dir() / "design" / f"week_{week}.parquet"


def gold_map_path(week: str) -> Path:
    return data_dir() / "gold_map" / f"week_{week}.parquet"


def scores_path(week: str) -> Path:
    return data_dir() / "jev" / f"scores_{week}.parquet"


LABEL_VERSION = 4                              # the tune weeks' label sample the evaluation reads


def label_sample_path(version: int) -> Path:
    """Tune weeks' label sample: v1, v2 (larger safety net), v3 (coarse-miss Jev < 0.3 topped up), v4 (coarse-hit topped
    up, coarse-miss Jev >= 0.55 in full); each contains the one before."""
    return data_dir() / "labels" / ("sample.parquet" if version == 1 else f"sample_v{version}.parquet")


def _round(name: str, version: int) -> str:
    """v1 and v2 were labelled together as the first round, under the plain names; v3 and v4 add one round each."""
    return name if version <= 2 else f"{name}_v{version}"


def batch_map_path(version: int) -> Path:
    """Private map from blind batch ids to sampled titles, for the titles first labelled in this version."""
    return data_dir() / "labels" / f"{_round('batch_map', version)}.parquet"


def batch_archive(version: int) -> Path:
    return data_dir() / "labels" / _round("batches", version)


def labels_path(version: int = LABEL_VERSION) -> Path:
    """Every title of label sample `version` with its label."""
    return data_dir() / "labels" / f"{_round('labels', version)}.parquet"


def week_file(week: str, name: str) -> Path:
    """A week labelled with the Jev-free design (the test week, later weeks): labels/week_<d>/<name>."""
    return data_dir() / "labels" / f"week_{week}" / name


# A week whose label sample was drawn again under a new design: (version, why). The earlier draw stays frozen under the
# plain names; the new one uses <stem>_v<version>.
WEEK_LABEL_ROUND = {"20261005": (2, ("2026-10-28: smaller mining design (1,500 coarse-hit, screen no's not labelled, "
                                      "batches of 100); the first draw was never labelled to the end"))}


# A week whose coarse-miss screen covers a random subset of its frozen phase-1 sample: (version, screen batches kept,
# why). The full draw stays frozen under the plain names (phase1.parquet, screen_map.parquet); the subset and everything
# screened from it use <stem>_v<version> (cli screen-subsample).
WEEK_SCREEN_ROUND = {"20261012": (2, 125, ("2026-10-28: smaller second mining week (25,000 of the 60,000 coarse-miss "
                                           "rows screened, every yes labelled, no coarse-hit labels); the first "
                                           "screen was lost before it was ingested"))}


def _versioned(week: str, name: str, v: int) -> Path:
    if v == 1:
        return week_file(week, name)
    p = Path(name)
    return week_file(week, f"{p.stem}_v{v}{p.suffix}")


def label_file(week: str, name: str) -> Path:
    """A week's label-round file (sample.parquet, batch_map.parquet, batches, labels.parquet) for its current round."""
    return _versioned(week, name, WEEK_LABEL_ROUND.get(week, (1, ""))[0])


def screen_file(week: str, name: str) -> Path:
    """A week's screen-round file (phase1.parquet, screen_map.parquet, screen_batches, screen.parquet) for its current
    round."""
    return _versioned(week, name, WEEK_SCREEN_ROUND.get(week, (1,))[0])


def screen_check_file(name: str) -> Path:
    """The screen's check on the tune weeks' labels: labels/screen_check/<name>."""
    return data_dir() / "labels" / "screen_check" / name


def screen_design(week: str) -> bool:
    return week_file(week, "phase1.parquet").exists()


def jev_cache(week: str, fingerprint: str, repeat: bool = False) -> Path:
    """One cache per week, so a finished week's cache can be frozen while another week is still running."""
    return data_dir() / "jev" / f"{'repeat' if repeat else 'v2_scope'}-{fingerprint}-{week}.jsonl"
