"""Layer 2 of the news filter: Jev marks which candidates touch cross-border trade at all, and tags them.

The filter is a cascade, each layer cheaper and looser than the next:
  1. coarse rule   old loose trade rule OR GDELT theme filter OR DISRUPTION_KW below     goal: lose nothing
  2. Jev (here)    "could this touch the flow of traded goods?" + clean tags             goal: recall >= 0.95,
                                                                                         cut volume ~4x
  3. LLM (later)   fine judgment (policy vs disruption vs macro background), summary     goal: precision
Jev is good at the coarse yes/no and is not asked to draw fine lines (war news vs disruption, macro vs supply event):
rewording those lines changed under 1% of its answers. Scope: trade news for everyone (importers, exporters, buyers,
inventory planners), not only US importers. Gold: dev/gold/GUIDELINES_v2_scope.md.

Keep rule: P(category != none) >= KEEP_MIN or trade_effect >= KEEP_MIN. KEEP_MIN is the largest threshold whose recall
on the tune week (9/21) stays >= 0.95; it was then frozen and scored once on 9/28 (dev/eval_scope.py).

Questions (one Jev call per article):
  category      policy / disruption / none                 keep rule
  trade_effect  Noul: could change cost/timing/availability  keep rule
  sector        main product sector (14 choices)           tag, for matching a user's query
  affected      importers / exporters / both / unclear      tag (unreliable, ~50% agreement; not used yet)
  instrument, stage, evidence (policy stories)             tags for timelines
Countries are not asked: GDELT Locations already carries country codes.

    set -a; source ../../.env; set +a
    uv run python dev/jev_v2_scope.py --week data/dev/gold2      # tune week, 1,500 calls, a few seconds
    uv run python dev/jev_v2_scope.py --week data/dev/gold3      # test week
Output: <dir>/jev_v2scope.parquet
"""

import argparse
import asyncio
import re
import sys
import time
from pathlib import Path

import pandas as pd
from typesafe_sdk import Choice, Noul

sys.path.insert(0, str(Path(__file__).parent))
from gold_jev_variants import Q_NEW, _prob, run, slug  # noqa: E402
from jev_preprocess import QUESTIONS as Q_FINAL  # noqa: E402

KEEP_MIN = 0.55

# Added to the coarse rule for supply-chain disruptions (written from 9/21 titles only). Matched on title + URL words.
DISRUPTION_KW = re.compile(
    r"(?i)\b(?:hormuz|red sea|bab[- ]al[- ]mandab|suez|panama canal|strait|houthis?|blockade|shipping|freight|"
    r"tankers?|vessels?|cargo|ports?|bulkers?|containers?|container ship|maritime|pipelines?|refiner(?:y|ies)|crude|"
    r"diesel|petrol|gasoline|fuel|lng|natural gas|gas prices?|oil (?:prices?|supply|output|crunch|shock|sales|field|"
    r"exports?|imports?)|opec|drought|el ni[nñ]o|harvest|crops?|hurricanes?|typhoons?|cyclones?|floods?|wildfires?|"
    r"earthquakes?|shortages?|supply chains?|supply shock|disruptions?|outages?|shut(?:s|down)?|halts?|explosion|"
    r"blast|strikes? (?:at|by|shut|hit)|walkout|dockworkers?|longshore|rail strike|fertili[sz]ers?|rare earths?|"
    r"chips? shortage|semiconductors?|grain|wheat|corn|soybeans?|coffee|cocoa|rice|sugar|palm oil|copper|nickel|"
    r"lithium|cobalt|aluminium|aluminum|steel output|production (?:cut|fall|drop|halt))\b")


def disruption_kw(title: str, url: str) -> bool:
    return bool(DISRUPTION_KW.search(f"{title or ''} {slug(url)}"))


SECTORS = {
    "agri_food": "Food, crops, livestock, fish, fertiliser inputs sold as farm goods, beverages.",
    "energy_fuel": "Crude oil, refined fuels (diesel, petrol, jet fuel), natural gas, LNG, coal, electricity.",
    "metals": "Steel, aluminium, copper, iron ore, scrap and other base metals.",
    "critical_minerals": "Rare earths, lithium, cobalt, nickel, graphite, gallium, germanium, magnets.",
    "chemicals_plastics": "Chemicals, plastics and resins, fertilisers, rubber.",
    "electronics_semis": "Semiconductors, chips, chip tools, electronics, batteries, solar panels.",
    "machinery": "Industrial machinery and equipment, aircraft and parts.",
    "vehicles_parts": "Cars, trucks, EVs and auto parts.",
    "textiles_apparel": "Textiles, clothing, footwear.",
    "toys_consumer_goods": "Toys, household and consumer goods, small e-commerce parcels.",
    "pharma_medical": "Medicines, active ingredients, medical devices.",
    "wood_furniture": "Timber, lumber, furniture, paper.",
    "all_goods": "Broad: all goods, a whole country's imports or exports, a shipping lane or port handling all cargo.",
    "other": "Another sector, or no goods involved.",
}

QUESTIONS = {
    "category": Choice(
        instructions="Could this story change the cost, timing, legality or availability of goods or commodities "
                     "traded across borders, for anyone in the world? If so, which kind of story is it?",
        criteria={
            "policy": Q_NEW["topic"].criteria["trade_measure"].replace(
                "A specific government trade-policy measure",
                "A specific government trade-policy measure by ANY country, in any direction,") +
                " Includes trade-related subsidies, local-content rules, and leader summits or talks between "
                "trading partners where tariffs or a trade deal are discussed (including analysis of what such a "
                "summit means for trade). Not: a single firm's sanctions-enforcement case, port or factory "
                "investment deals, EU-membership politics.",
            "disruption": "No trade measure, but an event that affects the physical or commercial flow of traded "
                          "goods: closures, attacks or congestion at ports, canals or shipping lanes (Hormuz, Red "
                          "Sea, Suez, Panama); attacks on ships, tankers, pipelines or refineries; port, rail, "
                          "logistics or factory strikes; natural disasters, fires or accidents that hit production "
                          "or transport of traded goods; shortages of traded inputs; a major producer halting "
                          "output or exports; sharp commodity or freight price moves explained by a supply event. "
                          "Military strikes count only when they hit ships, ports, pipelines, refineries, energy "
                          "plants or trade routes, or threaten a shipping lane.",
            "none": "Neither: general macro or markets (inflation, interest rates, stocks, earnings) with no "
                    "specific supply event or measure; purely domestic news; sports trades; sanctions that only "
                    "list people or firms; enforcement cases against single firms; military attacks or threats "
                    "not aimed at trade infrastructure; war or diplomacy with no effect on goods flows; port, "
                    "shipping or factory investments, leases and growth plans; EU-membership politics; trade "
                    "mentioned in passing.",
        },
    ),
    "trade_effect": Noul(
        instructions="This story reports something that could plausibly change the cost, timing, legality or "
                     "availability of goods traded across borders (for importers, exporters or buyers anywhere). "
                     "False for general markets and macro news, purely domestic events, sports, and listings of "
                     "sanctioned people."
    ),
    "sector": Choice(instructions="Which product sector is most affected?", criteria=SECTORS),
    "affected": Choice(
        instructions="Who is hurt or helped first by this story?",
        criteria={
            "importers": "Buyers of the goods: importers, manufacturers needing the input, consumers.",
            "exporters": "Sellers of the goods: exporters, producers selling abroad.",
            "both": "Both sides are clearly affected (e.g. a shipping lane closure, a bilateral tariff war).",
            "unclear": "Cannot tell, or the story is not about traded goods.",
        },
    ),
    "instrument": Q_FINAL["instrument"],
    "stage": Q_FINAL["stage"],
    "evidence": Q_FINAL["evidence"],
}


def parse(r) -> dict:
    a = r.answers
    c = a["category"]
    p_rel = 1 - (_prob(c, "none") or 0)
    return {"keep": p_rel >= KEEP_MIN or a["trade_effect"].noul >= KEEP_MIN, "p_rel": round(p_rel, 3),
            "category": c.choice, "category_conf": round(c.confidence, 3),
            "p_policy": _prob(c, "policy"), "p_disruption": _prob(c, "disruption"), "p_none": _prob(c, "none"),
            "trade_effect": round(a["trade_effect"].noul, 3),
            "sector": a["sector"].choice, "affected": a["affected"].choice,
            "instrument": a["instrument"].choice, "stage": a["stage"].choice, "evidence": a["evidence"].choice,}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--week", required=True, help="folder with sample.parquet from week2_sample.py")
    p.add_argument("--concurrency", type=int, default=50)
    p.add_argument("--out", default="jev_v2scope.parquet")
    args = p.parse_args()
    from week2_sample import names
    d = Path(args.week)
    S = pd.read_parquet(d / "sample.parquet")
    states = [{"title": r.title, "source": r.SourceCommonName, "url_words": slug(r.DocumentIdentifier),
               "locations": list(names(r.Locations, loc=True)), "organizations": list(names(r.Organizations)),
               "date": str(r.crawl_time)[:10]} for r in S.itertuples()]
    t0 = time.perf_counter()
    res = asyncio.run(run(states, QUESTIONS, args.concurrency))
    out = pd.DataFrame([{"error": type(r).__name__} if isinstance(r, Exception) else {"error": None, **parse(r)}
                        for r in res])
    out.insert(0, "id", S["id"].values)
    out.to_parquet(d / args.out, index=False)
    vc = out["category"].value_counts().to_dict()
    vc["keep"] = int(out["keep"].fillna(False).sum())
    print(f"{len(out)} in {time.perf_counter() - t0:.0f}s, failed {int(out['error'].notna().sum())}, {vc} "
          f"-> {d / args.out}")


if __name__ == "__main__":
    main()
