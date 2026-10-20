"""Rerun Jev on the 6,000 gold items with different inputs / questions, to see what makes it most accurate.

  v0  current questions, title + source + locations + organizations      (baseline, same as week_funnel)
  v1  v0 + the URL slug                                                  (the gold labeler used the slug)
  v2  questions rewritten from the gold guidelines (reactions to a named measure count, trade-related
      sanctions count, US export controls do not, stage has suspended_or_lifted), title-only state
  v3  v2 + URL slug

Every item is judged, including ones the coarse rule rejects, so the coarse rule can be scored separately.
About 24,000 calls, 1-2 minutes. Results: data/dev/gold/jev_v{0..3}.parquet; score them with gold_tune.py.

    set -a; source ../../.env; set +a
    uv run python dev/gold_jev_variants.py              # all variants
    uv run python dev/gold_jev_variants.py --only v3
"""

import argparse
import asyncio
import re
import time
from pathlib import Path

import pandas as pd
from typesafe_sdk import AsyncTypeSafeClient, Choice, Noul

from try_jev_all import QUESTIONS as Q_OLD

DIR = Path("data/dev/gold")

Q_NEW = {
    "topic": Choice(
        instructions="What is the main subject of this news article?",
        criteria={
            "trade_measure": "A specific government trade-policy measure or a concrete development in one: a "
                             "threat, proposal, investigation, decision, a measure taking effect, its suspension, "
                             "waiver or removal, a court ruling, a trade negotiation or deal, or reactions to and "
                             "effects of a named measure (e.g. criticism of a deal, firms hit by tariffs). Covers "
                             "tariffs, duties, import or export bans, quotas, licences, export controls, "
                             "anti-dumping, trade deals, de minimis and customs rules, and sanctions that restrict "
                             "trade in goods (embargoes, oil or diesel bans or waivers, secondary tariffs).",
            "trade_business": "Trade or economic news with no specific government measure as the subject: "
                              "prices, export volumes, shipping, company results, supply chains.",
            "not_trade": "Not about international trade policy: sanctions only on named people or entities "
                         "(asset freezes, travel bans), war, elections, crime, sports trades, stock trading, "
                         "procurement tenders, domestic regulation.",
        },
    ),
    "affects_us_imports": Noul(
        instructions="The measure could change the cost, legality or availability of goods imported INTO the "
                     "United States. True for US tariffs, bans, quotas, de minimis or AD/CVD on imports (imposed, "
                     "raised, cut, delayed or waived), US trade deals or talks on goods entering the US, US "
                     "sanctions or waivers on importing goods such as Russian oil or diesel, and other countries' "
                     "export restrictions on goods the US buys. False for other countries' import tariffs, US "
                     "export controls, retaliation against US exports, and anything that is not a trade measure."
    ),
    "instrument": Choice(
        instructions="Which kind of trade measure is it?",
        criteria={
            "import_barrier": "Tariffs, import bans, quotas, licences, de minimis rules.",
            "export_barrier": "Export bans, taxes, quotas or export controls.",
            "trade_defence": "Anti-dumping, countervailing duties, safeguards.",
            "sanctions": "Trade-related sanctions or embargoes, including waivers of them.",
            "trade_agreement": "A trade deal or negotiation.",
            "subsidy_or_localisation": "Trade-related subsidies or local-content rules.",
            "other_measure": "Another trade measure, e.g. customs or rules of origin.",
            "none": "No trade measure.",
        },
    ),
    "stage": Choice(
        instructions="What stage is the measure at? For a reaction to or effect of a measure, use that measure's stage.",
        criteria={
            "rumor": "Floated, threatened or speculated.",
            "proposal": "Formally proposed, under consultation, investigation opened, negotiation ongoing.",
            "passed": "Decided, signed or announced with a future start date.",
            "in_force": "Already applying.",
            "suspended_or_lifted": "Waived, paused, delayed, removed or struck down.",
            "not_applicable": "No trade measure.",
        },
    ),
}

SLUG_JUNK = re.compile(r"\.(?:html?|php|aspx?|cms)$|[0-9]{5,}")


def slug(url: str) -> str:
    """https://site.com/news/2026/10/14/trump-waives-russia-sanctions-1234.html -> 'trump waives russia sanctions'"""
    if not isinstance(url, str):
        return ""
    parts = [p for p in url.split("?")[0].split("/")[3:] if p]
    words = SLUG_JUNK.sub(" ", " ".join(parts[-2:])).replace("-", " ").replace("_", " ")
    return " ".join(w for w in words.split() if not w.isdigit())[:200]


def as_list(v, n=8) -> list[str]:
    if isinstance(v, str):
        v = v.split(";")
    if v is None or (isinstance(v, float)):
        return []
    return [str(x) for x in list(v)[:n]]


def build(variant: str, r) -> dict:
    s = {"title": r["title"], "source": r["source"],
         "locations": as_list(r["locations"]), "organizations": as_list(r["organizations"])}
    if variant in ("v1", "v3"):
        s["url_words"] = slug(r["url"])
    return s


async def run(states, questions, concurrency):
    sem = asyncio.Semaphore(concurrency)
    async with AsyncTypeSafeClient() as client:
        async def one(s):
            async with sem:
                return await client.system_one(state=s, questions=questions)
        return await asyncio.gather(*(one(s) for s in states), return_exceptions=True)


def _prob(ans, key: str):
    try:
        probs = ans.probabilities
        return round(float(probs[key] if isinstance(probs, dict) else getattr(probs, key)), 3)
    except Exception:
        return None


def row(gid, r, new: bool) -> dict:
    if isinstance(r, Exception):
        return {"id": gid, "topic": None, "error": type(r).__name__}
    a = r.answers
    topic = a["topic"].choice
    return {"id": gid,
            "topic": "tariff_policy" if topic in ("tariff_policy", "trade_measure") else topic,
            "topic_conf": round(a["topic"].confidence, 3),
            "p_measure": _prob(a["topic"], "trade_measure" if new else "tariff_policy"),
            "us_imports": round(a["affects_us_imports"].noul, 3),
            "jev_instrument": a["instrument"].choice, "jev_stage": a["stage"].choice, "error": None}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--only", nargs="*", default=["v0", "v1", "v2", "v3"])
    p.add_argument("--concurrency", type=int, default=50)
    args = p.parse_args()

    G = pd.read_parquet(DIR / "gold_week_20261012.parquet", columns=["id", "gid"])
    F = pd.read_parquet(DIR / "frame.parquet", columns=["gid", "title", "source", "url", "locations", "organizations"])
    G = G.merge(F.drop_duplicates("gid"), on="gid", how="left")
    print(f"{len(G)} gold items, {G['title'].notna().sum()} with frame fields")

    for v in args.only:
        new = v in ("v2", "v3")
        states = [build(v, r) for _, r in G.iterrows()]
        t0 = time.perf_counter()
        res = asyncio.run(run(states, Q_NEW if new else Q_OLD, args.concurrency))
        out = pd.DataFrame([row(g, r, new) for g, r in zip(G["id"], res)])
        out.to_parquet(DIR / f"jev_{v}.parquet", index=False)
        print(f"{v}: {len(out)} in {time.perf_counter() - t0:.0f}s, failed {int(out['error'].notna().sum())} "
              f"-> {DIR}/jev_{v}.parquet")


if __name__ == "__main__":
    main()
