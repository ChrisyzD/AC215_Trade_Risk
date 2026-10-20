"""Experiment: group articles into news EVENTS, then order each event as a chain of UPDATES.

Step 1 - which articles belong to the same event (embedding for recall, Jev for the decision)
  For every article, in crawl order:
    a. embedding finds the 5 most similar EARLIER articles from the last 3 days
    b. Jev: which candidate reports the same event (follow-up developments count), or "none"
    c. link if top similarity >= --auto-sim, or Jev's P(none) <= --max-p-none
  Links are merged with union-find into events. All Jev calls run concurrently.

Step 2 - within each event, a linked list of updates (head = first report)
  Articles are walked in time order. For each one Jev compares it with the event's timeline:
    u0, u1, ...       -> same development as that update; the article is attached to it
    new_development   -> new update appended at the tail (parent_update_id = previous tail)
    commentary        -> attached to the tail update, marked as commentary
  Ordering uses pub_time when present and not later than crawl_time, else crawl_time.
  Each update's stage is the majority stage of its factual (non-commentary) articles.
  Events run concurrently; articles within one event run in order (each depends on the timeline so far).

Input: data/dev/jev_all.csv from try_jev_all.py.

Run from src/data-collector:
    set -a; source ../../.env; set +a
    uv run python dev/try_jev_events.py              # trade-related articles only
    uv run python dev/try_jev_events.py --all        # every article

Output:
    data/dev/jev_events.csv    one row per article: event_id, update_id, role
    data/dev/jev_updates.csv   one row per update:  event_id, update_id, parent_update_id, stage, first_seen
"""

import argparse
import asyncio
import time
from pathlib import Path

import numpy as np
import pandas as pd
from typesafe_sdk import AsyncTypeSafeClient, Choice

K = 5               # candidates per article
WINDOW_DAYS = 3     # only compare with articles seen in the last N days
MIN_SIM = 0.5       # loose floor: below this a candidate is not even shown to Jev
EMBED_ONLY = 0.85   # for comparison: what a pure embedding threshold would decide

SAME_EVENT = (
    "Which earlier article reports the same news event as the new article? "
    "Same event means the same underlying government action, announcement, deal, or incident. "
    "Count it as the same event even if the articles use different wording, describe it at a "
    "different stage (planned, proposed, announced, in force), or emphasise different details. "
    "Follow-up developments of that same action also count: responses to it, attempts to block, "
    "delay or implement it, or changes to its scope or timing. "
    "Choose none only if the new article is about a different action or incident, for example "
    "another country's separate measure, another company, or an unrelated announcement."
)

UPDATE_INSTRUCTIONS = (
    "The new article belongs to the event whose timeline is listed below as u0, u1, ... "
    "If it reports the same development as one of those entries, pick that entry, even if the "
    "article is less accurate or more detailed. Pick new_development only for a genuinely new step "
    "after the latest entry. Pick commentary for opinion or analysis with no new facts."
)


def update_question(timeline: list[str]) -> Choice:
    criteria = {f"u{n}": t for n, t in enumerate(timeline)}
    criteria["new_development"] = ("A new step not in the timeline: a stage change, a new official action, "
                                   "a response by another government or body, a bill or lawsuit, "
                                   "or a date set or changed.")
    criteria["commentary"] = "Opinion or analysis about the event with no new facts."
    return Choice(instructions=UPDATE_INSTRUCTIONS, criteria=criteria)


# --- Step 1: events --------------------------------------------------------------------

def embed(titles: list[str]) -> np.ndarray:
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer("BAAI/bge-small-en-v1.5")
    return model.encode(titles, batch_size=64, normalize_embeddings=True,
                        show_progress_bar=True).astype("float32")


def find_candidates(df: pd.DataFrame, vecs: np.ndarray) -> list[list[tuple[int, float]]]:
    """For row i, up to K earlier rows (positions) with similarity >= MIN_SIM, best first."""
    times = pd.to_datetime(df["crawl_time"], utc=True).to_numpy()
    window = np.timedelta64(WINDOW_DAYS, "D")
    out = []
    for i in range(len(df)):
        earlier = np.where((times < times[i]) & (times >= times[i] - window))[0]
        same = np.where(times == times[i])[0]   # same batch: lower position counts as earlier
        earlier = np.concatenate([earlier, same[same < i]])
        if earlier.size == 0:
            out.append([])
            continue
        s = vecs[earlier] @ vecs[i]              # row by row, so --all never builds an n x n matrix
        order = np.argsort(-s)[:K]
        out.append([(int(earlier[j]), float(s[j])) for j in order if s[j] >= MIN_SIM])
    return out


async def _gather(coros: list, concurrency: int) -> list:
    sem = asyncio.Semaphore(concurrency)

    async def guard(c):
        async with sem:
            return await c
    return await asyncio.gather(*(guard(c) for c in coros), return_exceptions=True)


async def ask_same_event(df: pd.DataFrame, cands: list, concurrency: int) -> dict[int, dict]:
    """Per article with candidates: Jev's choice, P(none), best candidate and its probability."""
    idx, coros = [], []
    async with AsyncTypeSafeClient() as client:
        for i, cs in enumerate(cands):
            if not cs:
                continue
            criteria = {f"c{n}": f"{df.at[j, 'title']} ({df.at[j, 'SourceCommonName']})"
                        for n, (j, _) in enumerate(cs)}
            criteria["none"] = "None of these reports the same news event as the new article."
            state = {"new_article": df.at[i, "title"], "source": df.at[i, "SourceCommonName"]}
            idx.append(i)
            coros.append(client.system_one(state=state, questions={
                "same_event": Choice(instructions=SAME_EVENT, criteria=criteria)}))
        start = time.perf_counter()
        res = await _gather(coros, concurrency)
    failed = sum(isinstance(r, Exception) for r in res)
    print(f"Jev step 1: {len(coros)} same-event questions in {time.perf_counter() - start:.1f}s, failed {failed}")

    out = {}
    for i, r in zip(idx, res):
        if isinstance(r, Exception):
            continue
        a = r.answers["same_event"]
        cand_probs = {k: v for k, v in a.probabilities.items() if k != "none"}
        best = max(cand_probs, key=cand_probs.get)
        out[i] = {"choice": a.choice, "p_none": round(a.probabilities.get("none", 0.0), 2),
                  "best_cand": cands[i][int(best[1:])][0], "best_prob": round(cand_probs[best], 2)}
    return out


def union_find(n: int, links: list[tuple[int, int]]) -> list[int]:
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in links:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)   # earliest article becomes the event root
    return [find(i) for i in range(n)]


def decide(cands: list, jev: dict, auto_sim: float, max_p_none: float) -> pd.DataFrame:
    """Hybrid link rule. Jev links on P(none), not on the best candidate's probability: when
    several candidates are the same event Jev splits the probability between them."""
    rows = []
    for i, cs in enumerate(cands):
        top_j, top_sim = (cs[0] if cs else (None, None))
        j = jev.get(i, {})
        if cs and top_sim >= auto_sim:
            link, via = top_j, "auto"
        elif j and j["p_none"] <= max_p_none:
            link, via = j["best_cand"], "jev"
        else:
            link, via = None, "new" if not cs else "none"
        rows.append({"top_sim": round(top_sim, 2) if top_sim is not None else None, "top_cand": top_j,
                     "jev_p_none": j.get("p_none"), "jev_best_prob": j.get("best_prob"),
                     "link_to": link, "link_via": via})
    return pd.DataFrame(rows)


# --- Step 2: update chains ---------------------------------------------------------------

def _timeline(df: pd.DataFrame, updates: list[dict]) -> list[str]:
    return [f"{u['first_seen'][:16]} UTC: {df.at[u['articles'][0], 'title']}" for u in updates]


async def _chain_one(client, sem, df: pd.DataFrame, rows: list[int]) -> tuple[list[dict], dict]:
    """Walk one event's articles in time order; returns its updates and each article's role."""
    rows = sorted(rows, key=lambda r: df.at[r, "event_time"])
    head = rows[0]
    updates = [{"first_seen": str(df.at[head, "event_time"]), "articles": [head]}]
    roles = {head: (0, "head")}
    for pos in rows[1:]:
        state = {"new_article": df.at[pos, "title"], "source": df.at[pos, "SourceCommonName"]}
        try:
            async with sem:
                r = await client.system_one(state=state, questions={"update": update_question(_timeline(df, updates))})
            kind = r.answers["update"].choice
        except Exception:
            kind = f"u{len(updates) - 1}"        # on failure keep the article on the tail
        if kind == "new_development":
            updates.append({"first_seen": str(df.at[pos, "event_time"]), "articles": [pos]})
            roles[pos] = (len(updates) - 1, "new_development")
        elif kind == "commentary":
            updates[-1]["articles"].append(pos)
            roles[pos] = (len(updates) - 1, "commentary")
        else:
            n = int(kind[1:])
            updates[n]["articles"].append(pos)
            roles[pos] = (n, "same_development")
    for u in updates:                            # node stage = majority over its factual articles
        facts = [a for a in u["articles"] if roles[a][1] != "commentary"] or u["articles"]
        u["stage"] = df.loc[facts, "stage"].mode().iloc[0]
    return updates, roles


async def build_chains(df: pd.DataFrame, concurrency: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    multi = [g.index.tolist() for _, g in df[df["event_size"] > 1].groupby("event_id")]
    sem = asyncio.Semaphore(concurrency)
    start = time.perf_counter()
    async with AsyncTypeSafeClient() as client:
        results = await asyncio.gather(*(_chain_one(client, sem, df, rows) for rows in multi))
    n_calls = sum(len(r) - 1 for r in multi)
    print(f"Jev step 2: {n_calls} update-type questions over {len(multi)} events in {time.perf_counter() - start:.1f}s")

    art_rows, upd_rows = [], []
    for rows, (updates, roles) in zip(multi, results):
        eid = int(df.at[rows[0], "event_id"])
        for n, u in enumerate(updates):
            upd_rows.append({"event_id": eid, "update_id": f"{eid}.{n}",
                             "parent_update_id": f"{eid}.{n - 1}" if n else None,
                             "stage": u["stage"], "first_seen": u["first_seen"],
                             "n_articles": len(u["articles"]), "title": df.at[u["articles"][0], "title"]})
        for pos, (n, role) in roles.items():
            art_rows.append({"pos": pos, "update_id": f"{eid}.{n}", "role": role})
    return pd.DataFrame(art_rows).set_index("pos"), pd.DataFrame(upd_rows)


# --- main --------------------------------------------------------------------------------

def load_pub_times() -> pd.DataFrame:
    files = sorted(Path("data/clean/gkg").glob("*.parquet"))
    return pd.concat([pd.read_parquet(f, columns=["GKGRECORDID", "pub_time"]) for f in files],
                     ignore_index=True).drop_duplicates("GKGRECORDID")

def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--all", action="store_true", help="every article, not just trade-related ones")
    p.add_argument("--max-p-none", type=float, default=0.3, help="link if Jev's P(none of them) is at most this")
    p.add_argument("--auto-sim", type=float, default=0.9, help="link without Jev at or above this similarity")
    p.add_argument("--concurrency", type=int, default=50)
    args = p.parse_args()

    df = pd.read_csv("data/dev/jev_all.csv")
    df = df.merge(load_pub_times(), on="GKGRECORDID", how="left")
    crawl = pd.to_datetime(df["crawl_time"], utc=True)
    pub = pd.to_datetime(df["pub_time"], utc=True)
    df["event_time"] = pub.where(pub.notna() & (pub <= crawl), crawl)   # pub_time unless missing or later than crawl
    if not args.all:
        df = df[df["topic"].ne("not_trade")]
    df = df.sort_values("crawl_time", kind="stable").reset_index(drop=True)
    print(f"{len(df)} articles")

    vecs = embed(df["title"].tolist())
    cands = find_candidates(df, vecs)
    print(f"{sum(1 for c in cands if c)} articles have at least one candidate (sim >= {MIN_SIM})")

    jev = asyncio.run(ask_same_event(df, cands, args.concurrency))
    df = pd.concat([df, decide(cands, jev, args.auto_sim, args.max_p_none)], axis=1)
    links = [(i, int(j)) for i, j in df["link_to"].items() if pd.notna(j)]
    df["event_id"] = union_find(len(df), links)
    df["event_size"] = df.groupby("event_id")["event_id"].transform("size")
    df["event_copies"] = df.groupby("event_id")["n_copies"].transform("sum")

    arts, updates = asyncio.run(build_chains(df, args.concurrency))
    df = df.join(arts)
    df["n_updates"] = df["event_id"].map(updates.groupby("event_id").size()).fillna(1).astype(int)

    multi = df[df["event_size"] > 1]
    print(f"\nlinks: {(df['link_via'] == 'auto').sum()} auto, {(df['link_via'] == 'jev').sum()} by Jev")
    print(f"events: {df['event_id'].nunique()} from {len(df)} articles; "
          f"{multi['event_id'].nunique()} with more than one article; "
          f"{(updates.groupby('event_id').size() > 1).sum() if len(updates) else 0} with more than one update")

    print("\n== event timelines, most updates first, then most copies ==")
    order = multi.groupby("event_id").agg(u=("n_updates", "first"), c=("event_copies", "first")) \
        .sort_values(["u", "c"], ascending=False).index
    for eid in order[:40]:
        g = multi[multi["event_id"] == eid]
        policy = (g["topic"] == "tariff_policy").any()
        print(f"\n[event {eid}] {len(g)} articles, {int(g['n_copies'].sum())} copies, "
              f"{g['n_updates'].iloc[0]} updates{'  * policy' if policy else ''}")
        for _, u in updates[updates["event_id"] == eid].iterrows():
            arrow = "   " if pd.isna(u["parent_update_id"]) else " ->"
            print(f"  {arrow} [{u['update_id']}] {u['first_seen'][:16]}  stage={u['stage']}  ({u['n_articles']} articles)")
            for _, r in g[g["update_id"] == u["update_id"]].sort_values("event_time").iterrows():
                tag = {"head": "", "new_development": "", "same_development": "  =", "commentary": "  (commentary)"}[r["role"]]
                print(f"         {r['title'][:95]}{tag}")

    out = Path("data/dev")
    df.to_csv(out / "jev_events.csv", index=False)
    updates.to_csv(out / "jev_updates.csv", index=False)
    print(f"\nsaved {out / 'jev_events.csv'} and {out / 'jev_updates.csv'}")


if __name__ == "__main__":
    main()
