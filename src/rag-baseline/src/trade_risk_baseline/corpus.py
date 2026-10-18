"""Build the candidate corpus: cheap filter over clean GKG, dedupe, then one card per article.

This is CLAUDE.md's step 1 -- "Cheap filter on GKG: trade theme or title keyword, plus a
target-market location" -- and nothing more. No LLM, no judgement.

Read strictly day by day with column projection: the full clean/gkg tree is ~8 GB of
Parquet against 15 GB of RAM, so ``pd.read_parquet`` over the whole directory would die.
"""

import logging
import re
from pathlib import Path

import pandas as pd

from trade_risk_baseline import config, pit
from trade_risk_baseline.vocab import MARKET_FIPS

log = logging.getLogger(__name__)

# Only the columns the filter and the card need.
READ_COLUMNS = [
    "GKGRECORDID", "SourceCommonName", "DocumentIdentifier",
    "Themes", "Locations", "Organizations", "Persons", "AllNames", "Amounts", "V2Tone",
    "title", "pub_time", "crawl_time", "batch_ts",
]

# Theme names verified against a full day of real GKG (9,355 distinct themes observed).
# Note there is NO tariff theme in GKG -- tariff stories arrive via the policy themes or
# the title keywords below.
#
# STRONG themes qualify a row on their own: each one is specifically about trade policy.
STRONG_TRADE_THEMES = frozenset({
    "WB_776_TRADE_POLICY",
    "WB_775_TRADE_POLICY_AND_INTEGRATION",
    "WB_2575_TRADE_POLICY_AND_INVESTMENT_AGREEMENTS",
    "WB_2581_PREFERENTIAL_TRADE_AND_INVESTMENT_AGREEMENTS",
    "WB_778_NON_TARIFF_MEASURES",
    "WB_774_CUSTOMS_AND_BORDER_MANAGEMENT",
    "WB_957_GOVERNMENT_PROCUREMENT",
    "WB_2577_FREE_TRADE_AREAS",
    "EPU_CATS_TRADE_POLICY",
    "EPU_POLICY_WORLD_TRADE_ORGANIZATION",
    "ECON_DEVELOPMENTORGS_WORLD_TRADE_ORGANIZATION",
    "ECON_TRADE_DISPUTE",
    "ECON_FREETRADE",
})

# WEAK themes are too broad to qualify a row alone and need a title keyword as well.
# Measured: SANCTIONS was the sole qualifier for 8,603 of 17,907 rows (48%) and is mostly
# geopolitics, not trade policy -- and UN Security Council sanctions are outside GTA's
# scope anyway, so they could never be settled. The subsidy and generic-trade themes pull
# in fuel subsidies, trade unions, trademarks and drug trafficking.
WEAK_TRADE_THEMES = frozenset({
    "SANCTIONS",
    "ECON_SUBSIDIES",
    "WB_1948_SUBSIDIES",
    "WB_698_TRADE",
    "WB_772_TRADE_FACILITATION_AND_LOGISTICS",
    "WB_2601_TRADE_LINKAGES_SPILLOVERS_AND_CONNECTIVITY",
    "WB_780_TRADE_IN_SERVICES",
    "WB_2608_TRADE_IN_GOODS",
    "TAX_ECON_FREETRADEAGREEMENTS",
})

TITLE_KEYWORDS = re.compile(
    r"(?i)\b(?:"
    r"tariffs?|anti-?dumping|anti-?subsidy|countervailing|safeguard measures?|"
    r"export controls?|export restrictions?|export bans?|export licen[cs]es?|"
    r"import bans?|import restrictions?|import licen[cs]es?|import dut(?:y|ies)|"
    r"import quotas?|tariff[- ]rate quotas?|customs dut(?:y|ies)|"
    r"trade remed(?:y|ies)|trade barriers?|trade sanctions?|trade deals?|"
    r"free trade agreements?|non[- ]tariff|rules of origin|de minimis|"
    r"section 232|section 301|section 201|entity list|carbon border|cbam|"
    r"wto|ustr|dumping duty|duties on"
    r")\b"
)

# GKG location fields put the FIPS country code in the third '#'-separated slot.
# Codes are alphabetic and names never contain '#', so a delimited match is unambiguous.
_MARKET_RE = re.compile("#(?:" + "|".join(sorted(MARKET_FIPS)) + ")#")

_PUNCT = re.compile(r"[^a-z0-9]+")


def normalise_title(s: pd.Series) -> pd.Series:
    """Lowercase, strip punctuation, collapse whitespace -- for syndication dedupe."""
    return s.fillna("").str.lower().str.replace(_PUNCT, " ", regex=True).str.strip()


def _has_theme(themes: pd.Series, wanted: frozenset[str]) -> pd.Series:
    """Exact-token membership, so ECON_TARIFFX never matches ECON_TARIFF."""
    return themes.fillna("").str.split(";").map(lambda ts: any(t in wanted for t in ts))


def strong_theme_match(themes: pd.Series) -> pd.Series:
    return _has_theme(themes, STRONG_TRADE_THEMES)


def weak_theme_match(themes: pd.Series) -> pd.Series:
    return _has_theme(themes, WEAK_TRADE_THEMES)


def keyword_match(titles: pd.Series) -> pd.Series:
    return titles.fillna("").str.contains(TITLE_KEYWORDS)


def market_match(df: pd.DataFrame) -> pd.Series:
    """True where any tagged location sits in a target market."""
    loc = df["Locations"].fillna("")
    return loc.str.contains(_MARKET_RE, regex=True)


def select_candidates(df: pd.DataFrame) -> pd.DataFrame:
    """(strong trade theme OR trade keyword in the title) AND a target-market location.

    A weak theme on its own is not enough; it only counts when a keyword corroborates it,
    which the keyword clause already covers.
    """
    if df.empty:
        return df
    relevant = strong_theme_match(df["Themes"]) | keyword_match(df["title"])
    return df.loc[relevant & market_match(df)]


def day_files(clean_dir: Path) -> dict[str, list[Path]]:
    """Parquet files grouped by their YYYYMMDD prefix, chronological."""
    days: dict[str, list[Path]] = {}
    for p in sorted(clean_dir.glob("*.parquet")):
        days.setdefault(p.stem[:8], []).append(p)
    return days


def build(clean_dir: Path | None = None) -> pd.DataFrame:
    """Filter every day, concatenate, dedupe, and attach a card per surviving article."""
    clean_dir = clean_dir or config.CLEAN_GKG_DIR
    days = day_files(clean_dir)
    if not days:
        raise FileNotFoundError(f"no Parquet files under {clean_dir}")

    kept: list[pd.DataFrame] = []
    total = 0
    for day, files in days.items():
        frames = [pd.read_parquet(f, columns=READ_COLUMNS) for f in files]
        raw = pd.concat(frames, ignore_index=True)
        total += len(raw)
        sel = select_candidates(raw)
        log.info("%s: %d/%d rows kept", day, len(sel), len(raw))
        if not sel.empty:
            kept.append(sel)
        del frames, raw

    out = pd.concat(kept, ignore_index=True) if kept else pd.DataFrame(columns=READ_COLUMNS)
    log.info("filtered %d -> %d rows", total, len(out))

    out = dedupe(out)
    if not out.empty:
        strong = strong_theme_match(out["Themes"])
        kw = keyword_match(out["title"])
        log.info("qualified by: strong theme %d, title keyword %d, keyword only %d; "
                 "weak theme present on %d",
                 int(strong.sum()), int(kw.sum()), int((kw & ~strong).sum()),
                 int(weak_theme_match(out["Themes"]).sum()))
    out["card"] = build_cards(out)
    out["future_dated"] = pit.future_dated(out)
    out["display_time"] = pit.display_time(out)
    log.info("after dedupe: %d rows", len(out))
    return out.reset_index(drop=True)


def dedupe(df: pd.DataFrame) -> pd.DataFrame:
    """One row per (normalised title, calendar day); keep the earliest-visible copy.

    Syndication is heavy -- measured 7,555 rows carrying only 5,290 distinct titles.
    Keeping the earliest copy also keeps point-in-time honest: it is the first moment the
    story was readable anywhere.
    """
    if df.empty:
        return df
    work = df.copy()
    work["_title_key"] = normalise_title(work["title"])
    work["_day"] = pd.to_datetime(work["crawl_time"], utc=True).dt.strftime("%Y%m%d")
    work = work.sort_values("crawl_time", kind="stable")
    work = work.loc[~work["_title_key"].eq("")]            # untitled rows are unusable
    work = work.drop_duplicates(subset=["_title_key", "_day"], keep="first")
    return work.drop(columns=["_title_key", "_day"])


def _head(value: object, n: int, sep: str = ";") -> str:
    if not isinstance(value, str) or not value:
        return ""
    parts = [p.strip() for p in value.split(sep) if p.strip()]
    return ", ".join(parts[:n])


def _tone(value: object) -> str:
    """First field of V2Tone is average tone; the rest is not worth the tokens."""
    if not isinstance(value, str) or not value:
        return ""
    try:
        return f"{float(value.split(',')[0]):+.1f}"
    except (ValueError, IndexError):
        return ""


def _location_names(value: object, n: int) -> str:
    if not isinstance(value, str) or not value:
        return ""
    names = []
    for item in value.split(";"):
        parts = item.split("#")
        if len(parts) > 1 and parts[1]:
            names.append(parts[1])
    seen = list(dict.fromkeys(names))
    return ", ".join(seen[:n])


def _amount_names(value: object, n: int) -> str:
    """GKG Amounts are 'value,object,offset' triples. The object text is the useful part."""
    if not isinstance(value, str) or not value:
        return ""
    out = []
    for item in value.split(";"):
        parts = item.split(",")
        if len(parts) >= 2 and parts[1].strip():
            out.append(f"{parts[0]} {parts[1].strip()}")
    return "; ".join(list(dict.fromkeys(out))[:n])


def build_cards(df: pd.DataFrame) -> pd.Series:
    """A compact text surrogate for each article, used for embedding and for retrieval.

    The article body is NOT here: it is fetched later, only for documents that survive
    retrieval. Cards stay well inside bge-small's 512-token window.
    """
    if df.empty:
        return pd.Series([], dtype=str)

    when = pd.to_datetime(df["crawl_time"], utc=True).dt.strftime("%Y-%m-%d %H:%M UTC")
    rows = []
    for i in range(len(df)):
        r = df.iloc[i]
        parts = [
            f"TITLE: {r['title']}",
            f"SOURCE: {r['SourceCommonName']} ({when.iloc[i]})",
        ]
        for label, text in (
            ("THEMES", _head(r["Themes"], 12)),
            ("LOCATIONS", _location_names(r["Locations"], 8)),
            ("ORGANISATIONS", _head(r["Organizations"], 8)),
            ("PEOPLE", _head(r["Persons"], 6)),
            ("NAMES", _head(r["AllNames"], 10, sep=",")),
            ("AMOUNTS", _amount_names(r["Amounts"], 6)),
            ("TONE", _tone(r["V2Tone"])),
        ):
            if text:
                parts.append(f"{label}: {text}")
        rows.append("\n".join(parts))
    return pd.Series(rows, index=df.index, dtype=str)


def save(df: pd.DataFrame, path: Path | None = None) -> Path:
    path = path or config.CANDIDATES_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return path


def load(path: Path | None = None) -> pd.DataFrame:
    return pd.read_parquet(path or config.CANDIDATES_PATH)
