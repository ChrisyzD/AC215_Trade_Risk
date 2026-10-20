"""Experiment: no hard-coded trade rules. Clean, dedupe, then let Jev judge EVERY article.

Compared with try_jev_vs_rules.py:
  - no theme / keyword filter, only cleaning (unescape, drop junk and non-English titles)
  - stricter dedupe key (site suffixes and "Exclusive-" style prefixes stripped)
  - two extra questions (instrument, stage) so every article gets structured labels

Run from src/data-collector:
    set -a; source ../../.env; set +a
    uv run python dev/try_jev_all.py --limit 200     # quick check
    uv run python dev/try_jev_all.py                 # everything

Output: summary + data/dev/jev_all.csv
"""

import argparse
import asyncio
import html
import re
import time
from pathlib import Path

import pandas as pd
from typesafe_sdk import AsyncTypeSafeClient, Choice, Noul

from try_jev_vs_rules import LOOSE_KW, STRONG, WEAK, has_theme, load, names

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
    "instrument": Choice(
        instructions="If the article describes a government trade measure, which kind is it?",
        criteria={
            "import_barrier": "Tariffs, tariff-rate quotas, import quotas, import bans or licensing.",
            "export_barrier": "Export taxes, bans, quotas, licensing, or export controls.",
            "trade_defence": "Anti-dumping, countervailing duties, or safeguards.",
            "sanctions": "Economic sanctions or embargoes on a country, firm or person.",
            "trade_agreement": "A trade deal, free trade agreement, or trade negotiation.",
            "none": "No specific government trade measure is described.",
        },
    ),
    "stage": Choice(
        instructions="How far along is the measure?",
        criteria={
            "rumor": "Floated or speculated, no legal vehicle yet.",
            "proposal": "Formally proposed, under consultation, or an investigation opened.",
            "passed": "Adopted, determined or signed, but not yet in effect.",
            "in_force": "Already applying.",
            "not_applicable": "No specific measure in the article.",
        },
    ),
}

# Trailing " - Site Name" / " | News Radio 830 KHVH" and leading "Exclusive-" / "UPDATE:" style tags
SUFFIX = re.compile(r"\s+[-|–—]\s+[^-|–—]{2,60}$")
PREFIX = re.compile(r"^(?:exclusive|update|updated|breaking|analysis|opinion|watch|video)\s*[-:]\s*", re.I)
NON_ALNUM = re.compile(r"[^a-z0-9]+")


def clean_title(t) -> str:
    return html.unescape(t).strip() if isinstance(t, str) else ""


def dedupe_key(t: str) -> str:
    t = PREFIX.sub("", SUFFIX.sub("", t))
    return NON_ALNUM.sub(" ", t.lower()).strip()


def looks_english(t: str) -> bool:
    letters = [c for c in t if c.isalpha()]
    return len(letters) >= 10 and sum(c.isascii() for c in letters) / len(letters) > 0.9


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["title"] = df["title"].map(clean_title)
    n0 = len(df)
    df = df[df["title"].map(looks_english)]
    n1 = len(df)
    df["_key"] = df["title"].map(dedupe_key)
    df = df.sort_values("crawl_time", kind="stable")
    df["n_copies"] = df.groupby("_key")["_key"].transform("size")   # syndication count, a salience signal
    df = df.drop_duplicates("_key", keep="first")
    print(f"all {n0} -> english & non-empty {n1} -> deduped {len(df)}")
    return df.drop(columns="_key")


async def _run(states: list[dict], concurrency: int) -> list:
    sem = asyncio.Semaphore(concurrency)
    async with AsyncTypeSafeClient() as client:
        async def one(s):
            async with sem:
                return await client.system_one(state=s, questions=QUESTIONS)
        return await asyncio.gather(*(one(s) for s in states), return_exceptions=True)


def judge(df: pd.DataFrame, concurrency: int) -> pd.DataFrame:
    states = [{
        "title": r["title"],
        "source": r["SourceCommonName"],
        "locations": names(r["Locations"], 8, loc=True),
        "organizations": names(r["Organizations"], 8),
    } for _, r in df.iterrows()]

    start = time.perf_counter()
    results = asyncio.run(_run(states, concurrency))
    el = time.perf_counter() - start

    rows, failed = [], 0
    for r in results:
        if isinstance(r, Exception):
            failed += 1
            rows.append({})
            continue
        a = r.answers
        rows.append({
            "topic": a["topic"].choice,
            "topic_conf": round(a["topic"].confidence, 2),
            "us_imports": round(a["affects_us_imports"].noul, 2),
            "instrument": a["instrument"].choice,
            "stage": a["stage"].choice,
            "model": r.model,
        })
    print(f"Jev: {len(df)} articles in {el:.1f}s ({len(df) / el:.0f}/s), concurrency {concurrency}, failed {failed}")
    return pd.DataFrame(rows, index=df.index)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int)
    p.add_argument("--concurrency", type=int, default=50)
    p.add_argument("--min-conf", type=float, default=0.8)
    p.add_argument("--min-us", type=float, default=0.5)
    args = p.parse_args()

    df = prepare(load())
    if args.limit:
        df = df.head(args.limit)
    df = df.join(judge(df, args.concurrency))

    df["loose_rule"] = has_theme(df["Themes"], STRONG | WEAK) | df["title"].str.contains(LOOSE_KW)
    policy = df["topic"].eq("tariff_policy")
    relevant = policy & df["topic_conf"].ge(args.min_conf) & df["us_imports"].ge(args.min_us)
    df["relevant"] = relevant

    pd.set_option("display.width", 220)
    pd.set_option("display.max_colwidth", 90)
    view = ["title", "n_copies", "topic_conf", "us_imports", "instrument", "stage"]

    print("\ntopic:", df["topic"].value_counts().to_dict())
    print(f"tariff_policy: {int(policy.sum())}   relevant to US importers "
          f"(conf>={args.min_conf}, us_imports>={args.min_us}): {int(relevant.sum())}")
    print(f"  of the relevant ones, the loose rule would have missed: {int((relevant & ~df['loose_rule']).sum())}")

    print("\n== relevant, by syndication count ==")
    print(df[relevant].sort_values(["n_copies", "us_imports"], ascending=False)[view].to_string())

    print("\n== tariff_policy but NOT relevant to US importers ==")
    print(df[policy & ~relevant].sort_values("us_imports")[view].to_string())

    print("\n== tariff_policy that NO rule would have caught ==")
    print(df[policy & ~df["loose_rule"]][view].to_string())

    print("\ninstrument x stage (tariff_policy only):")
    print(pd.crosstab(df.loc[policy, "instrument"], df.loc[policy, "stage"]).to_string())

    out = Path("data/dev/jev_all.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    df.drop(columns=["Themes", "Locations", "Organizations"]).to_csv(out, index=False)
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
