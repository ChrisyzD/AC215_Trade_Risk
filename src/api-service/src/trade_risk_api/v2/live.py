"""The live feed: the stories the processor's live path writes after each 15-minute GDELT batch, and what each batch
changed.

The processor (`processor live`, src/data-processor) writes, under API_LIVE_DIR:

    stories/<day>.jsonl   the day's stories so far, replaced after each batch
    batches.jsonl         one line per run: the batch, what it held at each layer, the stories new or changed
    LATEST.json           the last line

Feed serves the last LIVE_DAYS days of stories and looks at LATEST.json at most every LIVE_CHECK_S seconds: when it
has changed, the stories are read again, so a new batch reaches /v2/stories without a restart. They are read and
grouped into storylines by a thread of its own and served once ready, so requests are answered meanwhile. A new event
grouping (v2/membership.py: a new revision needs no new news batch) is taken up the same way. Without API_LIVE_DIR,
or before the first batch, the committed export (seed/stories.jsonl.gz) is served and `source` says "seed". A pod
reads and groups its first stories as it starts, before it is ready for traffic (Feed.warm, /ready).

status() is the page's "what just changed": per batch, the storylines its new reports started or joined, with the
stage their reports confirm before and after the batch (odds.confirmed). With a user, each storyline says whether it
lands on one of their lanes (matching.recall: rules, no model call). A story is listed under the batch it was seen
in, whichever run first reported it: a run that starts with several batches on disk, or one that gets an answer
Gemini failed to give earlier, reports stories of earlier batches too.

Each batch also lists what the official record (official.RECORD, rebuilt hourly) gained in its window: a document,
or the start of duties, on a US measure that a storyline in the feed is about or that moves the measure's stage,
with the measure's stage before and after and the storylines linked to it (`official`, step 2 of
docs/official-verification/PLAN.md).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from trade_risk_api import config
from trade_risk_api.v2 import matching, membership, odds, official, stories

log = logging.getLogger(__name__)

STAGES = {v: k for k, v in odds.LADDER.items() if k != "threatened"}


def root() -> Path | None:
    return Path(config.LIVE_DIR) if config.LIVE_DIR else None


def _jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with p.open(encoding="utf-8") as fh:
        return [json.loads(x) for x in fh if x.strip()]


def load(seed: stories.Stories) -> stories.Stories | None:
    """The live stories of the last LIVE_DAYS days, oldest first, one per dedupe key (its earliest report). The tuned
    model's instruction comes with the committed export, which the model was tuned with. None when there are none."""
    r = root()
    files = sorted((r / "stories").glob("[0-9]*.jsonl"))[-config.LIVE_DAYS:] if r else []
    rows, seen = [], set()
    for p in files:
        for s in _jsonl(p):
            if s["dkey"] not in seen:
                seen.add(s["dkey"])
                rows.append(s)
    if not rows:
        return None
    meta = {**seed.meta, "days": [p.stem for p in files], "source": "live"}
    return stories.Stories(meta=meta, rows=rows)


class Feed:
    """The stories being served. Thread-safe; reloads when LATEST.json changes, and regroups them when the event
    membership changes.

    The first load is read by the request that asks, and its storylines grouped by a thread started then. After that a
    changed LATEST.json, or an event membership other than the one the served storylines were grouped with, is read
    by a thread of its own, storylines included (grouping a week of news takes seconds), and the stories served are
    replaced when it is done: until then every request gets the stories before, so neither a new batch nor a new
    grouping holds the API up. A build that fails keeps what is served and is tried again at the next check; the
    membership store keeps its last good version when a new one is refused (v2/membership.py)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seed: stories.Stories | None = None
        self._stories: stories.Stories | None = None
        self._sig: tuple | None = None
        self._checked = float("-inf")
        self._build: threading.Thread | None = None
        self._gen = 0                        # reset() makes a build under way stale
        self._regroup = False                # a failed build: build again at the next check
        self._warm: threading.Thread | None = None
        self._ready = False                  # what /v2/live needs is read and grouped (warm())

    def _signature(self) -> tuple | None:
        r = root()
        p = r / "LATEST.json" if r else None
        if p is None or not p.exists():
            return None
        st = p.stat()
        return (str(p), st.st_mtime_ns, st.st_size)

    def _read(self, sig: tuple | None, seed: stories.Stories) -> stories.Stories:
        # the seed's rows in a new object: a new grouping of the same rows gets storylines of its own
        return (load(seed) if sig else None) or stories.Stories(meta=seed.meta, rows=seed.rows)

    def _rebuild(self, sig: tuple | None, seed: stories.Stories, gen: int) -> None:
        try:
            st = self._read(sig, seed)
            st.lines                         # grouped here, not by the first request that needs them
        except Exception:                    # a file half written, say: keep what is served, look again next time
            log.exception("reading the live feed")
            with self._lock:
                if gen == self._gen:
                    self._sig = None
                    self._regroup = True
            return
        with self._lock:
            if gen == self._gen:
                self._stories = st

    def get(self) -> stories.Stories:
        started = None
        with self._lock:
            if self._seed is None:
                self._seed = stories.Stories.load()
            now = time.monotonic()
            if self._stories is None:
                self._checked = now
                self._sig = self._signature()
                self._stories = self._read(self._sig, self._seed)
                # grouped ahead of the first request that needs storylines, which waits for this one grouping
                threading.Thread(target=lambda st=self._stories: st.lines, daemon=True, name="live-feed").start()
            elif now - self._checked >= config.LIVE_CHECK_S and not (self._build and self._build.is_alive()):
                self._checked = now
                sig = self._signature()
                if sig != self._sig or self._regroup or self._grouping_changed():
                    self._sig, self._regroup = sig, False
                    started = self._build = threading.Thread(
                        target=self._rebuild, args=(sig, self._seed, self._gen), daemon=True, name="live-feed")
                    started.start()
        if started is not None:
            started.join(config.LIVE_SWAP_WAIT_S)
        with self._lock:
            return self._stories

    def warm(self) -> bool:
        """Whether the feed is ready: what /v2/live reads (the stories, their storylines, the official record) has
        been read and grouped once. The first call starts that on a thread of its own and a call after a failure
        starts it again; neither waits for it. The readiness probe (/ready) calls this, so a new pod starts reading
        as it starts and is sent no request before it can answer one: the first grouping of a week of news takes
        about a minute on a pod's share of a CPU, longer than the web app's proxy waits."""
        if self._ready:
            return True
        with self._lock:
            if self._warm is None or not self._warm.is_alive():
                self._warm = threading.Thread(target=self._warm_up, args=(self._gen,), daemon=True,
                                              name="live-feed-warm")
                self._warm.start()
        return False

    def _warm_up(self, gen: int) -> None:
        try:
            status(self.get())
        except Exception:                    # not ready: the next probe tries again
            log.exception("warming the live feed")
            return
        with self._lock:
            if gen == self._gen:
                self._ready = True

    def _grouping_changed(self) -> bool:
        """Whether the membership served now differs from the one the served storylines were grouped with (a new
        revision, its event store, or its status: "stale" once a newer one was refused). False while the first
        grouping is under way. Called with the lock held; the store rereads its pointer at most every
        API_EVENT_MEMBERSHIP_CHECK_S seconds."""
        lines = self._stories._lines if self._stories is not None else None
        if lines is None:
            return False
        _, now = membership.STORE.get({s["id"] for s in self._stories.rows})
        return _grouping_key(now) != _grouping_key(lines.grouping.get("membership") or {})

    def reset(self) -> None:
        with self._lock:
            self._seed = self._stories = self._sig = self._build = None
            self._checked = float("-inf")
            self._regroup = self._ready = False
            self._warm = None
            self._gen += 1


def _grouping_key(status: dict) -> tuple:
    """What identifies a served grouping: its status, its membership and its event store."""
    return status.get("status"), status.get("sha256"), (status.get("event_store") or {}).get("sha256")


def batches(n: int) -> list[dict]:
    """The last n batches, newest first. A batch run more than once is one entry: its last run, with every story any
    of its runs reported new or changed."""
    r = root()
    by: dict[str, dict] = {}
    for rec in _jsonl(r / "batches.jsonl") if r else []:
        old = by.get(rec["batch"])
        if old:
            rec = {**rec, "new": list(dict.fromkeys(old["new"] + rec["new"])),
                   "updated": list(dict.fromkeys(old["updated"] + rec["updated"])), "started_at": old["started_at"]}
        by[rec["batch"]] = rec
    return [by[b] for b in sorted(by, reverse=True)[:n]]


def _when(batch: str) -> datetime:
    return datetime.strptime(batch, "%Y%m%d%H%M%S").replace(tzinfo=UTC)


def _stage(reports: list[dict]) -> str | None:
    pol = [r for r in reports if r.get("category") == "policy"]
    c = odds.confirmed(pol)
    return STAGES.get(c) if c is not None else None


def _touched(st: stories.Stories, batch: str, new: list[dict], p: matching.Profile | None) -> list[dict]:
    """The storylines a batch's new reports started or joined, the ones that land on the user's lanes first."""
    t = _when(batch)
    lines: dict[int, list[dict]] = {}
    for s in new:
        lines.setdefault(st.lines.of_story[s["id"]], []).append(s)
    out = []
    for li, new in lines.items():
        reps = [x for e in st.lines.lines[li] for x in st.lines.events[e].members]
        upto = [x for x in reps if odds._t(x) <= t]
        before = [x for x in upto if odds._t(x) < t]
        hits = [h for s in new if p and (h := matching.recall(p, s))] if p else []
        hit = min(hits, key=lambda h: h.rank()) if hits else None
        out.append({
            "storyline": st.lines.summary(li)["id"], "started": not before, "reports": len(upto),
            "reports_before": len(before), "stage_before": _stage(before), "stage": _stage(upto),
            "for_you": hit.public() if hit else None,
            "new": [{k: s.get(k) for k in ("id", "title", "source", "url", "category", "stage", "summary",
                                           "crawl_time", "available_at", "text_source")} for s in new]})
    out.sort(key=lambda x: (x["for_you"] is None, x["stage"] == x["stage_before"], -len(x["new"])))
    return out


BATCH_STEP = timedelta(minutes=15)
CHANGES = ("proposal", "passed", "in_force", "ended")    # a document at one of these stages changes where a measure is


def _official(st: stories.Stories, ends: list[datetime], p: matching.Profile | None) -> dict[datetime, list[dict]]:
    """Batch time -> what the official record gained in the batch's window (after the batch before it, up to it): each
    document, or start of duties, on a US trade measure that a storyline in the feed is about or that moves the
    measure to a stage of CHANGES. Each with the measure's stage before and after it, and those storylines (linked
    as the cards link them, as of the data's now), the ones on the user's lanes first."""
    data = official.RECORD.get()
    if not data or not ends or st.now is None:
        return {}
    lo, hi = min(ends) - BATCH_STEP, max(ends)
    found = [(t, e, m) for m in data["measures"] for e in m.get("timeline") or []
             if (t := official.ts(e.get("at"))) is not None and lo < t <= hi]
    if not found:
        return {}
    L = st.lines
    about: dict[str, list[int]] = {}
    for li, evs in enumerate(L.lines):
        reps = [x for e in evs for x in L.events[e].members]
        if any(official.about_us(r) for r in reps):
            for k in official.link(reps, data, st.now):
                about.setdefault(k.measure_id, []).append(li)
    out: dict[datetime, list[dict]] = {}
    for t, e, m in sorted(found, key=lambda x: x[0]):
        lines = about.get(m["measure_id"], [])
        if not lines and e.get("stage") not in CHANGES:
            continue
        before, after = official.view(m, t - timedelta(seconds=1)), official.view(m, t)
        told = []
        for li in lines:
            reps = sorted((x for ev in L.lines[li] for x in L.events[ev].members), key=lambda x: str(x["crawl_time"]))
            hits = [h for s in reps if p and (h := matching.recall(p, s))] if p else []
            hit = min(hits, key=lambda h: h.rank()) if hits else None
            told.append({"storyline": L.summary(li)["id"], "title": reps[-1]["title"], "url": reps[-1]["url"],
                         "source": reps[-1]["source"], "reports": len(reps), "for_you": hit.public() if hit else None})
        told.sort(key=lambda x: (x["for_you"] is None, -x["reports"]))
        batch = min(b for b in ends if b >= t)
        out.setdefault(batch, []).append({
            "kind": "in_force" if e.get("source") == "derived" else "document",
            "at": t.isoformat(), "title": e.get("title"), "url": e.get("url"), "source_label": e.get("source_label"),
            "doc_stage": e.get("stage"), "measure_id": m["measure_id"], "measure_title": m.get("title"),
            "instrument_label": m.get("instrument_label"),
            "stage_before": before.stage if before else None, "stage": after.stage if after else None,
            "ended": bool(after and after.ended), "storylines": told,
            "for_you": sum(x["for_you"] is not None for x in told)})
    return out


def grouping(st: stories.Stories) -> dict:
    """How the served stories are grouped: the method, the membership version and its status ("ok", "stale": a newer
    version was refused and the last good one is served, "missing" or "invalid": every story is its own event), and
    how many stories the event-clustering output covers in each category."""
    g = st.lines.grouping
    m = g.get("membership") or {}
    return {"method": g.get("method"), "relations": g.get("relations"), "status": m.get("status"),
            "error": m.get("error"), "revision": m.get("revision"), "sha256": m.get("sha256"),
            "runs": m.get("runs"), "coverage": g.get("coverage"), "story_match": g.get("story_match"),
            "largest_event": g.get("largest_event")}


def status(st: stories.Stories, p: matching.Profile | None = None, n: int = 8, now: datetime | None = None) -> dict:
    """Where the feed stands and what its last n batches changed: the storylines their reports started or joined,
    and what the official record gained in their windows."""
    recs = batches(n) if st.meta.get("source") == "live" else []
    now = now or datetime.now(UTC)
    latest = recs[0] if recs else None
    out = {"source": "live" if recs else "seed", "stories": len(st.rows), "days": st.meta.get("days", []),
           "storylines": len(st.lines.lines), "check_every_s": config.LIVE_CHECK_S, "latest": None, "batches": [],
           "grouping": grouping(st)}
    if latest:
        t = _when(latest["batch"])
        done = datetime.fromisoformat(latest["finished_at"])
        out["latest"] = {"batch": t.isoformat(), "finished_at": latest["finished_at"],
                         "age_seconds": int((now - t).total_seconds()),
                         # from the batch's own time to its stories being readable: GDELT's publishing delay, the
                         # collector, and the three layers
                         "delay_seconds": int((done - t).total_seconds()), "run_seconds": latest["seconds"],
                         "in_batch": latest["in_batch"], "day_so_far": latest["day_so_far"]}
    by_id = {s["id"]: s for s in st.rows}
    seen_in: dict[str, list[dict]] = {}
    for i in dict.fromkeys(i for rec in recs for i in rec["new"]):
        if i in by_id:
            seen_in.setdefault(odds._t(by_id[i]).strftime("%Y%m%d%H%M%S"), []).append(by_id[i])
    gained = _official(st, [_when(rec["batch"]) for rec in recs], p)
    for rec in recs:
        new = seen_in.get(rec["batch"], [])
        touched = _touched(st, rec["batch"], new, p)
        docs = gained.get(_when(rec["batch"]), [])
        out["batches"].append({
            "batch": _when(rec["batch"]).isoformat(), "finished_at": rec["finished_at"], "in_batch": rec["in_batch"],
            "new_stories": len(new), "updated_stories": len(rec["updated"]),
            "for_you": sum(x["for_you"] is not None for x in touched),
            "stage_changes": sum(x["stage"] != x["stage_before"] and not x["started"] for x in touched),
            "storylines": touched, "official": docs})
    return out
