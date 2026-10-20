"""Experiment: strict hard-coded rules (rag-baseline) vs. loose rules + Jev.

Question: can a loose rule (high recall) plus Jev (precision) both recover stories the
strict rule misses (e.g. "China moves to curb tech exports") and drop the noise it lets in
(construction tenders, Iowa trash)?

Run from src/data-collector:
    set -a; source ../../.env; set +a        # TYPESAFE_API_KEY
    uv run python dev/try_jev_vs_rules.py --limit 30   # quick check first
    uv run python dev/try_jev_vs_rules.py              # all loose candidates
    uv run python dev/try_jev_vs_rules.py --no-jev     # rules only, no API calls

Output: printed summary + data/dev/jev_vs_rules.csv (one row per loose candidate).
"""

import argparse
import re
import time
from pathlib import Path

from typesafe_sdk import Choice, Noul

import asyncio
import pandas as pd

COLS = ["GKGRECORDID", "SourceCommonName", "DocumentIdentifier", "Themes", "Locations",
        "Organizations", "title", "crawl_time"]

# --- Strict rule: copied verbatim from rag-baseline corpus.py / vocab.py ---------------
STRONG = frozenset({
    "WB_776_TRADE_POLICY", "WB_775_TRADE_POLICY_AND_INTEGRATION",
    "WB_2575_TRADE_POLICY_AND_INVESTMENT_AGREEMENTS",
    "WB_2581_PREFERENTIAL_TRADE_AND_INVESTMENT_AGREEMENTS", "WB_778_NON_TARIFF_MEASURES",
    "WB_774_CUSTOMS_AND_BORDER_MANAGEMENT", "WB_957_GOVERNMENT_PROCUREMENT",
    "WB_2577_FREE_TRADE_AREAS", "EPU_CATS_TRADE_POLICY", "EPU_POLICY_WORLD_TRADE_ORGANIZATION",
    "ECON_DEVELOPMENTORGS_WORLD_TRADE_ORGANIZATION", "ECON_TRADE_DISPUTE", "ECON_FREETRADE",
})
WEAK = frozenset({
    "SANCTIONS", "ECON_SUBSIDIES", "WB_1948_SUBSIDIES", "WB_698_TRADE",
    "WB_772_TRADE_FACILITATION_AND_LOGISTICS", "WB_2601_TRADE_LINKAGES_SPILLOVERS_AND_CONNECTIVITY",
    "WB_780_TRADE_IN_SERVICES", "WB_2608_TRADE_IN_GOODS", "TAX_ECON_FREETRADEAGREEMENTS",
})
STRICT_KW = re.compile(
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
EU_FIPS = {"AU", "BE", "BU", "HR", "CY", "EZ", "DA", "EN", "FI", "FR", "GM", "GR", "HU", "EI",
           "IT", "LG", "LH", "LU", "MT", "NL", "PL", "PO", "RO", "LO", "SI", "SP", "SW"}
MARKET_RE = re.compile("#(?:" + "|".join(sorted({"US", "UK", "JA", "AS"} | EU_FIPS)) + ")#")

# --- Loose rule: any trade theme OR a broad trade word in the title, no market filter ---
LOOSE_KW = re.compile(
    r"(?i)\b(?:tariffs?|exports?|imports?|exporters?|importers?|customs|dut(?:y|ies)|"
    r"quotas?|dumping|sanctions?|embargo|wto|ustr|"
    r"trade (?:deal|war|talks|pact|agreement|deficit|surplus|barriers?|polic(?:y|ies)|dispute))\b"
)

PUNCT = re.compile(r"[^a-z0-9]+")


def has_theme(themes: pd.Series, wanted: frozenset) -> pd.Series:
    return themes.fillna("").str.split(";").map(lambda ts: any(t in wanted for t in ts))


def dedupe(df: pd.DataFrame) -> pd.DataFrame:
    """Same as rag-baseline: one row per (normalised title, UTC day), earliest copy kept."""
    w = df.copy()
    w["_key"] = w["title"].fillna("").str.lower().str.replace(PUNCT, " ", regex=True).str.strip()
    w["_day"] = pd.to_datetime(w["crawl_time"], utc=True).dt.strftime("%Y%m%d")
    w = w.sort_values("crawl_time", kind="stable")
    w = w[w["_key"] != ""].drop_duplicates(["_key", "_day"], keep="first")
    return w.drop(columns=["_key", "_day"])


def names(field, n: int, loc: bool = False) -> list[str]:
    """GKG 'a;b;c' or '1#Name#CC#...;...' -> first n unique names."""
    if not isinstance(field, str):
        return []
    out = []
    for item in field.split(";"):
        part = item.split("#")[1] if loc and "#" in item else item
        if part:
            out.append(part.strip())
    return list(dict.fromkeys(out))[:n]


def load() -> pd.DataFrame:
    files = sorted(Path("data/clean/gkg").glob("*.parquet"))
    return pd.concat([pd.read_parquet(f, columns=COLS) for f in files], ignore_index=True)


QUESTIONS = {
    "topic": Choice(
        instructions="What is this news article mainly about?",
        criteria={
            "tariff_policy": "A government trade measure: tariffs, duties, quotas, anti-dumping, "
                             "export controls, import bans, sanctions on trade, or a trade deal, "
                             "whether proposed, announced, or in effect.",
            "trade_business": "Trade-related economic or business news without a specific government "
                              "measure, e.g. export volumes, sourcing, prices, company results.",
            "not_trade": "Not about international trade, e.g. sports trades, stock trading, "
                         "procurement tenders, local news, unrelated politics.",
        },
    ),
    "affects_us_imports": Noul(
        instructions="This news could change the cost or availability of goods imported into the United States."
    ),
}


def jev_judge(df: pd.DataFrame, concurrency: int = 50) -> pd.DataFrame:
    from typesafe_sdk import AsyncTypeSafeClient

    states = [
        {
            "title": r["title"],
            "source": r["SourceCommonName"],
            "locations": names(r["Locations"], 8, loc=True),
            "organizations": names(r["Organizations"], 8),
            "gdelt_themes": names(r["Themes"], 12),
        }
        for _, r in df.iterrows()
    ]

    async def run_all():
        sem = asyncio.Semaphore(concurrency)
        async with AsyncTypeSafeClient() as client:
            async def one(state):
                async with sem:
                    return await client.system_one(state=state, questions=QUESTIONS)
            return await asyncio.gather(*(one(s) for s in states))

    start = time.perf_counter()
    results = asyncio.run(run_all())
    el = time.perf_counter() - start
    print(f"Jev: {len(df)} articles in {el:.1f}s, concurrency {concurrency}")

    return pd.DataFrame([{
        "jev_topic": r.answers["topic"].choice,
        "jev_conf": round(r.answers["topic"].confidence, 2),
        "jev_us_imports": round(r.answers["affects_us_imports"].noul, 2),
    } for r in results], index=df.index)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, help="judge only the first N loose candidates")
    p.add_argument("--no-jev", action="store_true", help="rules only, no API calls")
    p.add_argument("--min-conf", type=float, default=0.6)
    args = p.parse_args()

    df = load()
    strict_mask = (has_theme(df["Themes"], STRONG) | df["title"].fillna("").str.contains(STRICT_KW)) \
        & df["Locations"].fillna("").str.contains(MARKET_RE)
    loose_mask = has_theme(df["Themes"], STRONG | WEAK) | df["title"].fillna("").str.contains(LOOSE_KW)

    strict = dedupe(df[strict_mask])
    loose = dedupe(df[loose_mask])
    loose["in_strict"] = loose["GKGRECORDID"].isin(strict["GKGRECORDID"])
    print(f"all articles: {len(df)}")
    print(f"strict rule (baseline): {strict_mask.sum()} -> {len(strict)} after dedupe")
    print(f"loose rule:             {loose_mask.sum()} -> {len(loose)} after dedupe")
    print(f"strict not in loose:    {(~strict['GKGRECORDID'].isin(loose['GKGRECORDID'])).sum()}  (should be 0)")
    if args.no_jev:
        return

    todo = loose.head(args.limit) if args.limit else loose
    todo = todo.join(jev_judge(todo))
    todo["jev_keep"] = (todo["jev_topic"] == "tariff_policy") & (todo["jev_conf"] >= args.min_conf)

    pd.set_option("display.width", 220)
    pd.set_option("display.max_colwidth", 80)
    view = ["title", "jev_topic", "jev_conf", "jev_us_imports"]

    print(f"\nJev topic counts (of {len(todo)} judged):")
    print(todo["jev_topic"].value_counts().to_string())
    print(f"\nkept by strict rule:       {int(todo['in_strict'].sum())}")
    print(f"kept by loose rule + Jev:  {int(todo['jev_keep'].sum())}")
    print(f"  both:                    {int((todo['in_strict'] & todo['jev_keep']).sum())}")

    print("\n== Jev keeps, strict rule MISSED ==")
    print(todo[todo["jev_keep"] & ~todo["in_strict"]][view].to_string())
    print("\n== strict rule kept, Jev REJECTS ==")
    print(todo[todo["in_strict"] & ~todo["jev_keep"]][view].to_string())

    print("\n== named checks ==")
    for pat in ["curb tech exports", "Construction Tenders", "Throw Away in Iowa", "tariff cuts"]:
        hit = todo[todo["title"].fillna("").str.contains(pat, regex=False)]
        if hit.empty:
            print(f"  {pat!r}: not among judged rows")
        for _, r in hit.iterrows():
            print(f"  {pat!r}: strict={bool(r['in_strict'])}  jev={r['jev_topic']}:{r['jev_conf']}  keep={bool(r['jev_keep'])}")

    out = Path("data/dev/jev_vs_rules.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    todo.drop(columns=["Themes", "Locations", "Organizations"]).to_csv(out, index=False)
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
