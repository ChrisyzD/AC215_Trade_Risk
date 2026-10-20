"""Second round of the impact / evidence / event-linking test (first round: test_jev_impact.py).

Changes:
  cls   impact question no longer presupposes a trade measure; explicit rules for `none` and `indirect`;
        evidence question spells out where commentary, effect_report and signal begin and end
  link  incremental: a new article is compared with EVENTS formed so far (each shown to Jev as its first and
        latest headline), not with single earlier articles; run for several P(none) thresholds

    set -a; source ../../.env; set +a
    uv run python dev/test_jev_impact_v2.py               # both (link takes a few minutes: it is sequential in time)
    uv run python dev/test_jev_impact_v2.py --only cls
Output: data/dev/gold_impact/jev_cls_v2.parquet, jev_link_v2.parquet
"""

import argparse
import asyncio
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from typesafe_sdk import AsyncTypeSafeClient, Choice

sys.path.insert(0, str(Path(__file__).parent))
from gold_jev_variants import run, slug  # noqa: E402
from test_jev_impact import DIR, items  # noqa: E402

Q2 = {
    "impact": Choice(
        instructions="Does the government trade measure discussed in this article affect importers of goods INTO "
                     "the United States, and how? Judge the measure, not the article's tone.",
        criteria={
            "direct": "The measure itself changes the cost, legality or availability of goods entering the US: US "
                      "tariffs, duties, AD/CVD, quotas, import bans, de minimis or customs rules on imports (imposed, "
                      "raised, cut, delayed, waived, struck down); US trade deals or talks whose terms cover goods "
                      "entering the US; US sanctions or waivers that restrict or allow the US itself importing goods "
                      "(e.g. importing Russian diesel); another country's export restrictions on goods the US imports. "
                      "Reported effects of such a US measure (firms or prices hit by US tariffs) are also direct.",
            "indirect": "The measure does not act on US imports but plausibly reaches US importers through prices, "
                        "supply chains, trade diversion or negotiations: third-country tariffs or safeguards on goods "
                        "that may be diverted to or from the US; retaliation against US exports; US export controls "
                        "or export bans; US sanctions on third-country shipping or buyers (shadow-fleet tankers, "
                        "buyers of Iranian or Russian oil) that move world prices; leader summits where trade is on "
                        "the agenda but no terms are reported.",
            "none": "No plausible path to US importers. Default for trade deals, talks or preferences between other "
                    "countries (e.g. India-GCC talks, UK-India deal, EU preferences for Armenia); sanctions that only "
                    "list or ban people, airlines, airports or firms without restricting goods; domestic quotas or "
                    "subsidies abroad; and articles where no trade measure is the subject.",
        },
    ),
    "evidence": Choice(
        instructions="What does the article mainly add about the measure? Pick the article's main contribution.",
        criteria={
            "signal": "A concrete forward-looking step or threat: a proposal, a bill introduced, a formal letter or "
                      "demand, an investigation opened, negotiations under way, a vote or court date ahead, an "
                      "official saying a decision is coming.",
            "decision": "A new official status fact reported as news: the measure was decided, signed, announced, "
                        "took effect, was suspended, waived or struck down.",
            "effect_report": "The measure already applies and the article reports what it is doing: prices, layoffs, "
                             "trade flows, firms or farmers hit, market moves attributed to it.",
            "commentary": "Opinion, analysis, explainers, interviews or criticism about a measure that is already "
                          "known, with no new step reported - even if it restates the earlier decision. Politicians "
                          "criticising a measure without a concrete step (no bill, letter or vote) is commentary.",
        },
    ),
}

K, WINDOW_DAYS, MIN_SIM, AUTO_SIM = 5, 7, 0.5, 0.92


def test_cls(df, concurrency):
    states = [{"title": r.title, "source": r.source, "url_words": slug(r.url), "date": r.date,
               "locations": r.locations, "organizations": r.organizations} for r in df.itertuples()]
    t0 = time.perf_counter()
    res = asyncio.run(run(states, Q2, concurrency))
    out = []
    for gid, r in zip(df["id"], res):
        if isinstance(r, Exception):
            out.append({"id": gid, "error": type(r).__name__})
            continue
        a = r.answers
        out.append({"id": gid, "error": None, "jev_impact": a["impact"].choice,
                    "impact_conf": round(a["impact"].confidence, 3),
                    **{f"p_{k}": round(v, 3) for k, v in a["impact"].probabilities.items()},
                    "jev_evidence": a["evidence"].choice, "evidence_conf": round(a["evidence"].confidence, 3)})
    out = pd.DataFrame(out)
    out.to_parquet(DIR / "jev_cls_v2.parquet", index=False)
    print(f"cls v2: {len(out)} in {time.perf_counter() - t0:.0f}s, failed {int(out['error'].notna().sum())}")


SAME = ("Does the new article report on one of these existing news events, including a follow-up development "
        "of it (a reaction, a vote, a waiver, an effect)? Pick that event, or none if it is a different event. "
        "Different measures are different events even when related (e.g. a US deal to import Russian diesel is "
        "not the same event as an EU sanctions package on Russia).")


async def link_pass(df, vecs, max_p_none, concurrency):
    """Walk 15-minute batches in time order. Each article in a batch is compared (concurrently) with the events
    formed before its batch plus the earlier articles of the same batch; links are resolved in order."""
    times = df["crawl_time"].to_numpy()
    event_of = np.full(len(df), -1)
    events = []   # {members: [i], last: time}
    sem = asyncio.Semaphore(concurrency)
    calls = 0
    async with AsyncTypeSafeClient() as client:
        for ts, idx in df.groupby("crawl_time", sort=True).groups.items():
            idx = list(idx)
            cutoff = ts - pd.Timedelta(days=WINDOW_DAYS)
            live = [e for e, ev in enumerate(events) if ev["last"] >= cutoff]
            jobs = []
            for pos, i in enumerate(idx):
                cands = []
                for e in live:
                    m = events[e]["members"]
                    cands.append(("e", e, float((vecs[m] @ vecs[i]).max())))
                for j in idx[:pos]:
                    cands.append(("a", j, float(vecs[j] @ vecs[i])))
                cands = sorted([c for c in cands if c[2] >= MIN_SIM], key=lambda c: -c[2])[:K]
                jobs.append((i, cands))

            async def ask(i, cands):
                if not cands:
                    return None
                if cands[0][2] >= AUTO_SIM:
                    return cands[0]
                crit = {}
                for n, (kind, ref, _) in enumerate(cands):
                    if kind == "e":
                        m = events[ref]["members"]
                        first, last = df.at[m[0], "title"], df.at[m[-1], "title"]
                        crit[f"c{n}"] = (f"Event first reported as: {first}" +
                                         (f" | latest: {last}" if len(m) > 1 else "") + f" ({len(m)} articles)")
                    else:
                        crit[f"c{n}"] = f"Event first reported as: {df.at[ref, 'title']} (1 article)"
                crit["none"] = "None of these events."
                async with sem:
                    r = await client.system_one(state={"new_article": df.at[i, "title"], "source": df.at[i, "source"]},
                                                questions={"same": Choice(instructions=SAME, criteria=crit)})
                p = r.answers["same"].probabilities
                if p.get("none", 0.0) > max_p_none:
                    return None
                best = max((k for k in p if k != "none"), key=p.get)
                return cands[int(best[1:])]

            res = await asyncio.gather(*(ask(i, c) for i, c in jobs), return_exceptions=True)
            calls += sum(1 for _, c in jobs if c and c[0][2] < AUTO_SIM)
            for (i, _), r in zip(jobs, res):
                target = None if isinstance(r, Exception) or r is None else r
                if target is None:
                    e = len(events)
                    events.append({"members": [], "last": ts})
                elif target[0] == "e":
                    e = target[1]
                else:
                    e = event_of[target[1]]
                events[e]["members"].append(i)
                events[e]["last"] = ts
                event_of[i] = e
    return event_of, calls


def test_link(df, concurrency):
    from try_jev_events import embed
    vecs = embed(df["title"].tolist())
    out = {"id": df["id"]}
    for thr in (0.3, 0.4, 0.5, 0.6):
        t0 = time.perf_counter()
        ev, calls = asyncio.run(link_pass(df, vecs, thr, concurrency))
        out[f"ev2_jev_{thr}"] = ev
        print(f"link v2 p_none<={thr}: {len(set(ev))} events, {calls} Jev calls, {time.perf_counter() - t0:.0f}s")
    pd.DataFrame(out).to_parquet(DIR / "jev_link_v2.parquet", index=False)
    print(f"saved {DIR}/jev_link_v2.parquet")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--only", choices=["cls", "link"])
    p.add_argument("--concurrency", type=int, default=50)
    args = p.parse_args()
    df = items()
    print(f"{len(df)} articles")
    if args.only in (None, "cls"):
        test_cls(df, args.concurrency)
    if args.only in (None, "link"):
        test_link(df, args.concurrency)


if __name__ == "__main__":
    main()
