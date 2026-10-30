"""Layer 1, the cheap filter in front of Jev: mine_vocab_x (experiments/layer1/FINAL.md). Pure functions, no I/O.

The rule is layer1_eval's own function, imported unchanged, so production runs the code the test week accepted. It was
measured on a deduplicated week: one article per dedupe_key(title) per calendar week (Monday 00:00 to Sunday 23:45
UTC), the copy with the earliest crawl_time, with its own fields. first_copies() picks those copies as
layer1_eval/frame.pick_rows did. Only modules that do not import layer1_eval.config are used: its repo-relative paths
do not exist in the image.
"""

import pandas as pd

from trade_risk_processor.layer1_eval import mine_vocab
from trade_risk_processor.layer1_eval.rules import clean_title, dedupe_key

COLUMNS = mine_vocab.COLUMNS  # what the rule reads: title, DocumentIdentifier, Themes, SourceCommonName


def week_start(day: str) -> str:
    """'20261021' (a Wednesday) -> '20261019', the Monday of its week."""
    d = pd.Timestamp(day)
    return (d - pd.Timedelta(days=d.weekday())).strftime("%Y%m%d")


def keys(titles: pd.Series) -> pd.DataFrame:
    """The cleaned title and dedupe key of every row with a non-empty title, on the input's index."""
    title = titles.map(clean_title)
    title = title[title != ""]
    return pd.DataFrame({"title": title, "dkey": title.map(dedupe_key)}, index=title.index)


def first_copies(rows: pd.DataFrame) -> pd.DataFrame:
    """rows: file, row, crawl_time, dkey of every article of the week so far, files in batch order and rows in file
    order. The first copy of each dkey: the earliest crawl_time, ties in that order (stable sort)."""
    return rows.sort_values("crawl_time", kind="stable").drop_duplicates("dkey").reset_index(drop=True)


def keep(f: pd.DataFrame) -> pd.Series:
    """mine_vocab_x's decision per row of first copies (COLUMNS, title cleaned)."""
    return mine_vocab.keep(f, exclude=True)
