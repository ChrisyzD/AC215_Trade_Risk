"""Past days replayed through the live code, for the base rates and the news model (steps 3 and 6 of
docs/official-verification/PLAN.md). Offline only: nothing the API serves calls this.

`run(rows, data)` takes a stretch of story rows (as `processor stories` writes them) and the official record, and for
each day d of the stretch does what forecast.freeze does on the live news at the end of that day:

- the feed is the stories of the last API_LIVE_DAYS days up to d, one per dedupe key (live.load);
- storylines are grouped from it with the archived rule grouping (baselines/rules_v2.build: the grouping the
  base rates were fitted on; per-day event-clustering membership does not exist for past days), and each one with a report about a US measure is asked the
  questions that apply at the end of d (forecast.questions, which links it to the record as it stood then);
- each question is settled against the record (settle.settle), or left `not_due` when the record was built before it
  comes due; its features are news_model.features.

Rows are cut by `crawl_time`, when the news appeared: a backfilled row's `available_at` is when its text was fetched,
months later. A day's result depends only on its feed, the record and this code, so it is kept in `cache` under a key
of the three and computed once; days run in parallel processes.

`follow(days)` then follows storylines from day to day. The feed slides and is grouped afresh each day, so a
storyline's earliest report (its anchor) changes and its members shift. A storyline continues the thread that most of
its reports already seen belonged to the last time they were seen; one with no report seen before starts a thread
(`first`). That is how the base rates count a storyline once, and how training tells the storylines of one period
from those of another. (Joining every storyline that ever shared a report made one thread of hundreds: the large
storylines about US tariffs exchange reports from day to day.)
"""

from __future__ import annotations

import gzip
import hashlib
import json
import multiprocessing
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from trade_risk_api import config
from trade_risk_api.baselines import rules_v2
from trade_risk_api.v2 import data as v2_data
from trade_risk_api.v2 import forecast, link_store, news_model, odds, official, settle

CODE = (forecast, settle, official, rules_v2, odds, news_model, v2_data)      # what a day's result is computed by


def code_version() -> str:
    h = hashlib.sha256()
    for p in [Path(m.__file__) for m in CODE] + [Path(__file__)]:
        h.update(p.read_bytes())
    return h.hexdigest()[:12]


def day_of(r: dict) -> date:
    return official.ts(r["crawl_time"]).date()


def end_of(d: date) -> datetime:
    return datetime.combine(d, time(23, 59, 59), tzinfo=UTC)


def by_day(rows: list[dict]) -> dict[date, list[dict]]:
    out: dict[date, list[dict]] = {}
    for r in sorted(rows, key=lambda r: str(r["crawl_time"])):
        out.setdefault(day_of(r), []).append(r)
    return out


def feed(days: dict[date, list[dict]], d: date, n: int | None = None) -> list[dict]:
    """The stories the live feed holds at the end of day d: the last n days, oldest first, one per dedupe key."""
    n = n or config.LIVE_DAYS
    rows, seen = [], set()
    for i in range(n - 1, -1, -1):
        for r in days.get(d - timedelta(days=i), []):
            k = r.get("dkey") or r["id"]
            if k not in seen:
                seen.add(k)
                rows.append(r)
    return rows


def grouped(rows: list[dict]):
    """The storylines forecasts are issued on (forecast.freeze) and replayed on (one_day): the archived rule grouping,
    which the base rates were counted on."""
    return rules_v2.build(rows)


def one_day(rows: list[dict], data: dict, d: date) -> list[dict]:
    """The cases of one day: every storyline of the feed with a report about a US measure, its questions settled."""
    as_of, built = end_of(d), official.ts(data["as_of"])
    lines = grouped(rows)
    cases = []
    for evs in lines.lines:
        reps = sorted((m for i in evs for m in lines.events[i].members), key=lambda m: str(m["crawl_time"]))
        us = [r for r in reps if official.about_us(r)]
        if not us:
            continue
        anchor = reps[0]["id"]
        qs = []
        for q in forecast.questions(reps, data, as_of, anchor=anchor):
            f = {"question": q.question, "issued_at": forecast.iso(q.issued_at), "due": forecast.iso(q.due),
                 "event": q.event}
            if q.due > built:
                got = {"outcome": "not_due", "y": None, "evidence": {}}
            else:
                got = settle.settle(f, data, built, forecast.snapshot(reps) if q.event.get("storyline") else None)
            m = data["by_id"].get(q.event.get("measure_id") or "")
            qs.append({"question": q.question, "window_days": q.window_days, "due": f["due"], "chain": q.chain,
                       "event": q.event, "measure_id": q.event.get("measure_id"),
                       "fixed": {k: v for k, v in q.baselines.items() if v is not None},
                       "outcome": got["outcome"], "y": got.get("y"), "evidence": got.get("evidence") or {},
                       "x": news_model.features(us, as_of, q.question, q.window_days, q.event, m)})
        if qs:
            cases.append({"anchor": anchor, "reports": [r["id"] for r in reps], "us": len(us),
                          "title": us[0].get("title"), "questions": qs})
    return cases


# --- every day of a stretch, cached ---------------------------------------------------------------------------------

_DATA: dict | None = None          # the record, set before the worker processes are forked


def _key(rows: list[dict], data: dict, d: date, n: int) -> str:
    # the stored links are part of what a day's cases rest on (official.link reads them), when a store is set
    h = hashlib.sha256(json.dumps([code_version(), data.get("as_of"), data.get("built_at"), d.isoformat(), n,
                                   *([s] if (s := link_store.STORE.signature()) else [])],
                                  sort_keys=True).encode())
    for r in rows:
        h.update(json.dumps(r, sort_keys=True, ensure_ascii=False, default=str).encode())
    return h.hexdigest()[:20]


def _work(job: tuple) -> dict:
    d, rows, full, n, path = job
    out = {"day": f"{d:%Y%m%d}", "as_of": forecast.iso(end_of(d)), "feed_days": n, "full": full, "stories": len(rows),
           "cases": one_day(rows, _DATA, d)}
    if path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        for old in p.parent.glob(f"{out['day']}-*.json.gz"):      # the same day under an earlier key
            old.unlink()
        tmp = p.with_name(p.name + ".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False)
        tmp.replace(p)
    return out


def run(rows: list[dict], data: dict, first: date | None = None, last: date | None = None,
        cache: Path | None = None, workers: int = 1, n: int | None = None) -> list[dict]:
    """Each calendar day of the stretch, oldest first, with its cases followed (`follow`): from its first story's day
    (or `first`) to its last story's, or to `last` while the feed still holds a story. A day without a new story is
    replayed too. `full` says the feed had all its n days: the first n - 1 days of a stretch see a shorter history
    than the live path ever does. No day outside first..last is computed or read."""
    global _DATA
    n = n or config.LIVE_DAYS
    days = by_day(rows)
    jobs, out = [], {}
    start = min(days, default=date.max)
    stop = max(days, default=date.min) if last is None or not days else min(last, max(days) + timedelta(days=n - 1))
    for i in range(max(0, (stop - start).days + 1) if days else 0):
        d = start + timedelta(days=i)
        if (first and d < first) or (last and d > last):
            continue
        f = feed(days, d, n)
        full = d - timedelta(days=n - 1) >= start
        path = cache / f"{d:%Y%m%d}-{_key(f, data, d, n)}.json.gz" if cache else None
        if path and path.exists():
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                out[d] = json.load(fh)
        else:
            jobs.append((d, f, full, n, str(path) if path else None))
    _DATA = data
    if workers > 1 and len(jobs) > 1:
        with multiprocessing.get_context("fork").Pool(min(workers, len(jobs))) as pool:
            for res in pool.imap_unordered(_work, jobs):
                out[date.fromisoformat(f"{res['day'][:4]}-{res['day'][4:6]}-{res['day'][6:]}")] = res
    else:
        for job in jobs:
            out[job[0]] = _work(job)
    res = [out[d] for d in sorted(out)]
    follow(res)
    return res


def unit(thread: int | str, q: dict) -> str:
    """What a forecast is about when it is issued: the storyline's thread for a forecast on news alone, the measure
    for a forecast on a linked measure. The base rates and the model's scores count each once."""
    return f"t{thread}" if q["event"].get("storyline") else f"m:{q['measure_id']}"


def settled_by(q: dict) -> list[str]:
    """The measures a question's settlement rests on (none when nothing official was found)."""
    ev = q.get("evidence") or {}
    return sorted({x for x in [ev.get("measure_id"), *(ev.get("linked") or []), *(ev.get("measures") or [])] if x})


def follow(days: list[dict]) -> None:
    """Give every case its `thread` and `first` (module docstring). Days must be in order."""
    owner: dict[str, int] = {}          # report -> the thread of the storyline it was last seen in
    n = 0
    for day in days:
        claims = []
        for c in day["cases"]:
            votes = Counter(owner[r] for r in c["reports"] if r in owner)
            c["first"] = not votes
            if votes:
                t = min(votes, key=lambda k: (-votes[k], k))        # most reports; of equals, the older thread
            else:
                t, n = n, n + 1
            c["thread"] = t
            claims.append((c["reports"], t))
        for reports, t in claims:              # after the day's cases are read: a day's storylines share no report
            for r in reports:
                owner[r] = t
