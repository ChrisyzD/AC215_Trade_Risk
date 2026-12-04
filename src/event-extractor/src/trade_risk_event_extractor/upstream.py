"""What the extractor needs from the data processor, read through its files, never its code.

The extractor starts where the processor stops (layer 3). It reads layer 3's selected run, the layer-1/2 runs that run
names, and layer 3's fetch log, the same way event-clustering reads the extractor's mention runs. The few processor
helpers that interpret those files, or that normalise titles the way layer 1 does, are restated here; each is pinned to
the processor's own definition by tests/test_upstream_parity.py, which fails if the two ever differ.

  clean_title, dedupe_key, NON_ALNUM   trade_risk_processor.layer1_eval.rules (title cleanup and dedupe key)
  week_start                           trade_risk_processor.layer1.week_start
  read_fetch_log, select_attempt       trade_risk_processor.fulltext.read / select (layer 3's fetch log)
"""

import html
import json
import logging
import re
from pathlib import Path

import pandas as pd

from trade_risk_event_extractor import config, runs

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- titles (layer1_eval.rules)

SUFFIX = re.compile(r"\s+[-|–—]\s+[^-|–—]{2,60}$")
PREFIX = re.compile(r"^(?:exclusive|update|updated|breaking|analysis|opinion|watch|video)\s*[-:]\s*", re.I)
NON_ALNUM = re.compile(r"[^a-z0-9]+")


def clean_title(t) -> str:
    return html.unescape(t).strip() if isinstance(t, str) else ""


def dedupe_key(t: str) -> str:
    t = PREFIX.sub("", SUFFIX.sub("", t))
    return NON_ALNUM.sub(" ", t.lower()).strip()


# ---------------------------------------------------------------- days (layer1.week_start)


def week_start(day: str) -> str:
    """'20261021' (a Wednesday) -> '20261019', the Monday of its week."""
    d = pd.Timestamp(day)
    return (d - pd.Timedelta(days=d.weekday())).strftime("%Y%m%d")


# ---------------------------------------------------------------- layer 3 outputs


def layer3_run(day: str) -> tuple[Path, dict]:
    """The selected layer-3 run of the day, every output checked against its manifest."""
    cur = runs.current(config.LAYER3_DIR / day)
    if cur is None:
        raise SystemExit(f"layer 3 has no selected run for {day} in {config.LAYER3_DIR}")
    runs.check(*cur)
    return cur


def fetch_log_paths(day: str) -> list[Path]:
    """Layer 3's fetch-log files of the day's week."""
    return sorted((config.LAYER3_DIR / "text" / week_start(day)).glob("*.jsonl"))


def read_fetch_log(paths: list[Path]) -> dict[str, list[dict]]:
    """url -> its attempts, oldest first, from log files. A line that cannot be read (a write cut short) is skipped
    with a warning; a later run then fetches that URL again."""
    out: dict[str, list[dict]] = {}
    bad = 0
    for p in paths:
        with p.open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    a = json.loads(line)
                except json.JSONDecodeError:
                    bad += 1
                    continue
                out.setdefault(a["url"], []).append(a)
    if bad:
        log.warning("%d unreadable lines in the fetch log (%s); their URLs are fetched again", bad,
                    ", ".join(p.name for p in paths))
    for a in out.values():
        a.sort(key=lambda x: x["attempt_at"])
    return out


def select_attempt(attempts: list[dict]) -> dict | None:
    """The attempt an article is judged on: its URL's earliest ok attempt; None when there is none."""
    good = [a for a in attempts if a["status"] == "ok"]
    return min(good, key=lambda a: a["attempt_at"]) if good else None


def text_cap(m3: dict) -> int:
    """How many characters of a body layer 3 sent to its judge: its manifest records it (prompt.text_cap)."""
    cap = (m3.get("prompt") or {}).get("text_cap")
    if not isinstance(cap, int):
        raise SystemExit(f"layer-3 run {m3.get('run_id')} does not record prompt.text_cap")
    return cap
