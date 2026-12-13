"""Extract the older days of the window once, on purpose. The tick extracts only today and yesterday: a 7-day window
that has never run needs five more days, which is most of a week's extraction cost, so it is a separate command with its
own spend cap and no timer."""

import time
from datetime import datetime, timedelta

from trade_risk_event_pipeline import markers, ticklog
from trade_risk_event_pipeline.config import Settings
from trade_risk_event_pipeline.tick import C_DATA, _attempt, _iso


def days_between(first: str, last: str) -> list[str]:
    a, b = datetime.strptime(first, "%Y%m%d"), datetime.strptime(last, "%Y%m%d")
    return [(a + timedelta(days=i)).strftime("%Y%m%d") for i in range((b - a).days + 1)]


def backfill(cfg: Settings, runner, first: str, last: str, *, cap_usd: float | None = None, live: bool = False,
             sleep=time.sleep, now: datetime | None = None) -> dict:
    """Extract each day from first to last that layer 3 has and whose extraction is not complete, oldest first: a day
    with no event_mentions run yet, or one left partial (a run stopped by its budget or by API errors), which this run
    resumes from the extractor's cache. Without live only cached answers are used. With live, cap_usd is required and
    bounds the whole backfill through one ledger."""
    if live and not cap_usd:
        raise ValueError("a live backfill needs a spend cap (cap_usd)")
    t0 = now or datetime.now().astimezone()
    ledger = cfg.data_dir / "events" / "ledgers" / "backfill.jsonl"
    state = {d: markers.extraction(cfg.data_dir, d, cfg.extract_scopes)
             for d in days_between(first, last) if markers.l3_current(cfg.data_dir, d)}
    todo = [d for d, s in state.items() if s != "complete"]
    rec = {"at": _iso(t0), "kind": "backfill", "first": first, "last": last, "live": live, "days": todo,
           "resumed": [d for d in todo if state[d] == "partial"], "steps": [], "status": "ok"}
    for d in todo:
        a = ["day", d, "--scopes", ",".join(cfg.extract_scopes)]
        if live:
            a += ["--live", "--max-cost", f"{cfg.max_cost_usd:g}", "--ledger", f"{C_DATA}/events/ledgers/backfill.jsonl",
                  "--ledger-cap", f"{cap_usd:g}"]
        res, info = _attempt(f"extract:{d}", lambda a=a: runner.run(cfg.services["extract"], a, cfg.extract_timeout_s), cfg, sleep)
        rec["steps"].append(info)
        if not res.ok:
            rec |= {"status": "failed", "failed_step": info["step"]}
            break
    rec["usd"] = markers.ledger_total(ledger) if live else 0.0
    ticklog.append(cfg.state_dir / "ticks.jsonl", rec)
    return rec
