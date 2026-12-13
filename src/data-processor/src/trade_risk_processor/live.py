"""The live path: after each new 15-minute batch, the day so far through layers 1, 2 and 3, and the stories the app
reads.

    uv run processor live                    the newest batch on disk
    uv run processor live --through TS       up to one batch (replays a past moment)
    uv run processor live --watch 30         stay up: look for a newer batch every 30 seconds

One run processes the day in progress up to a batch with the same three steps as a whole day, so nothing here judges
an article differently. Layer 1 makes a partial run of the day (steps.run_day, `through`); layers 2 and 3 read it as
they read any day. Each layer caches its answers per article, so a run pays only for the articles of the new batch,
plus the fetches and calls that failed before and are due again. Earlier days of the week that were left partial are
processed whole first, as the next day needs them. The day's last batch gives the whole day's run, the same one
`processor layer1/2/3` would write.

Layer 3 runs with allow_unjudged: an article Gemini could not answer is left out of the stories and asked again on
the next run, so one stuck article does not hold back the rest. Layer 2 stays strict: without its scores (the
student's by default, Jev's with LAYER2_SCORER=jev) nothing new is published, and the run fails with the selected runs
as they were.

A day's spending is capped (config.LIVE_DAY_BUDGET_USD): before each paid step, what the UTC day has spent so far
(the runs recorded in batches.jsonl, catch-up of earlier days included) plus what the step would cost (the step's own
plan: the calls not in its cache, at the list price) must fit, or the run stops before the step with nothing sent. The
next day starts at zero. A second limit (config.LIVE_TOTAL_BUDGET_USD) holds over all days and never resets. Answers
so far stay cached, so nothing is paid twice. A run that stops after paying for something (an earlier day caught up,
then the limit reached) writes what it paid to unfinished.jsonl, and both limits count it: otherwise each new try
would start from zero and the limit would never hold.

Written under <data>/live/, for the API:

    stories/<day>.jsonl   the day's stories so far (stories.rows), replaced atomically after each run
    batches.jsonl         one line per run: the batch, when the run started and ended, what the batch held at each
                          layer, the stories that are new and the ones whose card changed, calls and cost
    LATEST.json           the last line of batches.jsonl, for a cheap "is there anything new" check
    unfinished.jsonl      one line per run that paid for calls and then stopped: the day, the batch and the cost
"""

import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from trade_risk_processor import config, runs, steps, steps_layer2, steps_layer3, stories

log = logging.getLogger(__name__)


def root() -> Path:
    return config.DATA_DIR / "live"


def latest_batch() -> str | None:
    """The newest collected batch, by name."""
    ts = sorted(p.stem for p in config.CLEAN_DIR.glob("*.parquet") if p.stem.isdigit() and len(p.stem) == 14)
    return ts[-1] if ts else None


def pull(source: str | None = None, now: datetime | None = None, bucket=None) -> list[str]:
    """Copy the week's batches that the collector wrote to Cloud Storage (config.LIVE_SOURCE) and that are not on
    disk, oldest first, so what is on disk never runs ahead of a batch still to come. Each file lands under a name the
    processor does not read and is renamed when whole. Returns the batches copied. `bucket` is a fake, for tests."""
    source = config.LIVE_SOURCE if source is None else source
    if not source:
        return []
    name, _, prefix = source.removeprefix("gs://").partition("/")
    prefix = prefix.rstrip("/") + "/" if prefix else ""
    if bucket is None:
        from google.cloud import storage
        bucket = storage.Client().bucket(name)
    today = (now or datetime.now(timezone.utc)).strftime("%Y%m%d")
    got = []
    config.CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    for day in steps.week_so_far(today):
        for blob in sorted(bucket.list_blobs(prefix=prefix + day), key=lambda b: b.name):
            ts = Path(blob.name).stem
            dest = config.CLEAN_DIR / f"{ts}.parquet"
            if not blob.name.endswith(".parquet") or not (ts.isdigit() and len(ts) == 14) or dest.exists():
                continue
            part = dest.with_suffix(".part")
            blob.download_to_filename(str(part))
            os.replace(part, dest)
            got.append(ts)
    if got:
        log.info("copied %d batches from %s (%s to %s)", len(got), source, got[0], got[-1])
    return got


def done() -> str | None:
    """The batch the last finished run went up to."""
    p = root() / "LATEST.json"
    return json.loads(p.read_text())["batch"] if p.exists() else None


def _behind(day: str) -> bool:
    """Whether an earlier day still needs a whole run: layer 1 has none or a partial one, a batch of the week up to the
    day was added or changed since its run (a batch that came late), or layer 3 has not read layer 1's selected
    articles. Without the batch check the next day's layer 1 refuses to run (steps._check_earlier_days) and the live
    path stalls until someone processes the week by hand."""
    c1 = steps.current(day)
    if c1 is None or c1[1].get("partial") or steps.inputs_changed(day):
        return True
    c3 = steps_layer3.current(day)
    return c3 is None or c3[1]["layer1"]["articles_sha256"] != c1[1]["outputs"]["articles.parquet"]["sha256"]


class Budget:
    """What the UTC day of a run may still spend: the day's limit less what its earlier runs recorded."""

    def __init__(self, day: str, limit: float | None = None):
        self.day, self.limit = day, config.LIVE_DAY_BUDGET_USD if limit is None else limit
        # runs that finished, and what runs that stopped had already paid
        recs = stories.read(root() / "batches.jsonl") + stories.read(root() / "unfinished.jsonl")
        self.before = round(sum(r.get("usd", 0.0) for r in recs if r.get("day") == day), 4)
        self.total_before = round(sum(r.get("usd", 0.0) for r in recs), 4)      # every day the live path has run
        self.total_limit = config.LIVE_TOTAL_BUDGET_USD
        self.now = 0.0                       # spent by this run so far
        self.recorded = False                # the run's line is in batches.jsonl

    def spent(self) -> float:
        return round(self.before + self.now, 4)

    def total(self) -> float:
        return round(self.total_before + self.now, 4)

    def check(self, step: str, day: str, calls: int, usd: float) -> None:
        """Refuse a step whose new calls do not fit the day's limit or the limit over all days. A step with nothing to
        call always passes: it costs nothing."""
        if calls and self.total() + usd > self.total_limit + 1e-9:
            raise SystemExit(f"total budget: {step} of {day} would cost about ${usd:.2f}; ${self.total():.2f} of "
                             f"${self.total_limit:.2f} is spent over all days. Nothing is sent. Raise "
                             "LIVE_TOTAL_BUDGET_USD to go on")
        if calls and self.spent() + usd > self.limit + 1e-9:
            raise SystemExit(f"day budget: {step} of {day} would cost about ${usd:.2f}; ${self.spent():.2f} of "
                             f"${self.limit:.2f} is spent for {self.day}. Nothing is sent. Raise LIVE_DAY_BUDGET_USD "
                             "to go on, or wait for the next UTC day")


def _day(day: str, through: str | None, allow_missing: bool, jev, gemini, transport, budget: Budget, student=None
         ) -> tuple[dict, dict, dict, float]:
    """The three layers of one day, each paid step checked against the budget first. Returns the manifests and what
    the run's new calls cost (0 for a layer that kept its selected run: its manifest's counts are that run's)."""
    was = {c[1]["run_id"] for c in (steps_layer2.current(day), steps_layer3.current(day)) if c}
    m1 = steps.run_day(day, allow_missing, through)
    if config.LAYER2_SCORER == "jev":            # the student's scores cost nothing per call
        p2 = steps_layer2.plan(day, day)         # the plans' own usd is rounded to cents: too coarse for one batch
        budget.check("layer 2", day, p2["to_call"], p2["to_call"] * config.TOKENS_PER_CALL * config.COST_PER_TOKEN)
    m2 = steps_layer2.run_day(day, call=jev, transport=student)
    usd = m2["jev"]["new_usd"] if m2["run_id"] not in was else 0.0
    budget.now += usd
    p3 = steps_layer3.plan(day, day)
    price = config.PRICES.get(p3["model"], {"in": 0.0, "out": 0.0})
    budget.check("layer 3", day, p3["to_call"], p3["to_call"] * (
        config.TOKENS_IN_PER_CALL * price["in"] + config.TOKENS_OUT_PER_CALL * price["out"]) / 1e6)
    m3 = steps_layer3.run_day(day, allow_unjudged=True, call=gemini, transport=transport)
    new3 = m3["llm"]["new_usd"] if m3["run_id"] not in was else 0.0
    budget.now += new3
    return m1, m2, m3, round(usd + new3, 4)


def _write(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _batch_counts(day: str, batch: str, m1: dict, rows: list[dict]) -> dict:
    """What this one batch held at each layer: rows collected, articles layer 1 passed, articles layer 2 kept, and
    stories."""
    t = pd.Timestamp(batch, tz="UTC")
    A = pd.read_parquet(steps.current(day)[0] / "articles.parquet", columns=["GKGRECORDID", "crawl_time"])
    ids = set(A.loc[A["crawl_time"] == t, "GKGRECORDID"])
    S = pd.read_parquet(steps_layer2.current(day)[0] / "scores.parquet", columns=["GKGRECORDID", "kept"])
    return {"collected": next((i["rows"] for i in m1["inputs"] if i["batch"] == batch), 0),
            "layer1": len(ids), "layer2": int(S.loc[S["GKGRECORDID"].isin(ids), "kept"].sum()),
            "stories": sum(r["id"] in ids for r in rows)}


def run(through: str | None = None, allow_missing: bool = False, jev=None, gemini=None, transport=None,
        student=None) -> dict:
    """One run up to a batch (the newest on disk by default). Returns its line of batches.jsonl. jev, gemini,
    transport (the web) and student (the student API) are fakes, for tests."""
    batch = through or latest_batch()
    if batch is None:
        raise SystemExit(f"no batch in {config.CLEAN_DIR}; run the collector first")
    started = datetime.now(timezone.utc)
    day = batch[:8]
    budget = Budget(day)
    try:
        return _run(batch, day, started, budget, allow_missing, jev, gemini, transport, student)
    except BaseException:
        if budget.now > 0 and not budget.recorded:   # paid for, and no line of batches.jsonl will say so
            root().mkdir(parents=True, exist_ok=True)
            with (root() / "unfinished.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"day": day, "batch": batch, "at": runs.now(), "usd": round(budget.now, 4)}) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
        raise


def _run(batch: str, day: str, started: datetime, budget: Budget, allow_missing: bool, jev, gemini, transport,
         student) -> dict:
    caught_up = 0.0
    for d in steps.week_so_far(day)[:-1]:
        if _behind(d):
            log.info("%s: an earlier day of the week, processed whole first", d)
            caught_up += _day(d, None, allow_missing, jev, gemini, transport, budget, student)[3]
            _write(root() / "stories" / f"{d}.jsonl", stories.rows(d))
    was = {c[1]["run_id"] for c in (steps_layer2.current(day), steps_layer3.current(day)) if c}
    m1, m2, m3, usd = _day(day, batch, allow_missing, jev, gemini, transport, budget, student)
    # a layer that kept its selected run made no call now: its manifest's counts are that earlier run's
    jev_new = m2["jev"] if m2["run_id"] not in was else {"new_calls": 0, "new_usd": 0.0}
    llm_new = m3["llm"] if m3["run_id"] not in was else {"new_calls": 0, "new_usd": 0.0}
    fetched = m3["fetch"]["attempted"] if m3["run_id"] not in was else 0

    path = root() / "stories" / f"{day}.jsonl"
    before = {r["id"]: r["card"] for r in stories.read(path)}
    rows = stories.rows(day)
    _write(path, rows)
    rec = {
        "batch": batch, "day": day, "partial": bool(m1.get("partial")),
        "started_at": started.isoformat(timespec="seconds"), "finished_at": runs.now(),
        "seconds": round((datetime.now(timezone.utc) - started).total_seconds(), 1),
        "in_batch": _batch_counts(day, batch, m1, rows),
        "day_so_far": {"layer1": m2["counts"]["articles"], "layer2": m2["counts"]["kept"], "stories": len(rows),
                       "unjudged": m3["counts"]["unjudged"]},
        "new": [r["id"] for r in rows if r["id"] not in before],
        "updated": [r["id"] for r in rows if r["id"] in before and before[r["id"]] != r["card"]],
        "layer2_scorer": m2.get("scorer", "jev"),
        # "jev" counts layer 2's calls whoever scores: Jev's, one per article, or the student's, one per 256
        "calls": {"jev": jev_new["new_calls"], "gemini": llm_new["new_calls"], "fetches": fetched},
        # this run's new calls at list price, earlier days it caught up included; the day's total and its limit
        "usd": round(usd + caught_up, 4), "usd_catch_up": round(caught_up, 4),
        "day_usd": budget.spent(), "day_budget_usd": budget.limit,
        "total_usd": budget.total(), "total_budget_usd": budget.total_limit,
        "runs": {"layer1": m1["run_id"], "layer2": m2["run_id"], "layer3": m3["run_id"]},
        "code_version": config.CODE_VERSION,
    }
    with (root() / "batches.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    budget.recorded = True
    runs.write_json(root() / "LATEST.json", rec)
    log.info("batch %s: %d collected, %d past layer 1, %d past layer 2, %d stories; %d new and %d updated today; "
             "%.1fs, $%.4f ($%.2f of the day's $%.2f)", batch, rec["in_batch"]["collected"], rec["in_batch"]["layer1"], rec["in_batch"]["layer2"],
             rec["in_batch"]["stories"], len(rec["new"]), len(rec["updated"]), rec["seconds"], rec["usd"], rec["day_usd"], rec["day_budget_usd"])
    return rec


def watch(every_s: float, allow_missing: bool = False, once=None) -> None:
    """Run whenever a batch newer than the last finished one is on disk. A failed run is logged and tried again at
    the next look: answers so far are cached. `once` is for tests: how many looks to take."""
    n = 0
    while once is None or n < once:
        n += 1
        try:
            pull()
        except Exception as e:      # the bucket is unreachable: go on with what is on disk, and look again
            log.error("copying batches from %s: %s", config.LIVE_SOURCE, e)
        b = latest_batch()
        if b and b != done():
            try:
                run(b, allow_missing)
            except SystemExit as e:
                log.error("batch %s: %s", b, e)
        if once is None or n < once:
            time.sleep(every_s)
