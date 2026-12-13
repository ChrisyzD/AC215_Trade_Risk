"""Reading the completion markers the other stages leave on disk. Pure reads of small JSON files."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path


def read_json(path: Path):
    """The parsed file, None if absent, and a ValueError if present but not valid JSON."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        raise ValueError(f"{path}: {e}") from e


def parse_time(s: str) -> datetime:
    t = datetime.fromisoformat(s)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def latest(data_dir: Path):
    """live/LATEST.json: the live processor's commit marker, written last in a run."""
    return read_json(Path(data_dir) / "live" / "LATEST.json")


def l3_current(data_dir: Path, day: str) -> str | None:
    """The run id layer 3 currently selects for the day, or None."""
    c = read_json(Path(data_dir) / "processed" / "layer3" / day / "CURRENT.json")
    return c["run_id"] if c else None


def pointer(data_dir: Path):
    """grouping/CURRENT.json: what the last publication consumed. The pipeline's watermark."""
    try:
        return read_json(Path(data_dir) / "grouping" / "CURRENT.json")
    except ValueError:
        return None                      # a damaged pointer is treated as no publication: the next one replaces it


def previous_day(day: str) -> str:
    return (datetime.strptime(day, "%Y%m%d") - timedelta(days=1)).strftime("%Y%m%d")


# Article outcomes a later run of the same day can still answer: the model's API failed, or the run's budget stopped the
# request before it was sent. ok and no_events are answers; invalid_output is the model's answer too (a retry gives the
# same, and the publisher's own gate decides whether a few are tolerable).
RESUMABLE = frozenset({"api_error", "budget_stopped"})


def extraction(data_dir: Path, day: str, scopes) -> str:
    """The day's selected event mentions: "none" (no extraction yet), "complete" (every article of every scope has an
    answer), or "partial" (an article of a scope is api_error or budget_stopped, a scope is missing, or the manifests
    cannot be read). A partial day is resumed by extracting it again: articles already answered come from the
    extractor's cache, so nothing is requested or paid twice."""
    home = Path(data_dir) / "events" / "l3_event" / day
    try:
        cur = read_json(home / "event_mentions" / "CURRENT.json")
        if cur is None:
            return "none"
        unified = read_json(home / "event_mentions" / "runs" / cur["run_id"] / "manifest.json")
        sources = {s["event_type"]: s for s in unified["sources"]}
        for scope in scopes:
            s = sources[scope]
            m = read_json(home / Path(s["dir"]).name / "runs" / s["run_id"] / "manifest.json")
            if any(n and status in RESUMABLE for status, n in m["stats"]["status"].items()):
                return "partial"
    except (ValueError, KeyError, TypeError):
        return "partial"
    return "complete"


def ledger_total(path: Path) -> float:
    """What the extractor's spend ledger holds (the sum of every row's usd), the way llm.Spend.total() reads it."""
    p = Path(path)
    if not p.exists():
        return 0.0
    total = 0.0
    for line in p.read_text().splitlines():
        if line.strip():
            try:
                total += float(json.loads(line)["usd"])
            except (ValueError, KeyError, TypeError):
                continue                 # a torn last line does not stop the accounting
    return round(total, 6)
